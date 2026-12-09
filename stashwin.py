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


class StashWindow:
    def __init__(self, app):
        self.app, self.cfg, self.log = app, app.cfg, app.log
        self.win = tk.Toplevel(app.root)
        self.win.title(t("Стэш"))
        self.win.geometry("560x480")
        self.win.attributes("-topmost", True)
        self.watcher, self.catalog, self.error, self.loading = None, None, "", None
        self.running = True
        self.debug_dir = os.path.join(app.app_dir, "stash_debug")
        self.build()
        league = self.v_league.get().strip() or "Standard"       # поля окна читаем здесь: из потока нельзя
        debug = self.debug_dir if self.v_debug.get() else None
        threading.Thread(target=self.init_engine, args=(league, debug), daemon=True).start()
        self.win.after(UI_MS, self.refresh)
        self.win.protocol("WM_DELETE_WINDOW", self.close)

    def build(self):
        f = ttk.Frame(self.win, padding=10)
        f.pack(fill="both", expand=True)
        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Label(top, text=t("Лига")).pack(side="left")
        self.v_league = tk.StringVar(value=self.cfg.get("league") or "Standard")
        ttk.Entry(top, textvariable=self.v_league, width=18).pack(side="left", padx=6)
        self.v_debug = tk.BooleanVar(value=self.cfg.get("stash_debug", True))
        ttk.Checkbutton(top, text=t("Сохранять снимки для отладки"), variable=self.v_debug,
                        command=self.toggle_debug).pack(side="right")
        ttk.Label(f, text=t("Открой стэш в игре и переключай вкладки — каждая посчитается сама."),
                  foreground="#9e9e9e", wraplength=530).pack(anchor="w", pady=(8, 4))
        self.status = ttk.Label(f, text=t("Загружаю цены и значки…"), foreground="#9e9e9e")
        self.status.pack(anchor="w")
        self.tree = ttk.Treeview(f, columns=("n", "ex", "div"), show="tree headings", height=10)
        self.tree.heading("#0", text=t("Вкладка"), anchor="w")
        self.tree.heading("n", text=t("Стопок"), anchor="e")
        self.tree.heading("ex", text="ex", anchor="e")
        self.tree.heading("div", text="div", anchor="e")
        self.tree.column("#0", width=230)
        for c, w in (("n", 70), ("ex", 110), ("div", 90)):
            self.tree.column(c, width=w, anchor="e")
        self.tree.pack(fill="both", expand=True, pady=(4, 6))
        self.total = ttk.Label(f, text="", font=("Segoe UI", 12, "bold"))
        self.total.pack(anchor="w")
        bot = ttk.Frame(f)
        bot.pack(fill="x", pady=(8, 0))
        ttk.Button(bot, text=t("Сбросить"), command=self.reset).pack(side="left")
        ttk.Button(bot, text=t("Папка отладки"), command=self.open_debug).pack(side="right")

    # ---------- запуск: цены, значки, распознаватель ----------
    def init_engine(self, league, debug):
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
            banner = cv2.imread(os.path.join(RES_DIR, "data", "stash_banner.png"))
            self.catalog = cat
            self.watcher = stashwatch.Watcher(banner, scanner, digits, cat, log=self.log,
                                              debug_dir=debug)
            self.cfg["league"] = league
            self.log(f"STASH engine ready: {len(scanner.t)} icons, league={league}")
        except Exception as e:
            import traceback
            self.error = str(e)
            self.log(f"STASH engine failed: {e}\n{traceback.format_exc()}")
            return
        self.grab_loop()

    def grab_loop(self):
        """Кадры окна игры -> наблюдатель (только чтение экрана)."""
        try:
            import mss
            import numpy as np
        except ImportError as e:
            self.error = str(e)
            return
        sct = mss.mss()
        while self.running:
            t0 = time.time()
            rect = game_rect()
            if rect:
                x, y, w, h = rect
                mon = {"left": x, "top": y, "width": w, "height": h}
            else:
                mon = sct.monitors[1]
            try:
                frame = np.asarray(sct.grab(mon))[..., :3]
                self.watcher.feed(np.ascontiguousarray(frame))
            except Exception as e:
                self.log(f"STASH grab error: {e}")
                time.sleep(1)
            time.sleep(max(0.0, GRAB_SEC - (time.time() - t0)))

    # ---------- окно ----------
    def refresh(self):
        if not self.win.winfo_exists():
            return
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
            self.status.configure(text=st)
            self.tree.delete(*self.tree.get_children())
            with w.lock:
                tabs = sorted(w.tabs.items(), key=lambda kv: -kv[1]["divine"])
            for i, (key, tab) in enumerate(tabs, 1):
                label = f"{i}. {tab['name']}  ({time.strftime('%H:%M', time.localtime(tab['time']))})"
                pid = self.tree.insert("", "end", text=label, values=(len(tab["items"]), fmt(tab["divine"] * rate, 0),
                                                                       fmt(tab["divine"], 2)))
                for it in sorted(tab["items"], key=lambda x: -x["divine"])[:40]:
                    self.tree.insert(pid, "end", text=f"{it['qty']} × {it['name']}" + ("" if it["priced"] else " ?"),
                                     values=("", fmt(it["divine"] * rate, 0), fmt(it["divine"], 3)))
            total = w.total()
            self.total.configure(text=t("Итого: {div} div  ({ex} ex)", div=fmt(total, 2), ex=fmt(total * rate, 0)))
        self.win.after(UI_MS, self.refresh)

    def toggle_debug(self):
        self.cfg["stash_debug"] = self.v_debug.get()
        self.app.save()
        if self.watcher:
            self.watcher.debug_dir = self.debug_dir if self.v_debug.get() else None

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
            self.watcher.last_snap_sig = None
            self.log("STASH reset")

    def close(self):
        self.running = False
        self.win.destroy()
        self.app.stash_win = None
