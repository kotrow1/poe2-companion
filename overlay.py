"""Подписи цен поверх стэша: под каждой стопкой — сколько она стоит, под панелью — итог вкладки.
Прозрачное окно поверх игры: клики проходят насквозь (WS_EX_TRANSPARENT), в снимки экрана не попадает
(SetWindowDisplayAffinity — иначе подписи мешали бы распознаванию). Ничего не нажимает — только рисует."""
import ctypes
import ctypes.wintypes

from i18n import t
import stashwatch

KEY = "#010203"                 # цвет-«дырка»: всё, что им залито, прозрачно
WDA_EXCLUDEFROMCAPTURE = 0x11   # Windows 10 2004+
GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x20, 0x80, 0x08000000
BAR_H = 22
LABEL_H = 13


def num(v, digits):
    return f"{v:,.{digits}f}".replace(",", " ")


def short(divine, rate, unit="ex"):
    """Цена стопки для подписи: от полдивайна — в div, дешевле — в мелкой валюте (ex или chaos — `unit`, `rate` —
    сколько её в 1 div), так читается быстрее, чем 0.004 div."""
    if divine <= 0:
        return ""
    if rate and divine < 0.5:
        ex = divine * rate
        return f"{ex:.1f} {unit}" if ex < 10 else f"{ex:.0f} {unit}"
    if divine < 10:
        return f"{divine:.2f} div".replace(".00 ", " ")
    if divine < 100:
        return f"{divine:.1f} div"
    return f"{divine:.0f} div"


def bar_text(state, rate, unit="ex"):
    parts = [t("Вкладка: {div} div", div=num(state["divine"], 2))]
    if rate:
        parts.append(f"{num(state['divine'] * rate, 0)} {unit}")
    if state["doubt"]:
        parts.append(t("⚠ проверить: {div} div", div=num(state["doubt"], 2)))
    if state["busy"]:
        parts.append(t("считаю…"))
    return " · ".join(parts)


def label_color(item):
    if item.get("doubt"):
        return "#ffa726"
    if item["divine"] >= 10:
        return "#ffd54f"
    return "#f5f5f5"


