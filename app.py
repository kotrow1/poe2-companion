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
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

import i18n
import theme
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


# «О программе»: что умеет (заголовок, описание) — ключи для t()
ABOUT_FEATURES = (
    ("Подсчёт стэша",
     "Открой стэш в игре и переключай вкладки — каждая посчитается сама. Программа узнаёт стопки по значкам, "
     "читает количество и считает цену по poe.ninja. Итог по вкладкам и по всему стэшу — в окне «Стэш»; поиск, "
     "фильтр по сумме, «проверить» — где распознавание не уверено. Окно «Стэш» можно закрыть крестиком — "
     "подсчёт, ценники и награды работают дальше; открыть снова — «Подсчёт стэша»."),
    ("Цены на ячейках",
     "Поверх панели стэша у каждой стопки — её цена (дорогое в div, дешёвое в ex), итог — под панелью. "
     "Подписи прозрачны для мыши и прячутся, пока вкладка меняется."),
    ("Наведение мыши",
     "Наведи мышь на стопку — программа прочитает подсказку игры, исправит название и количество и запомнит "
     "ячейку (✓) — дальше эта вкладка считается точнее."),
    ("Цены poe.ninja",
     "Цены своей лиги обновляются сами (по умолчанию раз в час, «Цены» в настройках), итоги пересчитываются "
     "без перезапуска. Вкладки без стопок (вейстоуны, таблички) не считаются."),
    ("Экономика",
     "Вкладка «Экономика» в окне «Стэш»: что сильнее всего дорожает и дешевеет на poe.ninja за сутки или неделю, "
     "с фильтром по категории и объёму торгов (или только то, что есть у тебя). Клик по позиции — график её цены с "
     "начала лиги в div / ex / chaos, объём торгов и сколько стоила твоя стопка тогда и сейчас."),
    ("Награды экспедиции",
     "Выдели список наград один раз («Награды экспедиции» в настройках) — справа от каждой строки появится "
     "цена, самая дорогая — зелёным."),
    ("Помощник по актам",
     "По логу игры показывает текущую зону: уровень области и твой, боссов, постоянные бонусы (очки умений, "
     "сопротивления, дух), что дальше, таймер актов и заметки. Клик по совету — зачеркнуть. После кампании "
     "прячется сам."),
    ("Честная игра",
     "Программа только смотрит на экран и читает лог игры — ничего не нажимает и не кликает за тебя, "
     "не читает память игры и не меняет её файлы."),
)


