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
    assert [r["name"] for r in rows] == ["Thaumaturgic Flux (Level 20)", "Divine Orb"]
    assert rows[0].get("best") and abs(rows[1]["y"] - 107) < 1
    assert rewards.read_panel(np.zeros((200, 400, 3), np.uint8), boxes, rewards.Pricer(catalog())) is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")
