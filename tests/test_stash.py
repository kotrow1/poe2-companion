"""Оценка стэша по Ctrl+C (без сети: цены из временного файла). python tests/test_stash.py"""
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import stash  # noqa: E402

EXALTED = """Item Class: Stackable Currency
Rarity: Currency
Exalted Orb
--------
Stack Size: 1,234/5000
--------
Augments a Rare item with a new random modifier
"""
ESSENCE = """Item Class: Stackable Currency
Rarity: Currency
Greater Essence of Ice
--------
Stack Size: 3/10
"""
RARE = """Item Class: Rings
Rarity: Rare
Doom Loop
Sapphire Ring
--------
Item Level: 80
"""


def catalog(d):
    items = [dict(name="Exalted Orb", category="Currency", divine=0.001, change=None),
             dict(name="Greater Essence of Ice", category="Essences", divine=0.05)]
    with open(os.path.join(d, "prices_Standard.json"), "w", encoding="utf-8") as f:
        json.dump({"league": "Standard", "ex_per_div": 1000, "time": time.time(), "items": items}, f)
    return stash.Catalog(d, "Standard").load()


def test_parse():
    assert stash.parse_clipboard(EXALTED) == ("Exalted Orb", 1234)
    assert stash.parse_clipboard(ESSENCE) == ("Greater Essence of Ice", 3)
    assert stash.parse_clipboard(RARE) == ("Doom Loop", 1)
    assert stash.parse_clipboard("просто текст") is None


def test_tally():
    with tempfile.TemporaryDirectory() as d:
        cat = catalog(d)
        t = stash.Tally()
        t.add(*stash.parse_clipboard(EXALTED), cat)
        t.add(*stash.parse_clipboard(ESSENCE), cat)
        t.add(*stash.parse_clipboard(ESSENCE), cat)          # вторая стопка — тоже считается
        t.add(*stash.parse_clipboard(RARE), cat)             # цены нет
        div, unknown = t.totals()
        assert abs(div - (1.234 + 0.3)) < 1e-9 and unknown == ["Doom Loop"]
        g = t.grouped()
        assert g[0][0] == "Exalted Orb" and dict((n, q) for n, q, _, _ in g)["Greater Essence of Ice"] == 6
        t.undo()
        assert t.totals()[1] == []


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
