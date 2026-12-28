"""Тёмная тема окон в духе Exiled Exchange 2 / Awakened PoE Trade: тёмно-синий фон, плоские кнопки, меню разделов
слева. Своя (на основе ttk «clam»), без внешних пакетов."""
from tkinter import ttk

BG = "#1d222c"          # фон окна / страницы
SIDE = "#161a22"        # меню разделов слева
PANEL = "#262c38"       # заголовки таблиц, наведение
FIELD = "#12161d"       # поля ввода, кнопки, таблицы
BORDER = "#363e4d"
HOVER = "#2d3544"
SEL = "#34405a"         # выбранное
TEXT = "#e3e6eb"
DIM = "#98a0ad"
ACCENT = "#5ea3e8"
RED = "#f07178"
GREEN = "#7bd88f"
GOLD = "#e8c170"        # ценности (как цвет валюты в игре)
ROW_ALT = "#171c25"     # чередование строк таблицы
FONT = ("Segoe UI", 10)


def set_icon(root):
    """Своя иконка у всех окон (заголовок, Alt+Tab): data/icon.png — из tools/make_icon.py; у exe ещё --icon."""
    import os
    import sys
    import tkinter as tk
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(base, "data", "icon.png")
    try:
        img = tk.PhotoImage(master=root, file=path)
        root.iconphoto(True, img)          # True — и для всех окон, созданных позже
        root._app_icon = img               # не дать сборщику мусора удалить картинку
    except Exception:
        pass


