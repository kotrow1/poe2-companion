"""Вкладка «Экономика» окна «Стэш»: что дорожает и дешевеет (poe.ninja), по клику — динамика цены позиции."""
import os
import threading
import time
import tkinter as tk
from tkinter import ttk

import economy
import stash
import theme
from i18n import t

CATS = ("", ) + stash.CATEGORIES
CAT_LABEL = {"Ritual": "Ritual (омены)", "SoulCores": "Soul Cores", "UncutGems": "Uncut Gems",
             "LineageSupportGems": "Lineage Gems"}
UNIT_LABEL = {"divine": "div", "exalted": "ex", "chaos": "chaos"}


def fmt_price(v, unit):
    if v <= 0:
        s = "0"
    elif v >= 100:
        s = f"{v:,.0f}".replace(",", " ")
    elif v >= 10:
        s = f"{v:.1f}"
    elif v >= 0.1:
        s = f"{v:.2f}"
    else:
        s = f"{v:.4f}"
    return f"{s} {UNIT_LABEL[unit]}"


def fmt_pct(v):
    return ("+" if v > 0 else "−" if v < 0 else "") + f"{abs(v):.1f}%"


class EconomyPage:
    def __init__(self, parent, sw):
        self.sw, self.cfg = sw, sw.cfg
        self.f = ttk.Frame(parent, padding=(0, 10, 0, 0))
        self.rows = {}                       # iid -> Price
        self.sel = None                      # выбранная позиция
        self.hist = None                     # {валюта: [(время, цена, объём)]}
        self.loading = None
        self.drawn_key = None
        self.build()

    # ---------- вид ----------
    def build(self):
        f = self.f
        flt = ttk.Frame(f)
        flt.pack(fill="x")
        ttk.Label(flt, text=t("Период")).pack(side="left")
        self.v_period = tk.StringVar(value=self.cfg.get("econ_period", "7d"))
        for key, label in (("1d", "24 ч"), ("7d", "7 дней")):
            ttk.Radiobutton(flt, text=t(label), value=key, variable=self.v_period, command=self.changed,
                            style="Seg.TRadiobutton").pack(side="left", padx=(4, 0))
        ttk.Label(flt, text=t("Категория")).pack(side="left", padx=(16, 6))
        self.v_cat = tk.StringVar(value=self.cfg.get("econ_cat", ""))
        self.cat_keys = {t("Все"): ""}
        self.cat_keys.update({t(CAT_LABEL.get(c, c)): c for c in stash.CATEGORIES})
        names = list(self.cat_keys)
        self.cb_cat = ttk.Combobox(flt, values=names, state="readonly", width=16)
        self.cb_cat.set(next((k for k, v in self.cat_keys.items() if v == self.v_cat.get()), t("Все")))
        self.cb_cat.bind("<<ComboboxSelected>>", lambda e: self.changed())
        self.cb_cat.pack(side="left")
        ttk.Label(flt, text=t("Торгов в сутки от, div")).pack(side="left", padx=(16, 6))
        self.v_vol = tk.StringVar(value=str(self.cfg.get("econ_min_volume", economy.MIN_VOLUME_DIV)))
        self.v_vol.trace_add("write", lambda *a: self.changed())
        ttk.Entry(flt, textvariable=self.v_vol, width=6).pack(side="left")
        self.v_mine = tk.BooleanVar(value=bool(self.cfg.get("econ_mine")))
        ttk.Checkbutton(flt, text=t("Только то, что есть в стэше"), variable=self.v_mine,
                        command=self.changed).pack(side="left", padx=(16, 0))

        lists = ttk.Frame(f)
        lists.pack(fill="both", expand=True, pady=(10, 10))
        lists.columnconfigure(0, weight=1, uniform="l")
        lists.columnconfigure(1, weight=1, uniform="l")
        lists.rowconfigure(1, weight=1)
        self.trees = {}
        for col, (key, title, color) in enumerate((("up", "Дорожает", theme.GREEN), ("down", "Дешевеет", theme.RED))):
            ttk.Label(lists, text=t(title), style="Head.TLabel", foreground=color).grid(
                row=0, column=col, sticky="w", padx=(0 if col == 0 else 10, 0), pady=(0, 4))
            wrap = ttk.Frame(lists)
            wrap.grid(row=1, column=col, sticky="nsew", padx=(0 if col == 0 else 10, 0))
            tree = ttk.Treeview(wrap, columns=("price", "chg", "mine"), show="tree headings", selectmode="browse",
                                style="Stash.Treeview", height=8)
            for c, text, w, anchor in (("#0", t("Позиция"), 210, "w"), ("price", t("Цена"), 80, "e"),
                                       ("chg", t("Изменение"), 100, "e"), ("mine", t("У тебя"), 64, "e")):
                tree.heading(c, text=text, anchor=anchor)
                tree.column(c, width=w, anchor=anchor, stretch=(c == "#0"))
            tree.tag_configure("alt", background=theme.ROW_ALT)
            tree.tag_configure("chg", foreground=color)
            tree.tag_configure("mine", foreground=theme.GOLD)
            sb = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=sb.set)
            tree.pack(side="left", fill="both", expand=True)
            sb.pack(side="left", fill="y")
            tree.bind("<<TreeviewSelect>>", lambda e, k=key: self.pick(k))
            self.trees[key] = tree

        det = ttk.Frame(f, style="Card.TFrame", padding=(12, 8))
        det.pack(fill="x")
        head = ttk.Frame(det, style="Card.TFrame")
        head.pack(fill="x")
        self.d_icon = ttk.Label(head, style="Card.TLabel")
        self.d_icon.pack(side="left")
        self.d_title = ttk.Label(head, text=t("Выбери позицию в списке — здесь будет динамика её цены"),
                                 style="Card.TLabel", font=("Segoe UI", 11, "bold"))
        self.d_title.pack(side="left", padx=(6, 0))
        self.v_unit = tk.StringVar(value=self.cfg.get("econ_unit", "divine"))
        for key in reversed(economy.UNITS):
            ttk.Radiobutton(head, text=UNIT_LABEL[key], value=key, variable=self.v_unit, command=self.unit_changed,
                            style="Seg.TRadiobutton").pack(side="right", padx=(4, 0))
        self.d_info = ttk.Label(det, text="", style="CardHint.TLabel")
        self.d_info.pack(anchor="w", pady=(4, 0))
        self.chart = tk.Canvas(det, bg=theme.PANEL, highlightthickness=0, height=190)
        self.chart.pack(fill="x", pady=(6, 0))
        self.chart.bind("<Configure>", lambda e: self.draw())
        self.d_mine = ttk.Label(det, text="", style="Card.TLabel")
        self.d_mine.pack(anchor="w", pady=(4, 0))

    # ---------- данные ----------
    def changed(self):
        self.cfg["econ_cat"] = self.cat_keys.get(self.cb_cat.get(), "")
        self.cfg["econ_period"] = self.v_period.get()
        self.cfg["econ_mine"] = self.v_mine.get()
        try:
            self.cfg["econ_min_volume"] = float(self.v_vol.get().replace(",", ".") or 0)
        except ValueError:
            pass
        self.drawn_key = None
        self.refresh()

    def mine(self):
        w = self.sw.watcher
        if not w:
            return {}
        with w.lock:
            return economy.mine_from_tabs(w.tabs)

    def refresh(self):
        """Перерисовать списки, если что-то поменялось (цены, фильтры, стэш). Вызывает окно «Стэш»."""
        cat = self.sw.catalog
        if not cat:
            return
        mine = self.mine()
        key = (cat.updated, self.v_period.get(), self.cfg.get("econ_cat", ""), self.cfg.get("econ_min_volume"),
               self.v_mine.get(), tuple(sorted(mine.items())))
        if key == self.drawn_key:
            return
        self.drawn_key = key
        up, down = economy.movers(cat, self.v_period.get(), self.cfg.get("econ_cat", ""),
                                  float(self.cfg.get("econ_min_volume", economy.MIN_VOLUME_DIV)),
                                  mine if self.v_mine.get() else None)
        rate, unit = self.sw.small()
        from overlay import short
        self.rows = {}
        for k, rows in (("up", up), ("down", down)):
            tree = self.trees[k]
            tree.delete(*tree.get_children())
            for i, (p, ch) in enumerate(rows):
                iid = f"{k}{i}"
                self.rows[iid] = p
                tags = ["chg"] + (["alt"] if i % 2 else [])
                tree.insert("", "end", iid=iid, text="  " + p.name, image=self.sw.icon(p.name),
                            values=(short(p.divine, rate, unit), fmt_pct(ch), mine.get(p.name, "") or ""), tags=tags)
            if not rows:
                tree.insert("", "end", text="  " + t("нет позиций — ослабь фильтр"), values=("", "", ""))

    def pick(self, key):
        sel = self.trees[key].selection()
        if not sel or sel[0] not in self.rows:
            return
        other = self.trees["down" if key == "up" else "up"]
        other.selection_remove(*other.selection())
        p = self.rows[sel[0]]
        if self.sel is p:
            return
        self.sel, self.hist = p, None
        self.d_icon.configure(image=self.sw.icon(p.name))
        self.d_title.configure(text=p.name)
        self.d_info.configure(text=t("Загружаю историю цены с poe.ninja…"))
        self.d_mine.configure(text="")
        self.draw()
        league = self.sw.v_league.get()
        cache = os.path.join(self.sw.app.app_dir, "prices")

        def work():
            try:
                h, err = economy.history(cache, league, p), None
            except Exception as e:
                h, err = None, str(e)
                self.sw.log(f"ECONOMY history {p.name}: {e}")
            self.sw.win.after(0, lambda: self.loaded(p, h, err))
        threading.Thread(target=work, daemon=True).start()

    def loaded(self, p, h, err):
        if p is not self.sel:
            return                              # пока качали, выбрали другое
        if err:
            self.d_info.configure(text=t("Не удалось загрузить историю: {e}", e=err))
            return
        self.hist = h
        self.draw()

    def unit_changed(self):
        self.cfg["econ_unit"] = self.v_unit.get()
        self.draw()

    # ---------- график ----------
    def draw(self):
        cv = self.chart
        cv.delete("all")
        W, H = max(300, cv.winfo_width()), max(120, cv.winfo_height())
        p, h = self.sel, self.hist
        if not p or not h:
            return
        unit = self.v_unit.get()
        pts = economy.series(h, unit, p.name)
        if len(pts) < 2:
            cv.create_text(W / 2, H / 2, text=t("У poe.ninja нет истории этой позиции в {u}", u=UNIT_LABEL[unit]),
                           fill=theme.DIM, font=("Segoe UI", 9))
            self.d_info.configure(text="")
            return
        qty = self.mine().get(p.name, 0)
        s = economy.summary(pts, qty)
        days = round((pts[-1][0] - pts[0][0]) / 86400) + 1
        self.d_info.configure(text=t("{d} дн. на poe.ninja: было {a} → сейчас {b} ({c}) · мин {lo} · макс {hi} · "
                                     "торгов за сутки ~{v} div",
                                     d=days, a=fmt_price(s["first"], unit), b=fmt_price(s["last"], unit),
                                     c=fmt_pct(s["change"]), lo=fmt_price(s["low"], unit),
                                     hi=fmt_price(s["high"], unit), v=f"{(p.volume or 0):.0f}"))
        if qty:
            diff = s["now"] - s["was"]
            self.d_mine.configure(
                text=t("Твои {n} шт: было {a} → сейчас {b} ({c})", n=qty, a=fmt_price(s["was"], unit),
                       b=fmt_price(s["now"], unit), c=("+" if diff >= 0 else "−") + fmt_price(abs(diff), unit)),
                foreground=theme.GREEN if diff >= 0 else theme.RED)
        else:
            self.d_mine.configure(text="")
        pad_l, pad_r, pad_t, pad_b, vol_h = 8, 78, 10, 20, 34
        t0, t1 = pts[0][0], pts[-1][0]
        lo, hi = s["low"], s["high"]
        if hi - lo < 1e-12:
            lo, hi = lo * 0.95, hi * 1.05 + 1e-9
        span = hi - lo
        lo, hi = max(0.0, lo - span * 0.08), hi + span * 0.08
        plot_b = H - pad_b - vol_h - 6
        x = lambda tt: pad_l + (W - pad_l - pad_r) * (tt - t0) / max(1.0, t1 - t0)
        y = lambda v: pad_t + (plot_b - pad_t) * (1 - (v - lo) / (hi - lo))
        for frac in (0, 0.5, 1):
            v = lo + (hi - lo) * frac
            cv.create_line(pad_l, y(v), W - pad_r, y(v), fill=theme.BORDER, dash=(2, 4))
            cv.create_text(W - pad_r + 6, y(v), text=fmt_price(v, unit), anchor="w", fill=theme.DIM,
                           font=("Segoe UI", 8))
        vmax = max(v for _, _, v in pts) or 1
        bw = max(2, (W - pad_l - pad_r) / len(pts) * 0.6)
        for tt, _r, v in pts:                                 # объём торгов — столбики внизу
            bh = vol_h * v / vmax
            cv.create_rectangle(x(tt) - bw / 2, H - pad_b - bh, x(tt) + bw / 2, H - pad_b, fill=theme.HOVER,
                                outline="")
        line = [c for tt, r, _v in pts for c in (x(tt), y(r))]
        cv.create_polygon([x(t0), plot_b] + line + [x(t1), plot_b], fill="#1f3550", outline="")
        cv.create_line(*line, fill=theme.ACCENT, width=2)
        for tt, r, _v in pts:
            cv.create_oval(x(tt) - 2, y(r) - 2, x(tt) + 2, y(r) + 2, fill=theme.ACCENT, outline="")
        step = max(1, len(pts) // 6)
        for i, (tt, _r, _v) in enumerate(pts[::step]):
            cv.create_text(x(tt), H - 2, anchor="sw" if i == 0 else "s", text=time.strftime("%d.%m", time.localtime(tt)),
                           fill=theme.DIM, font=("Segoe UI", 8))
        cv.create_text(W - pad_r + 6, H - pad_b - vol_h / 2, text=t("объём"), anchor="w", fill=theme.DIM,
                       font=("Segoe UI", 8))