class Overlay:
    def __init__(self, root, log):
        import tkinter as tk
        self.log = log
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=KEY)
        try:
            self.win.attributes("-transparentcolor", KEY)
        except tk.TclError:
            pass
        self.cv = tk.Canvas(self.win, bg=KEY, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.win.withdraw()
        self.shown, self.drawn, self.geom = False, None, None
        self.slots_ok = None          # окно исключено из захвата — можно рисовать на ячейках
        self.font = ("Segoe UI", 7, "bold")
        self.font_bar = ("Segoe UI", 9, "bold")

    def _setup_window(self):
        """Один раз после показа: клики насквозь и не попадать в снимки экрана."""
        if self.slots_ok is not None:
            return
        try:
            u = ctypes.windll.user32
            hwnd = int(self.win.wm_frame(), 16)
            ex = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
            u.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW
                             | WS_EX_NOACTIVATE)
            self.slots_ok = bool(u.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE))
        except Exception as e:
            self.log(f"OVERLAY setup failed: {e}")
            self.slots_ok = False
        if self.slots_ok:
            self.log("OVERLAY ready: click-through, excluded from capture")
        else:
            # подписи на ячейках попали бы в наши же снимки и сбили распознавание — оставляем только итог под панелью
            self.log("OVERLAY: capture exclusion not supported (Windows older than 10 2004?) — only the tab total")

    def hide(self):
        if self.shown:
            self.win.withdraw()
            self.shown, self.drawn = False, None

    def update(self, state, game_rect, rate, foreground, scale=1.0, unit="ex"):
        """state — Watcher.overlay(); game_rect — (x, y, w, h) клиентской области окна игры на экране;
        scale — во сколько раз окно игры выше эталонного (координаты наблюдателя — в эталонных пикселях)."""
        if not state or not game_rect or not foreground:
            self.hide()
            return
        ox, oy, pw, ph = stashwatch.PANEL_OFF
        k = scale
        x0 = game_rect[0] + round((state["loc"][0] + ox) * k)
        y0 = game_rect[1] + round((state["loc"][1] + oy) * k)
        pw, ph = round(pw * k), round(ph * k)
        geom = f"{pw}x{ph + BAR_H + 4}+{x0}+{y0}"
        if geom != self.geom:
            self.win.geometry(geom)
            self.geom = geom
        if not self.shown:
            self.win.deiconify()
            self.win.attributes("-topmost", True)
            self.shown = True
            self.win.update_idletasks()
            self._setup_window()
        slots = self.slots_ok
        shown = [i for i in state["items"] if not i.get("covered")]   # под подсказкой игры — не рисуем (0.9.1)
        key = (slots, k, bar_text(state, rate, unit),
               tuple((i["x"], i["y"], short(i["divine"], rate, unit), i.get("doubt")) for i in shown) if slots else ())
        if key == self.drawn:
            return
        self.drawn = key
        cv = self.cv
        cv.delete("all")
        if slots:
            for it in shown:
                text = short(it["divine"], rate, unit)
                if not text:
                    continue
                if it.get("doubt"):
                    text += "?"
                x, y, s = it["x"] * k, it["y"] * k, 46 * k
                cv.create_rectangle(x, y + s - LABEL_H, x + s, y + s, fill="#14181c", outline="#14181c")
                cv.create_text(x + s / 2, y + s - LABEL_H / 2, text=text, fill=label_color(it), font=self.font)
        text = bar_text(state, rate, unit)
        w = min(pw, 9 * len(text) + 16)
        bx, by = (pw - w) // 2, ph + 2
        cv.create_rectangle(bx, by, bx + w, by + BAR_H, fill="#14181c", outline="#5d4a2a")
        cv.create_text(pw / 2, by + BAR_H / 2, text=text, fill="#ffd54f", font=self.font_bar)

    def destroy(self):
        try:
            self.win.destroy()
        except Exception:
            pass


def game_foreground():
    """Окно игры — активное (подписи только поверх игры, а не поверх чужих окон)."""
    try:
        u = ctypes.windll.user32
        return u.GetForegroundWindow() == u.FindWindowW(None, "Path of Exile 2")
    except Exception:
        return False


class RewardOverlay(Overlay):
    """Цены строк панели наград экспедиции: справа от выделенной области, напротив каждой строки."""
    WIDTH = 170

    def update_rewards(self, rows, region, rate, foreground, unit="ex"):
        """rows — rewards.read_panel (y — центр строки от верха области, в пикселях экрана); region — (x, y, w, h)
        области на экране. Пусто / игра не активна — прячем."""
        if not rows or not region or not foreground:
            self.hide()
            return
        x, y, w, h = region
        geom = f"{self.WIDTH}x{h}+{x + w + 4}+{y}"
        if geom != self.geom:
            self.win.geometry(geom)
            self.geom = geom
        if not self.shown:
            self.win.deiconify()
            self.win.attributes("-topmost", True)
            self.shown = True
            self.win.update_idletasks()
            self._setup_window()
        texts = []
        for r in rows:
            if r.get("noprice"):
                text, color = t("нет цены"), "#9e9e9e"
            elif r["unsure"]:
                text, color = "?", "#ffa726"
            else:
                text = short(r["divine"], rate, unit) or "—"
                if r["qty"] > 1 and r["each"] > 0:
                    text += " (" + t("по {p}", p=short(r["each"], rate, unit)) + ")"
                color = "#66bb6a" if r.get("best") else "#f5f5f5"
            texts.append((round(r["y"]), text, color))
        key = tuple(texts)
        if key == self.drawn:
            return
        self.drawn = key
        cv = self.cv
        cv.delete("all")
        for cy, text, color in texts:
            tw = 7 * len(text) + 10
            cv.create_rectangle(0, cy - 9, tw, cy + 9, fill="#14181c", outline="#5d4a2a")
            cv.create_text(5, cy, text=text, fill=color, font=self.font_bar, anchor="w")