def apply(root):
    set_icon(root)
    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BG, foreground=TEXT, fieldbackground=FIELD, bordercolor=BORDER, lightcolor=BG,
                darkcolor=BG, troughcolor=FIELD, selectbackground=SEL, selectforeground=TEXT, insertcolor=TEXT,
                focuscolor=BG, arrowcolor=TEXT, font=FONT)
    s.map(".", foreground=[("disabled", DIM)])
    s.configure("TFrame", background=BG)
    s.configure("TLabel", background=BG, foreground=TEXT)
    s.configure("Head.TLabel", font=("Segoe UI", 12, "bold"))
    s.configure("Sub.TLabel", font=("Segoe UI", 10, "bold"))
    s.configure("Hint.TLabel", foreground=DIM)
    s.configure("TSeparator", background=BORDER)

    s.configure("TButton", background=FIELD, foreground=TEXT, bordercolor=BORDER, lightcolor=FIELD, darkcolor=FIELD,
                padding=(12, 5), relief="flat", width=-4, anchor="center")
    s.map("TButton", background=[("pressed", SEL), ("active", HOVER), ("disabled", BG)],
          lightcolor=[("active", HOVER)], darkcolor=[("active", HOVER)], bordercolor=[("active", ACCENT)])
    s.configure("Accent.TButton", background="#24507e", lightcolor="#24507e", darkcolor="#24507e", bordercolor=ACCENT)
    s.map("Accent.TButton", background=[("pressed", "#1d4168"), ("active", "#2d6299")])
    s.configure("Coffee.TButton", background="#3a2e16", lightcolor="#3a2e16", darkcolor="#3a2e16", bordercolor=GOLD,
                foreground=GOLD)
    s.map("Coffee.TButton", background=[("pressed", "#2c2311"), ("active", "#4a3b1c")])

    for w in ("TCheckbutton", "TRadiobutton"):
        s.configure(w, background=BG, foreground=TEXT, indicatorbackground=FIELD, indicatorforeground=TEXT,
                    indicatorcolor=FIELD, upperbordercolor=BORDER, lowerbordercolor=BORDER, focuscolor=BG,
                    indicatorsize=15, indicatormargin=(0, 2, 8, 2), padding=(0, 3))
        s.map(w, background=[("active", BG)], indicatorcolor=[("selected", ACCENT), ("pressed", HOVER)],
              indicatorbackground=[("selected", ACCENT)])

    for w in ("TEntry", "TCombobox", "TSpinbox"):
        s.configure(w, fieldbackground=FIELD, foreground=TEXT, bordercolor=BORDER, lightcolor=FIELD, darkcolor=FIELD,
                    arrowcolor=TEXT, background=FIELD, padding=4)
        s.map(w, fieldbackground=[("readonly", FIELD), ("disabled", BG)], bordercolor=[("focus", ACCENT)],
              background=[("active", HOVER)], foreground=[("readonly", TEXT)])
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", SEL)
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
    root.option_add("*TCombobox*Listbox.font", FONT)
    root.option_add("*Toplevel.background", BG)

    s.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=TEXT, bordercolor=BORDER,
                lightcolor=FIELD, darkcolor=FIELD, rowheight=22)
    s.map("Treeview", background=[("selected", SEL)], foreground=[("selected", TEXT)])
    s.configure("Treeview.Heading", background=PANEL, foreground=DIM, bordercolor=BORDER, lightcolor=PANEL,
                darkcolor=PANEL, relief="flat", padding=(6, 4))
    s.map("Treeview.Heading", background=[("active", HOVER)])
    for o in ("Vertical", "Horizontal"):
        s.configure(f"{o}.TScrollbar", background=PANEL, troughcolor=FIELD, bordercolor=FIELD, lightcolor=PANEL,
                    darkcolor=PANEL, arrowcolor=DIM, gripcount=0)
        s.map(f"{o}.TScrollbar", background=[("active", HOVER)])
    s.configure("Horizontal.TScale", background=PANEL, troughcolor=FIELD, bordercolor=BORDER, lightcolor=PANEL,
                darkcolor=PANEL, gripcount=0, sliderlength=16)
    s.map("Horizontal.TScale", background=[("active", ACCENT)])

    # меню разделов слева (как в Exiled Exchange 2): выбранный — светлее и с белым текстом
    s.configure("Side.TFrame", background=SIDE)
    s.layout("Nav.TRadiobutton", [("Radiobutton.padding", {"sticky": "nswe", "children": [
        ("Radiobutton.label", {"sticky": "w"})]})])
    s.configure("Nav.TRadiobutton", background=SIDE, foreground=DIM, padding=(14, 8), font=("Segoe UI", 10))
    s.map("Nav.TRadiobutton", background=[("selected", PANEL), ("active", HOVER)],
          foreground=[("selected", TEXT), ("active", TEXT)])
    # окно «Стэш» в духе WealthyExile: карточки итогов, боковая панель вкладок и категорий, крупные строки
    s.configure("Card.TFrame", background=PANEL)
    s.configure("Card.TLabel", background=PANEL, foreground=TEXT)
    s.configure("CardHint.TLabel", background=PANEL, foreground=DIM, font=("Segoe UI", 9))
    s.configure("CardBig.TLabel", background=PANEL, foreground=GOLD, font=("Segoe UI", 20, "bold"))
    s.configure("CardMid.TLabel", background=PANEL, foreground=TEXT, font=("Segoe UI", 15, "bold"))
    s.configure("Side.TLabel", background=SIDE, foreground=DIM, font=("Segoe UI", 9, "bold"))
    s.configure("SideText.TLabel", background=SIDE, foreground=TEXT)
    s.configure("Side.TCheckbutton", background=SIDE, foreground=TEXT, focuscolor=SIDE)
    s.map("Side.TCheckbutton", background=[("active", HOVER)])
    s.configure("Stash.Treeview", rowheight=30, font=("Segoe UI", 10))
    s.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=FIELD, bordercolor=BORDER,
                lightcolor=ACCENT, darkcolor=ACCENT)
    s.configure("TNotebook", background=BG, bordercolor=BORDER, tabmargins=(0, 0, 0, 0))
    s.configure("TNotebook.Tab", background=SIDE, foreground=DIM, bordercolor=BORDER, lightcolor=SIDE,
                padding=(16, 6), font=("Segoe UI", 10))
    s.map("TNotebook.Tab", background=[("selected", BG), ("active", HOVER)],
          foreground=[("selected", TEXT), ("active", TEXT)], lightcolor=[("selected", BG)])
    s.layout("Seg.TRadiobutton", [("Radiobutton.padding", {"sticky": "nswe", "children": [
        ("Radiobutton.label", {"sticky": "nswe"})]})])
    s.configure("Seg.TRadiobutton", background=FIELD, foreground=DIM, padding=(8, 3), font=("Segoe UI", 9))
    s.map("Seg.TRadiobutton", background=[("selected", SEL), ("active", HOVER)],
          foreground=[("selected", TEXT), ("active", TEXT)])
    root.configure(background=BG)
    return s
