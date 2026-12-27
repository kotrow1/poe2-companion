"""
PoE2 Companion — оценка стэша Path of Exile 2 по ценам poe.ninja.

Смотрит на экран, пока открыт стэш: узнаёт стопки на вкладках и показывает их стоимость прямо на ячейках.
Программа ничего не нажимает и не кликает в игре: только читает экран и показывает окна.
"""
import json
import logging
import logging.handlers
import os
import sys
import time
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

try:
    import sv_ttk
except ImportError:
    sv_ttk = None

import i18n
import updater
from i18n import t
from paths import APP_DIR, FROZEN, show_in_folder

RES_DIR = getattr(sys, "_MEIPASS", APP_DIR)          # данные, вшитые в exe (цифры, надпись «STASH»)
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
DEFAULTS = {"lang": "", "auto_update": True}
GRAY = "#9e9e9e"
LOG = logging.getLogger("companion")
UPDATE_EVERY = 6 * 3600
PRICE_EVERY = ((15, "15 минут"), (30, "30 минут"), (60, "1 час"), (180, "3 часа"), (360, "6 часов"))


def setup_diag_log():
    """Журнал программы companion.log рядом с ней. До 1 МБ + одна старая копия."""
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


class App:
    """Небольшое главное окно (язык, журнал, обновление); основная работа — окно «Стэш», оно открывается сразу."""
    app_dir = APP_DIR                       # для окна стэша

    def __init__(self, root, cfg):
        self.root, self.cfg = root, cfg
        self.upd = None                     # последний выпуск, если новее
        self.stash_win = None
        LOG.info("START version=%s frozen=%s lang=%s", updater.VERSION, FROZEN, i18n.LANG)
        root.title(f"PoE2 Companion {updater.VERSION}")
        root.geometry("440x230")
        root.minsize(380, 170)
        if sv_ttk:
            sv_ttk.set_theme("dark")
        self.acts = None
        self.build_main()
        root.after(200, self.start_acts)     # после того как тема применилась (update_idletasks раньше ломал sv_ttk)
        root.after(300, self.open_stash)
        root.after(4000, lambda: self.check_update(startup=True))   # при каждом запуске

    def build_main(self):
        f = self.frame = ttk.Frame(self.root, padding=14)
        f.pack(fill="both", expand=True)
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text="PoE2 Companion", font=("Segoe UI", 14, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text=t("Оценка стэша по ценам poe.ninja"), foreground=GRAY).grid(
            row=1, column=0, columnspan=3, sticky="w")
        self.acts_lbl = ttk.Label(f, text="", foreground=GRAY, wraplength=380)
        self.acts_lbl.grid(row=5, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Button(f, text=t("Подсчёт стэша"), command=self.open_stash).grid(row=2, column=0, sticky="w", pady=(12, 0))
        row = ttk.Frame(f)
        row.grid(row=2, column=1, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(row, text=t("⚙ Настройки"), command=self.open_settings).pack(side="left")
        ttk.Button(row, text=t("Журнал"), command=self.open_diag).pack(side="left", padx=(8, 0))
        self.upd_btn = ttk.Button(f, text="", command=self.install_update)
        if self.upd:
            self.show_update()
        self.about = ttk.Label(f, text=t("Версия {v} · Created by kotrow", v=updater.VERSION), foreground=GRAY,
                               cursor="hand2")
        self.about.grid(row=4, column=0, columnspan=3, sticky="w", pady=(12, 0))
        self.about.bind("<Button-1>", lambda e: webbrowser.open(updater.RELEASES_URL))

    def start_acts(self):
        try:
            from acts import ActHelper
            self.acts = ActHelper(self.root, self.cfg, lambda: save_config(self.cfg))
        except Exception:
            import traceback
            LOG.error("ERROR acts %s", traceback.format_exc())
        self.show_acts_state()

    def show_acts_state(self):
        if self.acts and self.acts_lbl.winfo_exists():
            self.acts_lbl.configure(text=self.acts.status())
        self.root.after(1000, self.show_acts_state)

    def stash(self):
        w = self.stash_win
        return w if w and w.win.winfo_exists() else None

    def open_settings(self):
        if getattr(self, "settings_win", None) and self.settings_win.winfo_exists():
            self.settings_win.lift()
            return
        win = self.settings_win = tk.Toplevel(self.root)
        win.title(t("Настройки"))
        win.attributes("-topmost", True)
        win.resizable(False, False)
        f = ttk.Frame(win, padding=14)
        f.pack(fill="both", expand=True)

        ttk.Label(f, text=t("Цены"), font=("Segoe UI", 11, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text=t("Обновлять цены poe.ninja")).grid(row=1, column=0, sticky="w", pady=4)
        names = {m: t(label) for m, label in PRICE_EVERY}
        v_every = tk.StringVar(value=names.get(int(self.cfg.get("price_minutes", 60)), names[60]))
        cb = ttk.Combobox(f, textvariable=v_every, values=list(names.values()), state="readonly", width=14)
        cb.grid(row=1, column=1, sticky="w", padx=6)

        def set_every(e=None):
            self.cfg["price_minutes"] = next(m for m, n in names.items() if n == v_every.get())
            save_config(self.cfg)
        cb.bind("<<ComboboxSelected>>", set_every)
        msg = ttk.Label(f, text="", foreground=GRAY)
        msg.grid(row=3, column=0, columnspan=3, sticky="w")

        def refresh_now():
            w = self.stash()
            if w:
                w.refresh_prices_now()
                msg.configure(text=t("Скачиваю цены… итог пересчитается сам"))
            else:
                msg.configure(text=t("Сначала открой окно «Стэш»"))
        ttk.Button(f, text=t("Обновить цены сейчас"), command=refresh_now).grid(row=2, column=0, sticky="w", pady=4)

        ttk.Label(f, text=t("Стэш"), font=("Segoe UI", 11, "bold")).grid(row=4, column=0, columnspan=3, sticky="w",
                                                                        pady=(12, 0))
        v_ov = tk.BooleanVar(value=self.cfg.get("stash_overlay", True))
        v_dbg = tk.BooleanVar(value=self.cfg.get("stash_debug2", False))

        def set_flags():
            self.cfg["stash_overlay"], self.cfg["stash_debug2"] = v_ov.get(), v_dbg.get()
            save_config(self.cfg)
            if self.stash():
                self.stash_win.set_debug(v_dbg.get())
        ttk.Checkbutton(f, text=t("Цены на ячейках"), variable=v_ov, command=set_flags).grid(
            row=5, column=0, columnspan=3, sticky="w")
        ttk.Checkbutton(f, text=t("Сохранять снимки для отладки"), variable=v_dbg, command=set_flags).grid(
            row=6, column=0, columnspan=3, sticky="w")
        msg2 = ttk.Label(f, text=t("Панель стэша программа находит сама по надписи «STASH» (любое разрешение)."),
                         foreground=GRAY, wraplength=360)
        msg2.grid(row=8, column=0, columnspan=3, sticky="w")

        def check_panel():
            w = self.stash()
            if w and w.show_panel():
                msg2.configure(text=t("Зелёная рамка — область, которую считает программа."))
            else:
                msg2.configure(text=t("Открой окно «Стэш» и стэш в игре, потом нажми ещё раз."))
        ttk.Button(f, text=t("Показать найденную панель"), command=check_panel).grid(row=7, column=0, sticky="w",
                                                                                    pady=4)

        ttk.Label(f, text=t("Награды экспедиции"), font=("Segoe UI", 11, "bold")).grid(
            row=20, column=0, columnspan=3, sticky="w", pady=(12, 0))
        msg3 = ttk.Label(f, foreground=GRAY, wraplength=360, text=t("Область выделена") if self.cfg.get(
            "reward_region") else t("Выдели список наград один раз — дальше цены появятся справа от строк сами."))
        msg3.grid(row=22, column=0, columnspan=3, sticky="w")

        def select():
            w = self.stash()
            if not w:
                msg3.configure(text=t("Сначала открой окно «Стэш»"))
                return
            w.select_region(lambda: msg3.configure(text=t("Область выделена")))

        def clear():
            self.cfg.pop("reward_region", None)
            save_config(self.cfg)
            msg3.configure(text=t("Область сброшена"))
        rr = ttk.Frame(f)
        rr.grid(row=21, column=0, columnspan=3, sticky="w", pady=4)
        ttk.Button(rr, text=t("Выделить панель наград"), command=select).pack(side="left")
        ttk.Button(rr, text=t("Сбросить"), command=clear).pack(side="left", padx=(8, 0))

        if self.acts:
            self.acts.settings(f, 23)
        ttk.Label(f, text=t("Программа"), font=("Segoe UI", 11, "bold")).grid(row=30, column=0, columnspan=3,
                                                                              sticky="w", pady=(12, 0))
        ttk.Label(f, text=t("Язык")).grid(row=31, column=0, sticky="w", pady=4)
        v_lang = tk.StringVar(value=i18n.LANGS[i18n.LANG])
        cl = ttk.Combobox(f, textvariable=v_lang, values=list(i18n.LANGS.values()), state="readonly", width=14)
        cl.grid(row=31, column=1, sticky="w", padx=6)
        cl.bind("<<ComboboxSelected>>", lambda e: self.change_lang(v_lang.get()))
        v_upd = tk.BooleanVar(value=self.cfg.get("auto_update", True))

        def set_upd():
            self.cfg["auto_update"] = v_upd.get()
            save_config(self.cfg)
        ttk.Checkbutton(f, text=t("Проверять обновления программы"), variable=v_upd, command=set_upd).grid(
            row=32, column=0, columnspan=3, sticky="w")
        ttk.Button(f, text=t("Закрыть"), command=win.destroy).grid(row=33, column=2, sticky="e", pady=(12, 0))

    def change_lang(self, label):
        code = next(c for c, n in i18n.LANGS.items() if n == label)
        if code == i18n.LANG:
            return
        self.cfg["lang"] = code
        save_config(self.cfg)
        i18n.set_lang(code)
        self.frame.destroy()
        self.build_main()
        if self.acts:
            self.acts.render()
        self.settings_win.destroy()
        self.open_settings()
        if self.stash():
            messagebox.showinfo("PoE2 Companion", t("Язык окна «Стэш» сменится после его повторного открытия"))

    def log(self, msg):
        LOG.info("%s", msg)

    def save(self):
        save_config(self.cfg)

    def open_stash(self):
        from stashwin import StashWindow
        if self.stash():
            self.stash_win.win.deiconify()
            self.stash_win.win.lift()
            return
        self.stash_win = StashWindow(self)

    def open_diag(self):
        p = os.path.join(APP_DIR, "companion.log")
        if not os.path.isfile(p):
            messagebox.showinfo("PoE2 Companion", t("Журнал пока пуст"))
            return
        show_in_folder(p)

    def show_update(self):
        self.upd_btn.configure(text=t("Установить версию {v}", v=self.upd["version"]))
        self.upd_btn.grid(row=3, column=0, columnspan=3, sticky="w", pady=(10, 0))

    # ======== обновления ========
    def check_update(self, startup=False):
        last = self.cfg.get("last_update_check", 0)
        if self.cfg.get("auto_update", True) and (startup or time.time() - last > UPDATE_EVERY):
            self.cfg["last_update_check"] = time.time()
            save_config(self.cfg)
            try:
                info = updater.check(timeout=6)
                LOG.info("UPDATE latest=%s current=%s", info["version"], updater.VERSION)
                if updater.is_newer(info["version"]):
                    self.upd = info
                    self.show_update()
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
    """PoE2Companion.exe --selftest (для CI): импорты, окно, распознавание — пишет selftest.txt рядом с exe."""
    import traceback
    out, code = [f"PoE2 Companion {updater.VERSION}, frozen={FROZEN}"], 0
    try:
        import cv2
        import mss  # noqa: F401
        import stashscan
        import stashwatch  # noqa: F401
        with open(os.path.join(RES_DIR, "data", "digits.json"), encoding="utf-8") as f:
            stashscan.DigitReader(json.load(f))
        assert stashscan.imread(os.path.join(RES_DIR, "data", "stash_banner.png")) is not None, "stash_banner.png"
        out.append(f"stash: opencv {cv2.__version__}, digits + banner ok")
        import overlay
        out.append(f"overlay: {overlay.short(2.5, 100)}")
        import acts
        from route import Route
        out.append(f"route: {len(Route.load(acts.route_path()).zones)} zones")
        import rewards
        assert rewards.parse_row("1x Thaumaturgic Flux (Level 19)") == (1, "Thaumaturgic Flux", 19)
        out.append("rewards ok")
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
