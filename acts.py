"""Помощник по актам: читает лог игры (Client.txt) и показывает поверх игры советы по текущей зоне.
После кампании (первая карта / области 65+) окно прячется само; новый персонаж в кампании — показывается снова.
Ничего не нажимает: только читает лог и показывает окно."""
import logging
import os
import sys
import time
import tkinter as tk
import traceback
from tkinter import filedialog, ttk

import i18n
from i18n import t
from logwatch import Area, LevelUp, LogTail, Zone, find_log
from paths import APP_DIR
from route import Notes, Route, Splits, fmt_time, level_advice, stage

RES_DIR = getattr(sys, "_MEIPASS", APP_DIR)
GREEN, AMBER, RED, GRAY, TEXT = "#66bb6a", "#ffb300", "#ef5350", "#9e9e9e", "#eeeeee"
POLL_MS = 400
LOG = logging.getLogger("companion")
DEFAULTS = {"acts": True, "acts_endgame": False, "log_path": "", "alpha": 0.86, "font": 11, "locked": False,
            "x": None, "y": 60}


def route_path():
    local = os.path.join(APP_DIR, "data", "route.json")      # обновляемый файл рядом с программой
    return local if os.path.isfile(local) else os.path.join(RES_DIR, "data", "route.json")


class ActHelper:
    def __init__(self, root, cfg, save):
        self.root, self.cfg, self.save = root, cfg, save
        for k, v in DEFAULTS.items():
            cfg.setdefault(k, v)
        self.route = Route.load(route_path())
        self.notes = Notes(os.path.join(APP_DIR, "notes.json"))
        self.splits = Splits(os.path.join(APP_DIR, "splits.json"))
        self.tail = None
        self.zone_name, self.zone = "", None
        self.area_level, self.pending_area, self.pending_code = 0, None, ""
        self.char, self.char_level = "", 0
        LOG.info("ACTS route=%s zones=%d enabled=%s endgame=%s", route_path(), len(self.route.zones),
                 cfg["acts"], cfg["acts_endgame"])
        self.build_overlay()
        self.open_log(cfg.get("log_path") or find_log())
        root.after(POLL_MS, self.poll)

    # ======== состояние ========
    def visible(self):
        return bool(self.cfg["acts"]) and not self.cfg["acts_endgame"]

    def status(self):
        """Строка для главного окна."""
        if not self.cfg["acts"]:
            return t("Помощник по актам выключен")
        if not self.tail:
            return t("Помощник по актам: лог игры не найден — укажи Client.txt в настройках")
        if self.cfg["acts_endgame"]:
            return t("Кампания пройдена — помощник по актам спрятан (новый персонаж — покажется сам)")
        who = f"{self.char} · {self.char_level}" if self.char else t("персонаж ещё не виден в логе")
        return t("Сейчас: {zone} · {who}", zone=self.zone_name or "—", who=who)

    def apply(self):
        self.ov.attributes("-alpha", self.cfg["alpha"])
        if self.visible():
            self.ov.deiconify()
        else:
            self.ov.withdraw()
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
            self.save()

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
                           ("note", "#80cbc4"), ("done", "#6d6d6d")):
            self.ov_text.tag_configure(tag, foreground=color)
        self.ov_text.tag_configure("done", overstrike=True)
        for w in (ov, self.ov_text):
            w.bind("<ButtonPress-1>", self.drag_start)
            w.bind("<B1-Motion>", self.drag_move)
            w.bind("<ButtonRelease-1>", self.drag_end)
        x = self.cfg["x"] if self.cfg["x"] is not None else ov.winfo_screenwidth() - 520
        ov.geometry(f"+{int(x)}+{int(self.cfg['y'])}")
        if not self.visible():
            ov.withdraw()

    def drag_start(self, e):
        self._press = (e.x_root, e.y_root)
        self._drag = None if self.cfg["locked"] else (e.x_root - self.ov.winfo_x(), e.y_root - self.ov.winfo_y())

    def drag_move(self, e):
        if getattr(self, "_drag", None):
            self.ov.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def drag_end(self, e):
        p = getattr(self, "_press", None)
        moved = p is None or abs(e.x_root - p[0]) + abs(e.y_root - p[1]) > 4
        if getattr(self, "_drag", None) and moved:
            self.cfg["x"], self.cfg["y"] = self.ov.winfo_x(), self.ov.winfo_y()
            self.save()
        self._drag = None
        if not moved and e.widget is self.ov_text:          # клик без перетаскивания — по совету: зачеркнуть
            tags = self.ov_text.tag_names(f"@{e.x},{e.y}")
            key = next((tg[4:] for tg in tags if tg.startswith("tip:")), None)
            if key is not None:
                self.toggle_done(key)

    # ======== выполненные советы (по клику) ========
    def done_set(self):
        """Зачёркнутые советы текущего персонажа: {"зона|номер"} (новый персонаж — свой список)."""
        return self.cfg.setdefault("acts_done", {}).setdefault(self.char or "_", [])

    def toggle_done(self, key):
        done = self.done_set()
        if key in done:
            done.remove(key)
        else:
            done.append(key)
        self.save()
        LOG.info("ACTS tip %s %s (char %s)", key, "done" if key in done else "undone", self.char or "?")
        self.render()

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
            w.insert("end", t("Укажи лог игры в настройках"), "warn")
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
                w.insert("end", t("Босс: {name}", name=z.boss_name(i18n.LANG)) + "\n", "warn")
            done = self.done_set()
            for i, tip in enumerate(self.route.tips(z, i18n.LANG)):
                key = f"{z.name if z else self.zone_name}|{i}"
                if key in done:
                    w.insert("end", "✓ " + tip + "\n", ("done", "tip:" + key))
                else:
                    w.insert("end", "• " + tip + "\n", ("tip:" + key,))
            note = self.notes.get(self.zone_name)
            if note:
                w.insert("end", "✎ " + note + "\n", "note")
            if z and z.draft and self.route.tips(z, i18n.LANG):
                w.insert("end", t("советы — черновик, сверяются с 1.0") + "\n", "dim")
            nxt = self.route.next_zone(z)
            if nxt:
                w.insert("end", t("Дальше: {name}", name=nxt.title(i18n.LANG)) + "\n", "ok")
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

    def set_endgame(self, on, why):
        if bool(self.cfg["acts_endgame"]) == on:
            return
        self.cfg["acts_endgame"] = on
        self.save()
        LOG.info("ACTS %s (%s)", "campaign done — overlay hidden" if on else "campaign again — overlay shown", why)
        self.apply()

    def handle(self, ev):
        if isinstance(ev, Area):
            self.pending_area, self.pending_code = ev.level, ev.code
            LOG.info("AREA level=%d code=%s", ev.level, ev.code)
        elif isinstance(ev, Zone):
            self.zone_name = ev.name
            self.zone = self.route.find(ev.name)
            if self.pending_area:
                self.area_level, self.pending_area = self.pending_area, None
            z = self.zone
            st = stage(self.pending_code, self.area_level, bool(z and not z.town))
            if st:
                self.set_endgame(st == "endgame", f"{ev.name} {self.pending_code} level {self.area_level}")
            before = dict(self.splits.marks)
            self.splits.on_zone(self.zone)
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

    # ======== раздел в настройках ========
    def settings(self, f, row):
        """Раздел «Помощник по актам» в окне настроек; row — первая строка сетки. -> следующая свободная строка."""
        ttk.Label(f, text=t("Помощник по актам"), style="Head.TLabel").grid(
            row=row, column=0, columnspan=3, sticky="w", pady=(0, 8))
        v_on = tk.BooleanVar(value=self.cfg["acts"])
        v_lock = tk.BooleanVar(value=self.cfg["locked"])

        def flags():
            self.cfg["acts"], self.cfg["locked"] = v_on.get(), v_lock.get()
            self.save()
            self.apply()
        ttk.Checkbutton(f, text=t("Показывать советы по зонам поверх игры (сам прячется после кампании)"),
                        variable=v_on, command=flags).grid(row=row + 1, column=0, columnspan=3, sticky="w")
        ttk.Checkbutton(f, text=t("Закрепить окно (не двигать мышью)"), variable=v_lock, command=flags).grid(
            row=row + 2, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text=t("Лог игры")).grid(row=row + 3, column=0, sticky="w", pady=(8, 0))
        lbl = ttk.Label(f, style="Hint.TLabel", wraplength=520,
                        text=self.tail.path if self.tail else t("не найден — укажи Client.txt в папке игры (logs)"))
        lbl.grid(row=row + 3, column=1, columnspan=2, sticky="w", padx=10, pady=(8, 0))
        lg = ttk.Frame(f)
        lg.grid(row=row + 4, column=0, columnspan=3, sticky="w", pady=(4, 8))

        def pick():
            self.pick_log()
            if self.tail:
                lbl.configure(text=self.tail.path)
        ttk.Button(lg, text=t("Выбрать…"), command=pick).pack(side="left")

        def show():
            from paths import show_in_folder
            if self.tail and self.cfg.get("log_path"):
                show_in_folder(self.cfg["log_path"])
        ttk.Button(lg, text=t("Показать в папке"), command=show).pack(side="left", padx=(8, 0))
        rw = ttk.Frame(f)
        rw.grid(row=row + 5, column=0, columnspan=3, sticky="w", pady=4)
        ttk.Label(rw, text=t("Прозрачность")).pack(side="left")
        v_alpha = tk.DoubleVar(value=self.cfg["alpha"])
        v_font = tk.IntVar(value=self.cfg["font"])

        def look(*_):
            try:
                font = int(v_font.get())
            except (tk.TclError, ValueError):
                font = self.cfg["font"]
            self.cfg.update(alpha=round(float(v_alpha.get()), 2), font=max(8, min(20, font)))
            self.save()
            self.apply()
        ttk.Scale(rw, from_=0.4, to=1.0, variable=v_alpha, length=110, command=look).pack(side="left", padx=(6, 14))
        ttk.Label(rw, text=t("Шрифт")).pack(side="left")
        ttk.Spinbox(rw, from_=8, to=20, textvariable=v_font, width=4, command=look).pack(side="left", padx=6)
        ttk.Button(rw, text=t("Сбросить таймер"), command=self.reset_timer).pack(side="left", padx=(10, 0))
        if self.cfg["acts_endgame"]:
            def again():
                self.set_endgame(False, "button")
                b.destroy()
            b = ttk.Button(f, text=t("Показать снова (кампания пройдена)"), command=again)
            b.grid(row=row + 6, column=0, columnspan=3, sticky="w", pady=4)
        return row + 7
