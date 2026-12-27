"""Панель наград экспедиции: разбор строк OCR и цены (без Windows). python tests/test_rewards.py"""
import os
import sys
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import rewards  # noqa: E402

PRICES = {"Thaumaturgic Flux (Level 19)": 0.5, "Thaumaturgic Flux (Level 20)": 2.0, "Verisium": 0.01,
          "Uncut Skill Gem (Level 20)": 3.0, "Perfect Flux": 0.2, "Divine Orb": 1.0, "Exceptional Verisium": 0.3}


def catalog():
    p = lambda n, v: types.SimpleNamespace(name=n, divine=v)
    return types.SimpleNamespace(by_name={n.lower(): p(n, v) for n, v in PRICES.items()})


def test_parse_row():
    assert rewards.parse_row("1x Thaumaturgic Flux (Level 19)") == (1, "Thaumaturgic Flux", 19)
    assert rewards.parse_row("l8 % 3xPerfect Flux") == (3, "Perfect Flux", None)
    assert rewards.parse_row("Perfect Flux (3)") == (3, "Perfect Flux", None)
    assert rewards.parse_row("Perfect Flux xl") == (1, "Perfect Flux", None)
    assert rewards.parse_row("12х Divine Orb") == (12, "Divine Orb", None)            # кириллическая х
    assert rewards.parse_row("Thaumaturgic Flux (Level l9)")[2] == 19                 # OCR: l вместо 1


def test_pricer():
    pr = rewards.Pricer(catalog())
    r = pr.price("1x Thaumaturgic Flux (Level 19)")
    assert r["divine"] == 0.5 and not r["unsure"]
    assert pr.price("Thaumaturgic Flux (Level 7)")["unsure"]                          # уровня нет — не гадаем
    assert pr.price("Thaumaturqic Flux")["unsure"]                                    # без уровня — «?»
    assert pr.price("2x Perfect Fiux")["divine"] == 0.4                               # ошибка OCR
    for no in ("Skill Level 20: Verisium Manifestations", "Support: Scouring Flame", "Skill: Grim Pillars",
               "Verisium Pile", "Runeshape Combinations"):
        assert pr.price(no) is None, no


def test_read_panel():
    paper = np.full((200, 400, 3), 200, np.uint8)
    boxes = lambda img: [("1x Thaumaturgic Flux", 200, 20, 150, 14), ("(Level 20)", 355, 21, 40, 13),
                         ("Verisium Pile", 250, 60, 100, 14), ("l8", 10, 101, 12, 12), ("Divine Orb", 260, 100, 80, 14)]
    rows = rewards.read_panel(paper, boxes, rewards.Pricer(catalog()))
    assert [r["name"] for r in rows if not r.get("noprice")] == ["Thaumaturgic Flux (Level 20)", "Divine Orb"]
    assert [r["text"] for r in rows if r.get("noprice")] == ["Verisium Pile"]     # прочитано, цены нет
    priced = [r for r in rows if not r.get("noprice")]
    assert priced[0].get("best") and abs(priced[1]["y"] - 107) < 1
    assert rewards.read_panel(np.zeros((200, 400, 3), np.uint8), boxes, rewards.Pricer(catalog())) is None



def test_panel_with_two_rewards_is_open():
    """Панель с 1–2 наградами: светлые только строки сверху, ниже — тёмная пустая «бумага» (скрин 28.12) — открыта.
    Тёмная игра без панели — закрыта."""
    import numpy as np
    region = np.full((600, 500, 3), (70, 95, 115), np.uint8)       # тёмная «бумага» (BGR)
    region[50:200] = (170, 200, 215)                                 # две светлые строки наград
    assert rewards.paper_share(region) >= rewards.PAPER_MIN
    dark = np.random.RandomState(0).randint(0, 90, (600, 500, 3)).astype(np.uint8)
    assert rewards.paper_share(dark) < rewards.PAPER_MIN


def test_unpriced_rows_shown_as_no_price():
    """«Unique Ring» — случайная уникальная, цены нет: строка в результате с noprice (видно, что панель читается);
    заголовок панели и мусор значков — нет."""
    import numpy as np
    paper = np.full((200, 400, 3), 200, np.uint8)
    boxes = lambda img: [("Runeshape Combinations", 100, 5, 200, 16), ("Unique Ring", 250, 40, 80, 16),
                         ("3x Greater Regal Orb", 200, 80, 150, 16), ("@", 10, 80, 10, 16)]
    rows = rewards.read_panel(paper, boxes, rewards.Pricer(catalog()))
    texts = {r["text"]: r for r in rows}
    assert "Runeshape Combinations" not in texts and "@" not in texts
    assert texts["Unique Ring"].get("noprice")

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")
