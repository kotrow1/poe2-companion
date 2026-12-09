"""Окно «Подсчёт стэша»: игрок сам наводит на стопку и жмёт Ctrl+C — мы ловим буфер обмена,
берём название и количество, цену — с poe.ninja. Программа ничего не нажимает и не кликает."""
import ctypes
import json
import os
import threading
import time
import tkinter as tk
from tkinter import ttk

import stash
from i18n import t

POLL_MS = 250


def clipboard_seq():
    """Номер изменения буфера Windows: растёт при каждом копировании, даже если текст тот же."""
    try:
        return ctypes.windll.user32.GetClipboardSequenceNumber()
    except Exception:
        return None


def fmt(v, digits=1):
    return f"{v:,.{digits}f}".replace(",", " ")


class StashWindow:
    def __init__(self, app):
        self.app, self.cfg, self.log = app, app.cfg, app.log
        self.win = tk.Toplevel(app.root)
        self.win.title(t("Подсчёт стэша"))
        self.win.geometry("620x520")
        self.win.attributes("-topmost", True)
        self.tally = stash.Tally()
        self.catalog = None
        self.last_seq, self.last_text = clipboard_seq(), self._clip()
        self.hist_path = os.path.join(app.app_dir, "stash_history.json")
        self.build()
        self.load_prices()
        self.win.after(POLL_MS, self.poll)
        self.win.protocol("WM_DELETE_WINDOW", self.close)

    # ---------- окно ----------
    def build(self):
        f = ttk.Frame(self.win, padding=10)
        f.pack(fill="both", expand=True)
        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Label(top, text=t("Лига")).pack(side="left")
        self.v_league = tk.StringVar(value=self.cfg.get("league") or "Standard")
        self.cb = ttk.Combobox(top, textvariable=self.v_league, values=[self.v_league.get()], width=22)
        self.cb.pack(side="left", padx=6)
        self.cb.bind("<<ComboboxSelected>>", lambda e: self.load_prices(refresh=True))
        ttk.Button(top, text=t("Обновить цены"), command=lambda: self.load_prices(refresh=True)).pack(side="left")
        self.v_on = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text=t("Ловить Ctrl+C"), variable=self.v_on).pack(side="right")

        ttk.Label(f, text=t("Наведи на стопку в стэше и нажми Ctrl+C — она добавится сюда. Так по всем вкладкам."),
                  foreground="#9e9e9e", wraplength=590).pack(anchor="w", pady=(8, 4))
        self.status = ttk.Label(f, text="", foreground="#9e9e9e")
        self.status.pack(anchor="w")
        cols = ("qty", "each", "sum")
        self.tree = ttk.Treeview(f, columns=cols, show="tree headings", height=12)
        self.tree.heading("#0", text=t("Предмет"), anchor="w")
        self.tree.heading("qty", text=t("Шт."), anchor="e")
        self.tree.heading("each", text=t("Цена, ex"), anchor="e")
        self.tree.heading("sum", text=t("Сумма, ex"), anchor="e")
        self.tree.column("#0", width=290)
        for c, w in (("qty", 70), ("each", 90), ("sum", 110)):
            self.tree.column(c, width=w, anchor="e")
        self.tree.pack(fill="both", expand=True, pady=(4, 6))
        self.total = ttk.Label(f, text="", font=("Segoe UI", 12, "bold"))
        self.total.pack(anchor="w")
        self.prev = ttk.Label(f, text="", foreground="#9e9e9e")
        self.prev.pack(anchor="w")
        bot = ttk.Frame(f)
        bot.pack(fill="x", pady=(8, 0))
        ttk.Button(bot, text=t("Отменить последнее"), command=self.undo).pack(side="left")
        ttk.Button(bot, text=t("Очистить"), command=self.clear).pack(side="left", padx=6)
        ttk.Button(bot, text=t("Сохранить итог"), command=self.save_total).pack(side="right")
        self.render()

    def load_prices(self, refresh=False):
        league = self.v_league.get().strip() or "Standard"
        self.status.configure(text=t("Загружаю цены {league}…", league=league))

        def work():
            try:                                   # окно трогаем только из основного потока (через poll)
                cat = stash.Catalog(os.path.join(self.app.app_dir, "prices"), league, log=self.log).load(refresh)
                self._result = ("ok", cat, stash.leagues())
            except Exception as e:
                self.log(f"PRICES failed {league}: {e}")
                self._result = ("err", e, None)
        self._result = None
        threading.Thread(target=work, daemon=True).start()

    def prices_ready(self, cat, lg):
        self.catalog = cat
        self.cfg["league"] = cat.league
        self.app.save()
        self.cb.configure(values=lg or [cat.league])
        for ln in self.tally.lines:                    # переоценить уже набранное по новым ценам
            ln.price = cat.price(ln.name)
        when = time.strftime("%H:%M", time.localtime(cat.updated)) if cat.updated else "?"
        self.status.configure(text=t("Цены {league}: {n} предметов, обновлены в {when}; 1 div = {ex} ex",
                                     league=cat.league, n=len(cat.by_name), when=when, ex=fmt(cat.ex_per_div, 0)))
        self.render()

    # ---------- буфер обмена ----------
    def _clip(self):
        try:
            return self.win.clipboard_get() if hasattr(self, "win") else ""
        except tk.TclError:
            return ""

    def poll(self):
        res, self._result = getattr(self, "_result", None), None
        if res and res[0] == "ok":
            self.prices_ready(res[1], res[2])
        elif res:
            self.status.configure(text=t("Цены не загрузились: {e}", e=res[1]))
        try:
            seq = clipboard_seq()
            text = self._clip()
            changed = (seq != self.last_seq) if seq is not None else (text != self.last_text)
            self.last_seq, self.last_text = seq, text
            if changed and self.v_on.get() and self.catalog:
                parsed = stash.parse_clipboard(text)
                if parsed:
                    ln = self.tally.add(parsed[0], parsed[1], self.catalog)
                    self.log(f"STASH + {ln.qty} x {ln.name} = {ln.value:.4f} div" + ("" if ln.price else " (no price)"))
                    self.status.configure(text=t("Добавлено: {qty} × {name}", qty=ln.qty, name=ln.name) +
                                          ("" if ln.price else "  — " + t("нет цены на poe.ninja")))
                    self.render()
        finally:
            if self.win.winfo_exists():
                self.win.after(POLL_MS, self.poll)

    # ---------- список и итог ----------
    def render(self):
        self.tree.delete(*self.tree.get_children())
        rate = self.catalog.ex_per_div if self.catalog else 0
        for name, qty, price, value in self.tally.grouped():
            each = fmt(price.divine * rate, 1) if price and rate else "—"
            self.tree.insert("", "end", text=name, values=(fmt(qty, 0), each, fmt(value * rate, 0) if rate else "—"))
        div, unknown = self.tally.totals()
        self.total.configure(text=t("Итого: {div} div  ({ex} ex)", div=fmt(div, 2), ex=fmt(div * rate, 0)))
        prev = self.history()[-1:] if os.path.isfile(self.hist_path) else []
        txt = ""
        if prev:
            p = prev[0]
            txt = t("Прошлый итог {when}: {div} div", when=time.strftime("%d.%m %H:%M", time.localtime(p["time"])),
                    div=fmt(p["divine"], 2))
            if self.tally.lines:
                d = div - p["divine"]
                txt += "  (" + ("+" if d >= 0 else "") + fmt(d, 2) + " div)"
        if unknown:
            txt += ("\n" if txt else "") + t("Без цены: {names}", names=", ".join(sorted(set(unknown))[:6]))
        self.prev.configure(text=txt)

    def undo(self):
        ln = self.tally.undo()
        if ln:
            self.log(f"STASH undo {ln.qty} x {ln.name}")
        self.render()

    def clear(self):
        self.tally = stash.Tally()
        self.render()

    def history(self):
        try:
            with open(self.hist_path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return []

    def save_total(self):
        div, _ = self.tally.totals()
        h = self.history()[-199:]
        h.append({"time": time.time(), "league": self.catalog.league if self.catalog else "", "divine": div,
                  "lines": len(self.tally.lines)})
        try:
            with open(self.hist_path, "w", encoding="utf-8") as f:
                json.dump(h, f)
        except OSError:
            pass
        self.log(f"STASH saved total {div:.2f} div ({len(self.tally.lines)} lines)")
        self.status.configure(text=t("Итог сохранён"))
        self.render()

    def close(self):
        self.win.destroy()
        self.app.stash_win = None
