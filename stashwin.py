"""Окно «Стэш»: пока оно открыто, программа смотрит на окно игры. Открыл вкладку стэша — снимок сразу,
разбор в фоне, стоимость по вкладкам и общий итог. Цены — poe.ninja. Ничего не нажимает и не кликает."""
import ctypes
import ctypes.wintypes
import json
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk

import stash
from i18n import t

UI_MS = 500
OVERLAY_MS = 100          # подписи поверх стэша — успевают за переключением вкладок
GRAB_SEC = 0.25           # 4 кадра в секунду — смену вкладки замечаем почти сразу
RES_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def fmt(v, digits=1):
    return f"{v:,.{digits}f}".replace(",", " ")


def game_rect():
    """Клиентская область окна Path of Exile 2 на экране: (x, y, w, h) или None."""
    try:
        u = ctypes.windll.user32
        hwnd = u.FindWindowW(None, "Path of Exile 2")
        if not hwnd:
            return None
        rc = ctypes.wintypes.RECT()
        u.GetClientRect(hwnd, ctypes.byref(rc))
        pt = ctypes.wintypes.POINT(0, 0)
        u.ClientToScreen(hwnd, ctypes.byref(pt))
        return pt.x, pt.y, rc.right, rc.bottom
    except Exception:
        return None


REF_H = 1009          # высота клиентской области, под которую сняты значки, цифры, «STASH» и смещения панели


def ui_scale(h):
    """Интерфейс PoE 2 масштабируется по высоте окна: 2560×1440 -> 1.43. Кадр приводим к высоте REF_H."""
    sc = h / REF_H if h else 1.0
    return 1.0 if abs(sc - 1.0) < 0.01 else sc


def trim_debug(path, keep=None):
    """Старые отладочные снимки — прочь (раньше копилось до 200 файлов, архив не отправить)."""
    import stashwatch
    keep = stashwatch.DEBUG_KEEP if keep is None else keep
    try:
        files = sorted(f for f in os.listdir(path) if os.path.isfile(os.path.join(path, f)))
    except OSError:
        return
    for f in files[:-keep] if keep else files:
        try:
            os.remove(os.path.join(path, f))
        except OSError:
            pass


def cursor_in(rect):
    """Курсор мыши относительно клиентской области окна игры (только читаем положение)."""
    try:
        pt = ctypes.wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        return pt.x - rect[0], pt.y - rect[1]
    except Exception:
        return None


