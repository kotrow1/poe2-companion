"""
PoE2 Companion — помощник по актам Path of Exile 2.

Читает лог игры (Client.txt): в какой ты зоне, её уровень, твой уровень — и показывает поверх игры
короткие советы по зоне, свои заметки, следующую зону и таймер прохождения.
Программа ничего не нажимает и не кликает в игре: только читает лог и показывает окно.
"""
import json
import logging
import logging.handlers
import os
import traceback
import sys
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

try:
    import sv_ttk
except ImportError:
    sv_ttk = None

import i18n
import updater
from i18n import t
from logwatch import Area, LevelUp, LogTail, Zone, find_log
from paths import APP_DIR, FROZEN
from route import Notes, Route, Splits, fmt_time, level_advice

RES_DIR = getattr(sys, "_MEIPASS", APP_DIR)          # данные, вшитые в exe (маршрут)
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
DEFAULTS = {"log_path": "", "lang": "", "alpha": 0.86, "font": 11, "overlay": True,
            "locked": False, "x": None, "y": 60, "auto_update": True}
GREEN, AMBER, RED, GRAY, TEXT = "#66bb6a", "#ffb300", "#ef5350", "#9e9e9e", "#eeeeee"
POLL_MS = 400
LOG = logging.getLogger("companion")


def setup_diag_log():
    """Журнал программы companion.log рядом с ней: что прочитала из лога игры и что показала.
    До 1 МБ + одна старая копия. Пишем только строки зон/уровней — не чат."""
    LOG.setLevel(logging.INFO)
    if LOG.handlers:
        return
    try:
        h = logging.handlers.RotatingFileHandler(os.path.join(APP_DIR, "companion.log"), maxBytes=1_000_000,
                                                 backupCount=1, encoding="utf-8")
    except OSError:
        return
    h.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    LOG.addHandler(h)
UPDATE_EVERY = 6 * 3600


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def route_path():
    local = os.path.join(APP_DIR, "data", "route.json")      # обновляемый файл рядом с программой
    return local if os.path.isfile(local) else os.path.join(RES_DIR, "data", "route.json")