class App:
    """Небольшое главное окно (язык, журнал, обновление); основная работа — окно «Стэш», оно открывается сразу."""
    app_dir = APP_DIR                       # для окна стэша

    def __init__(self, root, cfg):
        self.root, self.cfg = root, cfg
        self.upd = None                     # последний выпуск, если новее
        self.stash_win = None
        LOG.info("START version=%s frozen=%s lang=%s exe=%s", updater.VERSION, FROZEN, i18n.LANG,
                 sys.executable if FROZEN else APP_DIR)
        root.title(f"PoE2 Companion {updater.VERSION}")
        root.geometry("440x230")
        root.minsize(380, 170)
        theme.apply(root)
        self.acts = None
        self.build_main()
        root.after(200, self.start_acts)
        root.after(300, self.open_stash)
        root.after(4000, lambda: self.check_update(startup=True))   # при каждом запуске
        root.protocol("WM_DELETE_WINDOW", self.quit)

    def quit(self):
        """Выход из программы: сохранить вкладки стэша, закрыть все окна."""
        try:
            if self.stash():
                self.stash_win.close()
        except Exception as e:
            LOG.info("STASH close failed: %s", e)
        self.root.destroy()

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
        ttk.Button(f, text="☕ Buy me a coffee", style="Coffee.TButton",
                   command=lambda: webbrowser.open(updater.DONATE_URL)).grid(row=4, column=2, sticky="e", pady=(12, 0))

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

    SECTIONS = (("prices", "Цены"), ("stash", "Стэш"), ("rewards", "Награды экспедиции"),
                ("acts", "Помощник по актам"), ("general", "Общие"), ("about", "О программе"))

    def open_settings(self, section="prices"):
        """Настройки как в Exiled Exchange 2: разделы слева, страница справа. Всё применяется сразу."""
        if getattr(self, "settings_win", None) and self.settings_win.winfo_exists():
            self.settings_win.lift()
            return
        win = self.settings_win = tk.Toplevel(self.root)
        win.title(t("Настройки") + " — PoE2 Companion")
        win.after(50, lambda: (win.lift(), win.focus_force()))   # обычное окно (не поверх игры), но открыться — сверху
        win.geometry("840x640")
        win.minsize(720, 440)
        side = ttk.Frame(win, style="Side.TFrame", padding=(0, 10))
        side.pack(side="left", fill="y")
        bottom = ttk.Frame(win, padding=(16, 10))
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text=t("Закрыть"), command=win.destroy).pack(side="right")
        ttk.Separator(win).pack(side="bottom", fill="x")
        content = ttk.Frame(win, padding=(22, 16))
        content.pack(side="left", fill="both", expand=True)

        pages, cur = {}, tk.StringVar(value=section)
        for key, title in self.SECTIONS:
            pages[key] = ttk.Frame(content)
            pages[key].columnconfigure(2, weight=1)

        def show():
            for k, p in pages.items():
                if k == cur.get():
                    p.pack(fill="both", expand=True)
                else:
                    p.pack_forget()
        for key, title in self.SECTIONS:
            if key == "general":
                ttk.Separator(side).pack(fill="x", pady=8, padx=10)
            ttk.Radiobutton(side, text=t(title), value=key, variable=cur, style="Nav.TRadiobutton",
                            command=show, width=22).pack(fill="x")

        def head(f, title, hint=""):
            ttk.Label(f, text=t(title), style="Head.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
            if hint:
                ttk.Label(f, text=hint, style="Hint.TLabel", wraplength=540).grid(
                    row=1, column=0, columnspan=3, sticky="w", pady=(2, 10))

        # --- цены ---
        f = pages["prices"]
        head(f, "Цены", t("Цены берутся с poe.ninja и обновляются сами, без перезапуска."))
        ttk.Label(f, text=t("Обновлять цены poe.ninja")).grid(row=2, column=0, sticky="w", pady=4)
        names = {m: t(label) for m, label in PRICE_EVERY}
        v_every = tk.StringVar(value=names.get(int(self.cfg.get("price_minutes", 60)), names[60]))
        cb = ttk.Combobox(f, textvariable=v_every, values=list(names.values()), state="readonly", width=14)
        cb.grid(row=2, column=1, sticky="w", padx=10)

        def set_every(e=None):
            self.cfg["price_minutes"] = next(m for m, n in names.items() if n == v_every.get())
            save_config(self.cfg)
        cb.bind("<<ComboboxSelected>>", set_every)
        msg = ttk.Label(f, text="", style="Hint.TLabel")
        msg.grid(row=4, column=0, columnspan=3, sticky="w")

        def refresh_now():
            w = self.stash()
            if w:
                w.refresh_prices_now()
                msg.configure(text=t("Скачиваю цены… итог пересчитается сам"))
            else:
                msg.configure(text=t("Сначала открой окно «Стэш»"))
        ttk.Button(f, text=t("Обновить цены сейчас"), command=refresh_now).grid(row=3, column=0, sticky="w", pady=8)

        # --- стэш ---
        f = pages["stash"]
        head(f, "Стэш", t("Панель стэша программа находит сама по надписи «STASH» (любое разрешение)."))
        v_ov = tk.BooleanVar(value=self.cfg.get("stash_overlay", True))
        v_dbg = tk.BooleanVar(value=self.cfg.get("stash_debug2", False))
        v_top = tk.BooleanVar(value=self.cfg.get("stash_on_top", False))

        def set_flags():
            self.cfg["stash_overlay"], self.cfg["stash_debug2"] = v_ov.get(), v_dbg.get()
            self.cfg["stash_on_top"] = v_top.get()
            save_config(self.cfg)
            if self.stash():
                self.stash_win.set_debug(v_dbg.get())
                self.stash_win.set_on_top(v_top.get())
        ttk.Checkbutton(f, text=t("Цены на ячейках"), variable=v_ov, command=set_flags).grid(
            row=2, column=0, columnspan=3, sticky="w", pady=3)
        ttk.Checkbutton(f, text=t("Сохранять снимки для отладки"), variable=v_dbg, command=set_flags).grid(
            row=3, column=0, columnspan=3, sticky="w", pady=3)
        ttk.Checkbutton(f, text=t("Окно «Стэш» поверх других окон"), variable=v_top, command=set_flags).grid(
            row=6, column=0, columnspan=3, sticky="w", pady=3)
        msg2 = ttk.Label(f, text="", style="Hint.TLabel", wraplength=540)
        msg2.grid(row=5, column=0, columnspan=3, sticky="w")

        def check_panel():
            w = self.engine()
            if w.show_panel():
                msg2.configure(text=t("Зелёная рамка — область, которую считает программа."))
            else:
                msg2.configure(text=t("Открой стэш в игре, потом нажми ещё раз."))
        ttk.Button(f, text=t("Показать найденную панель"), command=check_panel).grid(row=4, column=0, sticky="w",
                                                                                    pady=8)

        # --- награды экспедиции ---
        f = pages["rewards"]
        head(f, "Награды экспедиции", t("Выдели список наград один раз — дальше цены появятся справа от строк сами."))
        msg3 = ttk.Label(f, style="Hint.TLabel", wraplength=540,
                         text=t("Область выделена") if self.cfg.get("reward_region") else "")
        msg3.grid(row=3, column=0, columnspan=3, sticky="w")

        def select():
            w = self.engine()
            w.select_region(lambda: msg3.configure(text=t("Область выделена")))

        def clear():
            self.cfg.pop("reward_region", None)
            save_config(self.cfg)
            msg3.configure(text=t("Область сброшена"))
        rr = ttk.Frame(f)
        rr.grid(row=2, column=0, columnspan=3, sticky="w", pady=8)
        ttk.Button(rr, text=t("Выделить панель наград"), command=select).pack(side="left")
        ttk.Button(rr, text=t("Сбросить"), command=clear).pack(side="left", padx=(8, 0))

        # --- помощник по актам ---
        f = pages["acts"]
        if self.acts:
            self.acts.settings(f, 0)
        else:
            head(f, "Помощник по актам", t("Помощник по актам не запустился — пришли companion.log"))

        # --- общие ---
        f = pages["general"]
        head(f, "Общие")
        ttk.Label(f, text=t("Язык")).grid(row=2, column=0, sticky="w", pady=4)
        v_lang = tk.StringVar(value=i18n.LANGS[i18n.LANG])
        cl = ttk.Combobox(f, textvariable=v_lang, values=list(i18n.LANGS.values()), state="readonly", width=14)
        cl.grid(row=2, column=1, sticky="w", padx=10)
        cl.bind("<<ComboboxSelected>>", lambda e: self.change_lang(v_lang.get()))

        # --- о программе ---
        self.build_about(pages["about"])
        show()

    def build_about(self, f):
        ttk.Label(f, text="PoE2 Companion", style="Head.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text=t("Версия {v} · Created by kotrow", v=updater.VERSION), style="Hint.TLabel").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(2, 8))
        box = ttk.Frame(f)
        box.grid(row=2, column=0, columnspan=3, sticky="nsew")
        f.rowconfigure(2, weight=1)
        txt = tk.Text(box, wrap="word", height=10, bg=theme.BG, fg=theme.TEXT, relief="flat", bd=0,
                      highlightthickness=0, font=theme.FONT, padx=0, pady=0, cursor="arrow")
        sb = ttk.Scrollbar(box, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)
        txt.tag_configure("h", font=("Segoe UI", 10, "bold"), spacing1=6)
        txt.tag_configure("p", foreground=theme.DIM, lmargin1=12, lmargin2=12, spacing3=2)
        for title, body in ABOUT_FEATURES:
            txt.insert("end", t(title) + "\n", "h")
            txt.insert("end", t(body) + "\n", "p")
        txt.configure(state="disabled")
        ttk.Label(f, text=t("Обновления проверяются сами: при запуске и каждые 6 часов."), style="Hint.TLabel",
                  wraplength=540).grid(row=3, column=0, columnspan=3, sticky="w", pady=(10, 0))
        row = ttk.Frame(f)
        row.grid(row=4, column=0, columnspan=3, sticky="w", pady=8)
        btn = ttk.Button(row, text=t("Проверить обновления"))
        btn.pack(side="left")
        inst = ttk.Button(row, text="", style="Accent.TButton", command=self.install_update)
        msg = ttk.Label(f, text="", style="Hint.TLabel", wraplength=540)
        msg.grid(row=5, column=0, columnspan=3, sticky="w")
        if self.upd:
            inst.configure(text=t("Установить версию {v}", v=self.upd["version"]))
            inst.pack(side="left", padx=(8, 0))

        def done(info, err):
            if not f.winfo_exists():
                return
            btn.state(["!disabled"])
            if err:
                msg.configure(text=t("Не удалось проверить: {e}", e=err))
            elif updater.is_newer(info["version"]):
                self.upd = info
                self.show_update()
                msg.configure(text=t("Есть новая версия {v}", v=info["version"]))
                inst.configure(text=t("Установить версию {v}", v=info["version"]))
                inst.pack(side="left", padx=(8, 0))
            else:
                msg.configure(text=t("Установлена последняя версия ({v})", v=updater.VERSION))

        def check_now():
            btn.state(["disabled"])
            msg.configure(text=t("Проверяю…"))

            def work():
                try:
                    info, err = updater.check(timeout=10), None
                    LOG.info("UPDATE manual latest=%s current=%s", info["version"], updater.VERSION)
                except updater.UpdateError as e:
                    info, err = None, str(e)
                    LOG.info("UPDATE manual check failed: %s", e)
                self.root.after(0, lambda: done(info, err))
            threading.Thread(target=work, daemon=True).start()
        btn.configure(command=check_now)

        links = ttk.Frame(f)
        links.grid(row=6, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Button(links, text=t("Что нового"), command=lambda: webbrowser.open(updater.RELEASES_URL)).pack(
            side="left")
        ttk.Button(links, text=t("Сообщить об ошибке"), command=lambda: webbrowser.open(updater.ISSUES_URL)).pack(
            side="left", padx=(8, 0))
        ttk.Button(links, text=t("Журнал"), command=self.open_diag).pack(side="left", padx=(8, 0))
        ttk.Button(links, text="☕ Buy me a coffee", style="Coffee.TButton",
                   command=lambda: webbrowser.open(updater.DONATE_URL)).pack(side="left", padx=(8, 0))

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
        self.open_settings("general")
        self.open_settings()
        if self.stash():
            messagebox.showinfo("PoE2 Companion", t("Язык окна «Стэш» сменится после перезапуска программы"))

    def log(self, msg):
        LOG.info("%s", msg)

    def save(self):
        save_config(self.cfg)

    def engine(self):
        """Подсчёт (захват экрана, ценники, награды) живёт в окне «Стэш»: если его нет — создать спрятанным."""
        if not self.stash():
            self.open_stash()
            self.stash_win.win.withdraw()
        return self.stash_win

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
        if startup or time.time() - last > UPDATE_EVERY:          # всегда включено (галочку убрали в 0.9.0)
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
        """Скачать в фоне с полосой прогресса (раньше окно «зависало» на 70 МБ, и его закрывали посреди
        скачивания), поставить и предложить перезапуск в новую версию."""
        if not self.upd or getattr(self, "installing", False):
            return
        self.installing = True
        info = self.upd
        dlg = tk.Toplevel(self.root)
        dlg.title("PoE2 Companion")
        dlg.configure(bg=theme.BG)
        dlg.resizable(False, False)
        dlg.transient(self.root)
        dlg.protocol("WM_DELETE_WINDOW", lambda: None)          # не закрывать посреди скачивания
        box = ttk.Frame(dlg, padding=16)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=t("Скачиваю версию {v}…", v=info["version"]), style="Head.TLabel").pack(anchor="w")
        bar = ttk.Progressbar(box, length=360, mode="determinate", maximum=100)
        bar.pack(fill="x", pady=(10, 4))
        lbl = ttk.Label(box, text="", style="Hint.TLabel")
        lbl.pack(anchor="w")
        state = {"done": 0, "total": 0}

        t_start = time.time()

        def progress(done, total):
            if done // 10_485_760 != state["done"] // 10_485_760:   # каждые 10 МБ — в журнал (скорость скачивания)
                LOG.info("UPDATE %.0f / %.0f MB, %.0f s", done / 1048576, total / 1048576, time.time() - t_start)
            state["done"], state["total"] = done, total

        def tick():
            if not dlg.winfo_exists() or not self.installing:
                return
            d, tot = state["done"], state["total"]
            if tot:
                bar.configure(value=100 * d / tot)
                lbl.configure(text=f"{d / 1048576:.1f} / {tot / 1048576:.1f} MB")
            elif d:
                lbl.configure(text=f"{d / 1048576:.1f} MB")
            dlg.after(150, tick)
        tick()

        def finish(err):
            self.installing = False
            dlg.destroy()
            if err:
                LOG.info("UPDATE install failed: %s", err)
                messagebox.showerror("PoE2 Companion", err)
                return
            LOG.info("UPDATE installed %s", info["version"])
            if not FROZEN:
                messagebox.showinfo("PoE2 Companion", t("Обновлено до {v} — перезапусти программу", v=info["version"]))
                return
            if messagebox.askyesno("PoE2 Companion", t("Обновлено до {v}. Перезапустить программу сейчас?",
                                                       v=info["version"])):
                self.restart()
            else:
                messagebox.showinfo("PoE2 Companion", t("Новая версия запустится при следующем запуске программы"))

        def work():
            LOG.info("UPDATE downloading %s -> %s", info["version"], sys.executable if FROZEN else APP_DIR)
            try:
                updater.install(info, progress=progress)
                err = None
            except updater.UpdateError as e:
                err = str(e)
            except Exception as e:                                   # не оставить окно прогресса висеть
                err = f"{type(e).__name__}: {e}"
            self.root.after(0, lambda: finish(err))
        threading.Thread(target=work, daemon=True).start()

    def restart(self):
        LOG.info("UPDATE restart %s", sys.executable)
        try:
            if self.stash():
                self.stash_win.close()                               # сохранить вкладки
        except Exception as e:
            LOG.info("UPDATE stash close failed: %s", e)
        try:
            updater.restart_exe()
        except Exception as e:
            LOG.info("UPDATE restart failed: %s", e)
            messagebox.showerror("PoE2 Companion", t("Не удалось перезапустить: {e}. Запусти программу вручную.", e=e))
        self.root.destroy()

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
        theme.apply(root)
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
    try:                                   # своя группа на панели задач (иначе при запуске из исходников — значок Python)
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("kotrow.PoE2Companion")
    except Exception:
        pass
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if FROZEN:
        updater.cleanup_old_exe()
    setup_diag_log()
    cfg = load_config()
    i18n.set_lang(cfg.get("lang") or "en")        # не выбран в настройках — английский
    root = tk.Tk()
    App(root, cfg)
    root.mainloop()


if __name__ == "__main__":
    main()