class StashWindow:
    def __init__(self, app):
        self.app, self.cfg, self.log = app, app.cfg, app.log
        self.win = tk.Toplevel(app.root)
        self.win.title(t("Стэш"))
        self.win.geometry("560x480")
        self.win.attributes("-topmost", True)
        self.watcher, self.catalog, self.error, self.loading, self.learned = None, None, "", None, None
        self.running = True
        self.price_now = threading.Event()                  # «обновить цены сейчас»
        self.debug_dir = os.path.join(app.app_dir, "stash_debug")
        self.gen, self.league_list, self.note = 0, None, ""
        self.build()
        threading.Thread(target=self.fetch_leagues, daemon=True).start()
        self.start_engine()
        self.overlay = self.reward_ov = None
        self.rewards, self.pricer = None, None       # панель наград экспедиции: (строки, область на экране)
        try:
            import overlay
            self.overlay = overlay.Overlay(self.win, self.log)
            self.reward_ov = overlay.RewardOverlay(self.win, self.log)
        except Exception as e:
            self.log(f"OVERLAY disabled: {e}")
        self.win.after(UI_MS, self.refresh)
        self.win.after(OVERLAY_MS, self.overlay_tick)
        self.win.protocol("WM_DELETE_WINDOW", self.close)

    def build(self):
        self.win.geometry("900x620")
        f = ttk.Frame(self.win, padding=10)
        f.pack(fill="both", expand=True)
        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Label(top, text=t("Лига")).pack(side="left")
        self.v_league = tk.StringVar(value=self.cfg.get("league") or "")
        self.cb_league = ttk.Combobox(top, textvariable=self.v_league, state="readonly", width=28)
        self.cb_league.pack(side="left", padx=6)
        self.cb_league.bind("<<ComboboxSelected>>", lambda e: self.change_league())
        ttk.Button(top, text=t("⚙ Настройки"), command=self.app.open_settings).pack(side="right")
        ttk.Label(f, text=t("Открой стэш и переключай вкладки — каждая посчитается сама. Наведи мышь на стопку — "
                            "программа прочитает подсказку, исправит стопку и запомнит ячейку (✓)."),
                  foreground="#9e9e9e", wraplength=860).pack(anchor="w", pady=(6, 0))
        self.status = ttk.Label(f, text=t("Загружаю цены и значки…"), foreground="#9e9e9e")
        self.status.pack(anchor="w", pady=(6, 0))
        self.breakdown = ttk.Label(f, text="", wraplength=860)
        self.breakdown.pack(anchor="w", pady=(4, 6))

        body = ttk.Frame(f)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body, width=170)
        left.pack(side="left", fill="y", padx=(0, 8))
        ttk.Label(left, text=t("Вкладки")).pack(anchor="w")
        self.tabs_box = ttk.Frame(left)
        self.tabs_box.pack(fill="y", anchor="w")
        self.tab_vars = {}                                  # ключ вкладки -> BooleanVar «показывать»

        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True)
        flt = ttk.Frame(right)
        flt.pack(fill="x", pady=(0, 4))
        ttk.Label(flt, text=t("Поиск")).pack(side="left")
        self.v_search = tk.StringVar()
        self.v_search.trace_add("write", lambda *a: self.render_table())
        ttk.Entry(flt, textvariable=self.v_search, width=22).pack(side="left", padx=(4, 12))
        ttk.Label(flt, text=t("Сумма от, ex")).pack(side="left")
        self.v_min = tk.StringVar(value="")
        self.v_min.trace_add("write", lambda *a: self.render_table())
        ttk.Entry(flt, textvariable=self.v_min, width=8).pack(side="left", padx=(4, 12))
        self.v_doubt = tk.BooleanVar(value=False)
        ttk.Checkbutton(flt, text=t("Учитывать «проверить»"), variable=self.v_doubt,
                        command=self.render_table).pack(side="left")

        cols = ("tab", "qty", "each", "total")
        wrap = ttk.Frame(right)
        wrap.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(wrap, columns=cols, show="tree headings", selectmode="extended")
        self.sort = ("total", True)
        heads = (("#0", t("Предмет"), 260, "w"), ("tab", t("Вкладка"), 130, "w"), ("qty", t("Кол-во"), 70, "e"),
                 ("each", t("Цена, ex"), 90, "e"), ("total", t("Сумма, ex"), 110, "e"))
        for col, text, w, anchor in heads:
            self.tree.heading(col, text=text, anchor=anchor, command=lambda c=col: self.sort_by(c))
            self.tree.column(col, width=w, anchor=anchor, stretch=(col == "#0"))
        self.tree.tag_configure("doubt", foreground="#ffb300")
        self.tree.tag_configure("noprice", foreground="#9e9e9e")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.show_total())

        self.total = ttk.Label(f, text="", font=("Segoe UI", 12, "bold"))
        self.total.pack(anchor="w", pady=(6, 0))
        self.sub = ttk.Label(f, text="", foreground="#9e9e9e")
        self.sub.pack(anchor="w")
        bot = ttk.Frame(f)
        bot.pack(fill="x", pady=(6, 0))
        ttk.Button(bot, text=t("Сбросить"), command=self.reset).pack(side="left")
        ttk.Button(bot, text=t("Папка отладки"), command=self.open_debug).pack(side="right")
        self.shown_version = -1
        self.rows = []

    def sort_by(self, col):
        self.sort = (col, not self.sort[1] if self.sort[0] == col else col in ("total", "each", "qty"))
        self.render_table()

    def all_rows(self):
        w = self.watcher
        if not w:
            return []
        with w.lock:
            tabs = list(w.tabs.items())
        rows = []
        for key, tab in tabs:
            label = f"{tab['no']}. {tab['name']}"
            for it in tab["items"]:
                rows.append(dict(it, tab=label, key=key))
        return rows

    def sync_tabs(self):
        """Галочки вкладок слева: появилась новая — добавить (по умолчанию показывать)."""
        w = self.watcher
        with w.lock:
            tabs = sorted(w.tabs.items(), key=lambda kv: kv[1]["no"])
        rate = self.catalog.ex_per_div
        for key, tab in tabs:
            if tab.get("skip"):
                if key in self.tab_vars:
                    self.tab_vars.pop(key)[1].destroy()
                continue
            sure = sum(i["divine"] for i in tab["items"] if not i.get("doubt"))
            text = f"{tab['no']}. {tab['name']} · {fmt(sure, 1)} div"
            if key not in self.tab_vars:
                v = tk.BooleanVar(value=True)
                cb = ttk.Checkbutton(self.tabs_box, text=text, variable=v, command=self.render_table)
                cb.pack(anchor="w")
                self.tab_vars[key] = (v, cb)
            else:
                self.tab_vars[key][1].configure(text=text)

    def render_table(self):
        if not self.watcher or not self.catalog:
            return
        rate = self.catalog.ex_per_div
        q = self.v_search.get().strip().lower()
        try:
            min_ex = float(self.v_min.get().replace(",", ".") or 0)
        except ValueError:
            min_ex = 0
        doubt_ok = self.v_doubt.get()
        rows = []
        for r in self.all_rows():
            if r["key"] in self.tab_vars and not self.tab_vars[r["key"]][0].get():
                continue
            if q and q not in r["name"].lower() and q not in r["tab"].lower():
                continue
            if r["divine"] * rate < min_ex:
                continue
            rows.append(r)
        col, desc = self.sort
        keyf = {"#0": lambda r: r["name"], "tab": lambda r: r["tab"], "qty": lambda r: r["qty"],
                "each": lambda r: r["each"], "total": lambda r: r["divine"]}[col]
        rows.sort(key=keyf, reverse=desc)
        y = self.tree.yview()[0]
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(rows):
            mark = "⚠ " if r.get("doubt") else ("✓ " if r.get("learned") or r.get("score", 0) >= 1.0 else "")
            tags = ("doubt",) if r.get("doubt") else (() if r["priced"] else ("noprice",))
            self.tree.insert("", "end", iid=str(i), text=mark + r["name"] + ("" if r["qty_read"] else " (?)"),
                             values=(r["tab"], fmt(r["qty"], 0), fmt(r["each"] * rate, 1) if r["priced"] else "—",
                                     fmt(r["divine"] * rate, 0) if r["priced"] else "—"), tags=tags)
        self.tree.yview_moveto(y)
        self.rows = rows
        self.show_total()

    def show_total(self):
        rate = self.catalog.ex_per_div if self.catalog else 0
        doubt_ok = self.v_doubt.get()
        sel = [self.rows[int(i)] for i in self.tree.selection() if int(i) < len(self.rows)]
        rows = sel or self.rows
        div = sum(r["divine"] for r in rows if doubt_ok or not r.get("doubt"))
        doubt = sum(r["divine"] for r in rows if r.get("doubt"))
        label = t("Выбрано: {div} div  ({ex} ex)") if sel else t("Итого: {div} div  ({ex} ex)")
        self.total.configure(text=label.format(div=fmt(div, 2), ex=fmt(div * rate, 0)))
        sub = t("Стопок: {n}", n=len(rows))
        if doubt and not doubt_ok:
            sub += " · " + t("«проверить» не в итоге: {div} div", div=fmt(doubt, 2))
        self.sub.configure(text=sub)

    # ---------- запуск: цены, значки, распознаватель ----------
    # ---------- лига ----------
    def fetch_leagues(self):
        try:
            self.league_list = stash.leagues()                 # окно заберёт список в refresh (из потока — нельзя)
        except Exception as e:
            self.log(f"STASH leagues failed: {e}")
            self.league_list = []

    def start_engine(self):
        """(Пере)запуск подсчёта для выбранной лиги. Старый цикл захвата сам остановится по номеру поколения."""
        league = self.v_league.get().strip()
        if not league:
            return                                             # ждём список лиг — выберем первую текущую
        self.gen += 1
        self.watcher, self.catalog, self.error, self.note = None, None, "", ""
        for v, cb in getattr(self, "tab_vars", {}).values():
            cb.destroy()
        self.tab_vars = {}
        self.shown_version = -1
        self.tree.delete(*self.tree.get_children())
        self.rows = []
        debug = self.debug_dir if self.cfg.get("stash_debug2", False) else None   # поля окна читаем здесь: из потока нельзя
        trim_debug(self.debug_dir)
        threading.Thread(target=self.init_engine, args=(league, debug, self.gen), daemon=True).start()

    def change_league(self):
        self.cfg["league"] = self.v_league.get()
        self.app.save()
        self.log(f"STASH league -> {self.v_league.get()}")
        self.start_engine()

    def init_engine(self, league, debug, gen):
        try:
            import cv2
            import stashscan
            import stashwatch
            self.loading = stash.Catalog(os.path.join(self.app.app_dir, "prices"), league, log=self.log)
            cat = self.loading.load()
            self.loading = None
            self.log("STASH building icon templates ...")
            scanner = stashscan.Scanner(list(cat.by_name.values()))
            with open(os.path.join(RES_DIR, "data", "digits.json"), encoding="utf-8") as f:
                digits = stashscan.DigitReader(json.load(f))
            banner = stashscan.imread(os.path.join(RES_DIR, "data", "stash_banner.png"))
            if gen != self.gen:
                return                                          # пока грузили, выбрали другую лигу
            priced = sum(1 for p in cat.by_name.values() if p.divine > 0)
            if priced < 20:
                self.note = t("Для лиги «{league}» на poe.ninja почти нет цен ({n}) — выбери другую лигу",
                              league=league, n=priced)
            self.catalog = cat
            import hover
            self.learned = hover.LearnedSlots(os.path.join(self.app.app_dir, "learned_slots.json"))
            maps = hover.SlotMaps(os.path.join(self.app.app_dir, "slot_maps.json"))
            self.watcher = stashwatch.Watcher(banner, scanner, digits, cat, log=self.log,
                                              debug_dir=debug, learned=self.learned, maps=maps)
            self.cfg["league"] = league
            self.log(f"STASH engine ready: {len(scanner.t)} icons, league={league}")
            if not scanner.t:
                icon = next((p.icon for p in cat.by_name.values() if p.icon), "")
                self.log(f"STASH no icon templates: sample={icon!r} exists={bool(icon) and os.path.exists(icon)}")
                self.error = t("Значки не открылись — распознавать нечем. Пришли companion.log")
        except Exception as e:
            import traceback
            self.error = str(e)
            self.log(f"STASH engine failed: {e}\n{traceback.format_exc()}")
            return
        threading.Thread(target=self.price_loop, args=(league, gen), daemon=True).start()
        self.grab_loop(gen)

    def price_loop(self, league, gen):
        """Цены poe.ninja меняются (за ночь — заметно): раз в час скачиваем заново и пересчитываем вкладки."""
        while self.running and gen == self.gen:
            # интервал — из настроек (по умолчанию час), отсчёт от времени скачивания; кнопка — сразу
            while not self.price_now.wait(1):
                if not self.running or gen != self.gen:
                    return
                every = 60 * int(self.cfg.get("price_minutes", 60))
                if time.time() - (self.catalog.updated or time.time()) >= max(600, every):
                    break
            self.price_now.clear()
            try:
                fresh = stash.Catalog(os.path.join(self.app.app_dir, "prices"), league, log=self.log).load(refresh=True)
                if sum(1 for p in fresh.by_name.values() if p.divine > 0) < 20 or gen != self.gen:
                    continue                             # не скачалось / почти пусто — остаёмся на прежних ценах
                self.catalog.refresh_from(fresh)
                if self.watcher:
                    self.watcher.reprice()
                self.log(f"PRICES refreshed: 1 div = {fresh.ex_per_div:.1f} ex")
            except Exception as e:
                self.log(f"PRICES refresh failed: {e}")

    def grab_loop(self, gen):
        """Кадры окна игры -> наблюдатель (только чтение экрана)."""
        try:
            import mss
            import numpy as np
        except ImportError as e:
            self.error = str(e)
            return
        sct = mss.mss()
        try:
            import ocr
            read_text, read_boxes = ocr.ocr_lines, ocr.ocr_boxes
        except Exception as e:                       # без Windows OCR — без чтения подсказки, остальное работает
            read_text = read_boxes = None
            self.log(f"HOVER disabled: {e}")
        n = 0
        import cv2
        logged = None
        while self.running and gen == self.gen:
            t0 = time.time()
            rect = game_rect()
            if rect:
                x, y, w, h = rect
                mon = {"left": x, "top": y, "width": w, "height": h}
            else:
                mon = sct.monitors[1]
            try:
                frame = np.ascontiguousarray(np.asarray(sct.grab(mon))[..., :3])
                cur = cursor_in(rect) if rect else None
                fh, fw = frame.shape[:2]
                sc = ui_scale(fh)
                if (fw, fh) != logged:
                    logged = (fw, fh)
                    self.log(f"STASH frame {fw}x{fh} scale={sc:.3f} window={'yes' if rect else 'no (whole monitor)'}")
                full = frame
                if sc != 1.0:
                    frame = cv2.resize(full, (round(fw / sc), REF_H), interpolation=cv2.INTER_AREA)
                    if cur:
                        cur = (round(cur[0] / sc), round(cur[1] / sc))
                self.watcher.feed(frame, cur, full, sc)
                if read_text and cur:
                    self.watcher.hover(frame, cur, read_text, full, sc)
                n += 1
                if read_boxes and rect and n % 2 == 0:
                    self.read_rewards(full, rect, read_boxes)
            except Exception as e:
                self.log(f"STASH grab error: {e}")
                time.sleep(1)
            time.sleep(max(0.0, GRAB_SEC - (time.time() - t0)))

    def read_rewards(self, full, rect, read_boxes):
        """Панель наград экспедиции: OCR выделенной области -> цены строк (2 раза в секунду)."""
        import rewards
        fr = self.cfg.get("reward_region")
        if not fr or not self.catalog:
            self.rewards = None
            return
        fh, fw = full.shape[:2]
        x, y = round(fr[0] * fw), round(fr[1] * fh)
        w, h = round(fr[2] * fw), round(fr[3] * fh)
        crop = full[max(0, y):y + h, max(0, x):x + w]
        if crop.size == 0:
            return
        if self.pricer is None or self.pricer.catalog_time != self.catalog.updated:
            self.pricer = rewards.Pricer(self.catalog)
            self.pricer.catalog_time = self.catalog.updated
        try:
            rows = rewards.read_panel(crop, read_boxes, self.pricer)
        except Exception as e:
            self.log(f"REWARDS error: {e}")
            rows = None
        sig = tuple((r["text"], round(r["divine"], 4)) for r in rows) if rows else None
        if sig != getattr(self, "rewards_sig", None):
            self.rewards_sig = sig
            if rows is None:
                self.log("REWARDS panel closed")
            else:
                self.log("REWARDS " + " | ".join(f"{r['text']!r} -> {r['name']} x{r['qty']} = "
                                                 + ("?" if r["unsure"] else f"{r['divine']:.4f} div") for r in rows))
                if self.cfg.get("stash_debug2"):
                    import stashscan
                    os.makedirs(self.debug_dir, exist_ok=True)
                    stashscan.imwrite(os.path.join(self.debug_dir, time.strftime("%Y%m%d-%H%M%S") + "_rewards.png"),
                                      crop)
        self.rewards = (rows, (rect[0] + x, rect[1] + y, w, h)) if rows else None

    def select_region(self, done=None):
        """Выделить панель наград мышью: полупрозрачное окно поверх игры, рамка от нажатия до отпускания.
        Это наше окно — в игру клики не попадают. Область хранится долями окна игры (любое разрешение)."""
        rect = game_rect()
        if rect is None:
            rect = (0, 0, self.win.winfo_screenwidth(), self.win.winfo_screenheight())
        gx, gy, gw, gh = rect
        sel = tk.Toplevel(self.win)
        sel.overrideredirect(True)
        sel.attributes("-topmost", True)
        sel.attributes("-alpha", 0.35)
        sel.geometry(f"{gw}x{gh}+{gx}+{gy}")
        cv = tk.Canvas(sel, bg="black", highlightthickness=0, cursor="crosshair")
        cv.pack(fill="both", expand=True)
        cv.create_text(gw / 2, 40, fill="white", font=("Segoe UI", 16, "bold"),
                       text=t("Обведи мышью список наград (строки с названиями). Esc — отмена"))
        st = {}

        def press(e):
            st["p"] = (e.x, e.y)
            st["r"] = cv.create_rectangle(e.x, e.y, e.x, e.y, outline="#66bb6a", width=3)

        def drag(e):
            if "r" in st:
                cv.coords(st["r"], *st["p"], e.x, e.y)

        def release(e):
            if "p" not in st:
                return
            x0, y0 = min(st["p"][0], e.x), min(st["p"][1], e.y)
            x1, y1 = max(st["p"][0], e.x), max(st["p"][1], e.y)
            sel.destroy()
            if x1 - x0 < 40 or y1 - y0 < 40:
                return
            self.cfg["reward_region"] = [x0 / gw, y0 / gh, (x1 - x0) / gw, (y1 - y0) / gh]
            self.app.save()
            self.log(f"REWARDS region {self.cfg['reward_region']} (game {gw}x{gh})")
            if done:
                done()

        cv.bind("<ButtonPress-1>", press)
        cv.bind("<B1-Motion>", drag)
        cv.bind("<ButtonRelease-1>", release)
        sel.bind("<Escape>", lambda e: sel.destroy())
        sel.focus_force()

    # ---------- окно ----------
    def refresh(self):
        if not self.win.winfo_exists():
            return
        if self.league_list is not None and tuple(self.cb_league.cget("values") or ()) != tuple(self.league_list):
            self.cb_league.configure(values=self.league_list)
            if self.league_list and self.v_league.get() not in self.league_list:
                self.v_league.set(self.league_list[0])         # первая — текущая лига (у poe.ninja она первой)
                self.change_league()
        w = self.watcher
        if self.error:
            self.status.configure(text=t("Ошибка: {e}", e=self.error))
        elif not w:
            cat = getattr(self, "loading", None)
            prog = cat.progress if cat else ""
            if prog.startswith("icons"):
                self.status.configure(text=t("Скачиваю значки предметов: {p} (только первый раз)", p=prog.split()[1]))
            elif prog:
                self.status.configure(text=t("Загружаю цены: {p}", p=prog.split()[1]))
            else:
                self.status.configure(text=t("Готовлю распознавание…"))
        else:
            rate = self.catalog.ex_per_div
            queued = w.q.qsize() + (1 if w.busy else 0)
            st = t("Стэш открыт") if w.open else t("Стэш закрыт")
            if queued:
                st += " · " + t("разбираю вкладок: {n}", n=queued)
            st += " · " + t("1 div = {ex} ex", ex=fmt(rate, 0))
            if self.catalog.updated:
                st += " · " + t("цены от {hm}", hm=time.strftime("%H:%M", time.localtime(self.catalog.updated)))
            if self.note:
                st = self.note + " · " + st
            if getattr(self, "learned", None):
                st += " · " + t("запомнено ячеек: {n}", n=self.learned.count())
            self.status.configure(text=st)
            if w.version != self.shown_version:          # перерисовываем только при новых данных
                self.shown_version = w.version
                self.sync_tabs()
                self.render_table()
                cats = {}
                for r in self.all_rows():
                    if not r.get("doubt"):
                        cats[r["category"]] = cats.get(r["category"], 0) + r["divine"]
                top = sorted(cats.items(), key=lambda kv: -kv[1])[:8]
                self.breakdown.configure(text="   ".join(f"{c}: {fmt(v, 1)} div" for c, v in top))
        self.win.after(UI_MS, self.refresh)

    def overlay_tick(self):
        if not self.running or not self.win.winfo_exists():
            return
        ov, w = self.overlay, self.watcher
        if ov:
            try:
                if w and self.catalog and self.cfg.get("stash_overlay", True):
                    import overlay
                    rect = game_rect()
                    ov.update(w.overlay(), rect, self.catalog.ex_per_div, overlay.game_foreground(),
                              scale=ui_scale(rect[3]) if rect else 1.0)
                else:
                    ov.hide()
                if self.reward_ov:
                    import overlay
                    rows, region = self.rewards or (None, None)
                    self.reward_ov.update_rewards(rows, region, self.catalog.ex_per_div if self.catalog else 0,
                                                  overlay.game_foreground())
            except Exception as e:
                self.log(f"OVERLAY error: {e}")
                ov.hide()
        self.win.after(OVERLAY_MS, self.overlay_tick)

    def set_debug(self, on):
        """Галочка «снимки для отладки» из окна настроек."""
        if self.watcher:
            self.watcher.debug_dir = self.debug_dir if on else None

    def refresh_prices_now(self):
        """Кнопка «Обновить цены сейчас» в настройках."""
        self.price_now.set()

    def show_panel(self):
        """Рамка вокруг области ячеек, которую программа нашла по надписи «STASH» (на 3 с) — проверка поиска."""
        import stashwatch
        w, rect = self.watcher, game_rect()
        if not w or not rect or not w.open or w.loc is None:
            return False
        k = ui_scale(rect[3])
        x = rect[0] + round((w.loc[0] + stashwatch.PANEL_OFF[0]) * k)
        y = rect[1] + round((w.loc[1] + stashwatch.PANEL_OFF[1]) * k)
        pw, ph = round(stashwatch.PANEL_OFF[2] * k), round(stashwatch.PANEL_OFF[3] * k)
        box = tk.Toplevel(self.win)
        box.overrideredirect(True)
        box.attributes("-topmost", True)
        box.configure(bg="#ff00ff")
        try:
            box.attributes("-transparentcolor", "#ff00ff")
        except tk.TclError:
            pass
        box.geometry(f"{pw}x{ph}+{x}+{y}")
        c = tk.Canvas(box, width=pw, height=ph, bg="#ff00ff", highlightthickness=0)
        c.pack()
        c.create_rectangle(2, 2, pw - 3, ph - 3, outline="#66bb6a", width=4)
        box.after(3000, box.destroy)
        return True

    def open_debug(self):
        os.makedirs(self.debug_dir, exist_ok=True)
        try:
            os.startfile(self.debug_dir)
        except AttributeError:
            pass

    def reset(self):
        if self.watcher:
            with self.watcher.lock:
                self.watcher.tabs.clear()
                self.watcher.done_keys.clear()
                self.watcher.tab_no.clear()
                self.watcher.version += 1
            for v, cb in self.tab_vars.values():
                cb.destroy()
            self.tab_vars.clear()
            self.watcher.last_snap_sig = None
            self.log("STASH reset")

    def close(self):
        self.running = False
        if self.overlay:
            self.overlay.destroy()
        if self.reward_ov:
            self.reward_ov.destroy()
        self.win.destroy()
        self.app.stash_win = None