class App:
    def __init__(self, root, cfg):
        self.root, self.cfg = root, cfg
        self.route = Route.load(route_path())
        self.notes = Notes(os.path.join(APP_DIR, "notes.json"))
        self.splits = Splits(os.path.join(APP_DIR, "splits.json"))
        self.tail = None
        self.zone_name, self.zone = "", None
        self.area_level, self.pending_area = 0, None
        self.char, self.char_level = "", 0
        self.upd = None                     # последний выпуск, если новее
        LOG.info("START version=%s frozen=%s lang=%s route=%s zones=%d", updater.VERSION, FROZEN, i18n.LANG,
                 route_path(), len(self.route.zones))
        root.title(f"PoE2 Companion {updater.VERSION}")
        root.geometry("460x330")
        root.minsize(420, 300)
        if sv_ttk:
            sv_ttk.set_theme("dark")
        self.build_main()
        self.build_overlay()
        self.open_log(cfg.get("log_path") or find_log())
        root.after(POLL_MS, self.poll)
        root.after(4000, self.check_update)

    # ======== главное окно: настройки ========
    def build_main(self):
        f = ttk.Frame(self.root, padding=14)
        f.pack(fill="both", expand=True)
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text="PoE2 Companion", font=("Segoe UI", 14, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text=t("Лог игры")).grid(row=1, column=0, sticky="w", pady=(10, 2))
        self.log_lbl = ttk.Label(f, text="", foreground=GRAY, wraplength=300)
        self.log_lbl.grid(row=1, column=1, sticky="w", pady=(10, 2))
        ttk.Button(f, text=t("Выбрать…"), command=self.pick_log).grid(row=1, column=2, sticky="e", pady=(10, 2))
        self.state_lbl = ttk.Label(f, text="", wraplength=420)
        self.state_lbl.grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 8))

        self.v_overlay = tk.BooleanVar(value=self.cfg["overlay"])
        self.v_locked = tk.BooleanVar(value=self.cfg["locked"])
        ttk.Checkbutton(f, text=t("Показывать окно поверх игры"), variable=self.v_overlay,
                        command=self.apply).grid(row=3, column=0, columnspan=3, sticky="w")
        ttk.Checkbutton(f, text=t("Закрепить окно (не двигать мышью)"), variable=self.v_locked,
                        command=self.apply).grid(row=4, column=0, columnspan=3, sticky="w")
        row = ttk.Frame(f)
        row.grid(row=5, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Label(row, text=t("Прозрачность")).pack(side="left")
        self.v_alpha = tk.DoubleVar(value=self.cfg["alpha"])
        ttk.Scale(row, from_=0.4, to=1.0, variable=self.v_alpha, length=110,
                  command=lambda e: self.apply()).pack(side="left", padx=(6, 14))
        ttk.Label(row, text=t("Шрифт")).pack(side="left")
        self.v_font = tk.IntVar(value=self.cfg["font"])
        ttk.Spinbox(row, from_=8, to=20, textvariable=self.v_font, width=4,
                    command=self.apply).pack(side="left", padx=6)
        row2 = ttk.Frame(f)
        row2.grid(row=6, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Label(row2, text=t("Язык")).pack(side="left")
        self.v_lang = tk.StringVar(value=i18n.LANGS[i18n.LANG])
        cb = ttk.Combobox(row2, textvariable=self.v_lang, values=list(i18n.LANGS.values()), state="readonly", width=10)
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self.change_lang())
        ttk.Button(row2, text=t("Сбросить таймер"), command=self.reset_timer).pack(side="left", padx=(14, 0))
        ttk.Button(row2, text=t("Журнал"), command=self.open_diag).pack(side="left", padx=(8, 0))
        ttk.Button(f, text=t("Подсчёт стэша"), command=self.open_stash).grid(row=7, column=2, sticky="e", pady=(10, 0))
        self.upd_btn = ttk.Button(f, text="", command=self.install_update)
        self.about = ttk.Label(f, text=t("Версия {v} · Created by kotrow", v=updater.VERSION), foreground=GRAY,
                               cursor="hand2")
        self.about.grid(row=8, column=0, columnspan=3, sticky="w", pady=(12, 0))
        self.about.bind("<Button-1>", lambda e: webbrowser.open(updater.RELEASES_URL))

    def apply(self):
        try:
            font = int(self.v_font.get())
        except (tk.TclError, ValueError):
            font = self.cfg["font"]
        self.cfg.update(overlay=self.v_overlay.get(), locked=self.v_locked.get(),
                        alpha=round(float(self.v_alpha.get()), 2), font=max(8, min(20, font)))
        save_config(self.cfg)
        self.ov.attributes("-alpha", self.cfg["alpha"])
        if self.cfg["overlay"]:
            self.ov.deiconify()
        else:
            self.ov.withdraw()
        self.render()

    def change_lang(self):
        code = next(c for c, n in i18n.LANGS.items() if n == self.v_lang.get())
        if code == i18n.LANG:
            return
        self.cfg["lang"] = code
        save_config(self.cfg)
        i18n.set_lang(code)
        for w in self.root.winfo_children():
            if w is not self.ov:
                w.destroy()
        self.build_main()
        self.show_log_state()
        self.render()

    def pick_log(self):
        p = filedialog.askopenfilename(title="Client.txt", filetypes=[("Client.txt", "Client.txt"), ("*", "*")])
        if p:
            self.open_log(p)

    def open_log(self, path):
        self.tail = LogTail(path) if path and os.path.isfile(path) else None
        LOG.info("GAMELOG %s %s", "open" if self.tail else "not-found", path or "-")
        if self.tail:
            self.cfg["log_path"] = path
            save_config(self.cfg)
        self.show_log_state()

    def show_log_state(self):
        if self.tail:
            self.log_lbl.configure(text=self.tail.path, foreground=GRAY)
        else:
            self.log_lbl.configure(text=t("не найден — укажи Client.txt в папке игры (logs)"), foreground=AMBER)

    # для окна стэша
    app_dir = APP_DIR

    def log(self, msg):
        LOG.info("%s", msg)

    def save(self):
        save_config(self.cfg)

    def open_stash(self):
        from stashwin import StashWindow
        if getattr(self, "stash_win", None) and self.stash_win.win.winfo_exists():
            self.stash_win.win.lift()
            return
        self.stash_win = StashWindow(self)

    def open_diag(self):
        p = os.path.join(APP_DIR, "companion.log")
        if not os.path.isfile(p):
            messagebox.showinfo("PoE2 Companion", t("Журнал пока пуст"))
            return
        try:
            os.startfile(p)                     # Windows: откроется в Блокноте
        except AttributeError:
            webbrowser.open("file://" + p)

    def reset_timer(self):
        self.splits.start, self.splits.marks = time.time(), {}
        self.render()

    # ======== окно поверх игры ========
    def build_overlay(self):
        ov = self.ov = tk.Toplevel(self.root)
        ov.overrideredirect(True)
        ov.attributes("-topmost", True)
        ov.attributes("-alpha", self.cfg["alpha"])
        ov.configure(bg="#151515")
        self.ov_text = tk.Text(ov, width=46, height=8, bg="#151515", fg=TEXT, relief="flat", bd=0,
                               wrap="word", padx=10, pady=6, cursor="arrow", highlightthickness=0)
        self.ov_text.pack(side="left", fill="both", expand=True)
        side = tk.Frame(ov, bg="#151515")
        side.pack(side="right", fill="y")
        tk.Button(side, text="✎", command=self.edit_note, bg="#262626", fg=TEXT, relief="flat", bd=0,
                  padx=6, activebackground="#333333").pack(pady=(6, 0))
        for tag, color in (("head", TEXT), ("dim", GRAY), ("ok", GREEN), ("warn", AMBER), ("bad", RED),
                           ("note", "#80cbc4")):
            self.ov_text.tag_configure(tag, foreground=color)
        for w in (ov, self.ov_text):
            w.bind("<ButtonPress-1>", self.drag_start)
            w.bind("<B1-Motion>", self.drag_move)
            w.bind("<ButtonRelease-1>", self.drag_end)
        ov.update_idletasks()
        x = self.cfg["x"] if self.cfg["x"] is not None else ov.winfo_screenwidth() - 520
        ov.geometry(f"+{int(x)}+{int(self.cfg['y'])}")
        if not self.cfg["overlay"]:
            ov.withdraw()

    def drag_start(self, e):
        self._drag = None if self.cfg["locked"] else (e.x_root - self.ov.winfo_x(), e.y_root - self.ov.winfo_y())

    def drag_move(self, e):
        if getattr(self, "_drag", None):
            self.ov.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def drag_end(self, e):
        if getattr(self, "_drag", None):
            self.cfg["x"], self.cfg["y"] = self.ov.winfo_x(), self.ov.winfo_y()
            save_config(self.cfg)
        self._drag = None

    def edit_note(self):
        if not self.zone_name:
            return
        win = tk.Toplevel(self.root)
        win.title(t("Заметка: {zone}", zone=self.zone_name))
        win.attributes("-topmost", True)
        txt = tk.Text(win, width=50, height=6, wrap="word")
        txt.pack(fill="both", expand=True, padx=8, pady=8)
        txt.insert("1.0", self.notes.get(self.zone_name))
        txt.focus_set()

        def done():
            self.notes.set(self.zone_name, txt.get("1.0", "end"))
            LOG.info("NOTE zone=%r saved=%s", self.zone_name, bool(self.notes.get(self.zone_name)))
            win.destroy()
            self.render()
        ttk.Button(win, text=t("Сохранить"), command=done).pack(pady=(0, 8))

    def render(self):
        w = self.ov_text
        w.configure(state="normal", font=("Segoe UI", self.cfg["font"]))
        w.delete("1.0", "end")
        if not self.tail:
            w.insert("end", t("Укажи лог игры в окне программы"), "warn")
        elif not self.zone_name:
            w.insert("end", t("Зайди в игру — зона появится здесь"), "dim")
        else:
            z = self.zone
            head = (t("Акт {n}", n=z.act) + " · " if z else "") + self.zone_name
            w.insert("end", head + "\n", "head")
            lv = []
            if self.area_level:
                lv.append(t("область {n}", n=self.area_level))
            if self.char_level:
                lv.append(t("ты {n}", n=self.char_level))
            if lv:
                w.insert("end", " · ".join(lv) + "\n", "dim")
            kind, msg = level_advice(self.char_level, self.area_level)
            if msg:
                w.insert("end", msg + "\n", "bad" if kind in ("over", "under") else "warn")
            if z and z.boss:
                w.insert("end", t("Босс: {name}", name=z.boss) + "\n", "warn")
            for tip in self.route.tips(z, i18n.LANG):
                w.insert("end", "• " + tip + "\n")
            note = self.notes.get(self.zone_name)
            if note:
                w.insert("end", "✎ " + note + "\n", "note")
            if z is None:
                w.insert("end", t("Советов к этой зоне нет — добавь свою заметку ✎") + "\n", "dim")
            elif z.draft and self.route.tips(z, i18n.LANG):
                w.insert("end", t("советы — черновик, сверяются с 1.0") + "\n", "dim")
            nxt = self.route.next_zone(z)
            if nxt:
                w.insert("end", t("Дальше: {name}", name=nxt.name) + "\n", "ok")
        if self.splits.start:
            line = "⏱ " + fmt_time(self.splits.elapsed())
            act = self.zone.act if self.zone else 0
            d = self.splits.delta(act)
            if d is not None:
                line += "   " + t("акт {n}: {d}", n=act, d=("-" if d < 0 else "+") + fmt_time(abs(d)))
            w.insert("end", line, "dim")
        w.update_idletasks()
        try:                                  # экранные строки с учётом переносов, а не строки текста
            lines = w.count("1.0", "end", "displaylines")[0]
        except (tk.TclError, TypeError):
            lines = int(w.index("end-1c").split(".")[0])
        w.configure(height=max(3, min(18, lines)), state="disabled")
        if hasattr(self, "state_lbl"):
            who = f"{self.char} · {self.char_level}" if self.char else t("персонаж ещё не виден в логе")
            self.state_lbl.configure(text=t("Сейчас: {zone} · {who}", zone=self.zone_name or "—", who=who))

    # ======== цикл ========
    def poll(self):
        changed = False
        try:
            if self.tail:
                self.tail.read_events()
                for line, ev in self.tail.trace:          # по порядку: строка лога, потом как её поняли
                    LOG.info("%s %s", "RAW" if ev else "UNPARSED", line[-300:])
                    if ev:
                        changed = True
                        self.handle(ev)
                self.tail.trace.clear()
            if changed or self.splits.start:
                self.render()
        except Exception:
            LOG.error("ERROR %s", traceback.format_exc())
        self.root.after(POLL_MS if not self.splits.start else 1000, self.poll)

    def handle(self, ev):
        if isinstance(ev, Area):
            self.pending_area = ev.level
            LOG.info("AREA level=%d code=%s", ev.level, ev.code)
        elif isinstance(ev, Zone):
            self.zone_name = ev.name
            self.zone = self.route.find(ev.name)
            if self.pending_area:
                self.area_level, self.pending_area = self.pending_area, None
            before = dict(self.splits.marks)
            self.splits.on_zone(self.zone)
            z = self.zone
            kind, _ = level_advice(self.char_level, self.area_level)
            nxt = self.route.next_zone(z)
            LOG.info("ZONE %r -> %s | area=%s char=%s advice=%s | boss=%r tips=%d note=%s | next=%r",
                     ev.name, f"act {z.act} #{z.index}" + (" town" if z.town else "") if z else "NOT-IN-ROUTE",
                     self.area_level or "?", self.char_level or "?", kind or "ok", z.boss if z else "",
                     len(self.route.tips(z, i18n.LANG)), bool(self.notes.get(ev.name)), nxt.name if nxt else None)
            for act, sec in self.splits.marks.items():
                if act not in before:
                    LOG.info("SPLIT act=%d time=%s best=%s", act, fmt_time(sec), fmt_time(self.splits.best.get(act, sec)))
        elif isinstance(ev, LevelUp):
            self.char, self.char_level = ev.character, ev.level
            LOG.info("LEVEL %s (%s) -> %d", ev.character, ev.char_class, ev.level)

    # ======== обновления ========
    def check_update(self):
        last = self.cfg.get("last_update_check", 0)
        if self.cfg.get("auto_update", True) and time.time() - last > UPDATE_EVERY:
            self.cfg["last_update_check"] = time.time()
            save_config(self.cfg)
            try:
                info = updater.check(timeout=6)
                LOG.info("UPDATE latest=%s current=%s", info["version"], updater.VERSION)
                if updater.is_newer(info["version"]):
                    self.upd = info
                    self.upd_btn.configure(text=t("Установить версию {v}", v=info["version"]))
                    self.upd_btn.grid(row=7, column=0, columnspan=2, sticky="w", pady=(10, 0))
            except updater.UpdateError as e:
                LOG.info("UPDATE check failed: %s", e)
        self.root.after(30 * 60 * 1000, self.check_update)

    def install_update(self):
        if not self.upd:
            return
        try:
            updater.install(self.upd)
            LOG.info("UPDATE installed %s", self.upd["version"])
        except updater.UpdateError as e:
            LOG.info("UPDATE install failed: %s", e)
            messagebox.showerror("PoE2 Companion", str(e))
            return
        messagebox.showinfo("PoE2 Companion", t("Обновлено до {v} — перезапусти программу", v=self.upd["version"]))


def selftest():
    """PoE2Companion.exe --selftest (для CI): импорты, окно, маршрут — пишет selftest.txt рядом с exe."""
    import traceback
    out, code = [f"PoE2 Companion {updater.VERSION}, frozen={FROZEN}"], 0
    try:
        r = Route.load(route_path())
        out.append(f"route: {len(r.zones)} zones")
        import cv2
        import mss  # noqa: F401
        import stashscan
        import stashwatch  # noqa: F401
        with open(os.path.join(RES_DIR, "data", "digits.json"), encoding="utf-8") as f:
            stashscan.DigitReader(json.load(f))
        assert cv2.imread(os.path.join(RES_DIR, "data", "stash_banner.png")) is not None, "stash_banner.png"
        out.append(f"stash: opencv {cv2.__version__}, digits + banner ok")
        import overlay
        out.append(f"overlay: {overlay.short(2.5, 100)}")
        try:                                  # Windows OCR (подсказка при наведении): есть ли пакет языка
            import ocr
            ocr.WinOCR()
            out.append("winocr ok")
        except Exception as e:
            out.append(f"winocr: {e}")
        root = tk.Tk()
        if sv_ttk:
            sv_ttk.set_theme("dark")
        root.destroy()
        out.append("tk ok")
    except Exception:
        out.append(traceback.format_exc())
        code = 1
    with open(os.path.join(APP_DIR, "selftest.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    return code


def main():
    try:                                   # реальные пиксели экрана: иначе при масштабе Windows >100% снимок съедет
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if FROZEN:
        updater.cleanup_old_exe()
    setup_diag_log()
    cfg = load_config()
    i18n.set_lang(cfg.get("lang") or i18n.detect())
    root = tk.Tk()
    App(root, cfg)
    root.mainloop()


if __name__ == "__main__":
    main()
