"""Подсказка при наведении: разбор текста, память ячеек, обновление стопки (без Windows и сети)."""
import os
import sys
import tempfile
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import numpy as np  # noqa: E402

import hover  # noqa: E402
import stashwatch  # noqa: E402

NAMES = ["Essence of Sorcery", "Greater Essence of Sorcery", "Essence of Abrasion", "Divine Orb"]


def test_parse_tooltip():
    lines = ["Greater Essence of Sorcery", "Stackable Currency", "Stack Size: 7/10", "Upgrades a Normal item"]
    assert hover.parse_tooltip(lines, NAMES) == ("Greater Essence of Sorcery", 7)
    assert hover.parse_tooltip(["Divlne Orb", "Stack Size: 1,295 / 20"], NAMES) == ("Divine Orb", 1295)
    assert hover.parse_tooltip(["random text"], NAMES) == (None, None)


def test_learned_roundtrip():
    lay = np.random.RandomState(1).rand(64, 64).astype(np.float32)
    lay -= lay.mean(); lay /= np.linalg.norm(lay)
    other = np.random.RandomState(2).rand(64, 64).astype(np.float32)
    other -= other.mean(); other /= np.linalg.norm(other)
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "learned.json")
        ls = hover.LearnedSlots(p)
        ls.learn(lay, 78, 296, "Essence of Sorcery")
        ls2 = hover.LearnedSlots(p)                              # с диска
        assert ls2.lookup(lay, 80, 300) == "Essence of Sorcery"
        assert ls2.lookup(lay, 200, 300) is None                 # другая ячейка
        assert ls2.lookup(other, 80, 300) is None                # другая вкладка (раскладка)


def test_watcher_hover_updates_stack():
    price = lambda n: types.SimpleNamespace(name=n, category="Essences", divine={"Essence of Sorcery": 2.0}.get(n, 0.1))
    cat = types.SimpleNamespace(price=price, by_name={n: price(n) for n in NAMES}, ex_per_div=100)
    w = stashwatch.Watcher.__new__(stashwatch.Watcher)
    import threading
    w.lock, w.log, w.catalog, w.version = threading.Lock(), (lambda *a: None), cat, 0
    lay = np.random.RandomState(3).rand(64, 64).astype(np.float32)
    lay -= lay.mean(); lay /= np.linalg.norm(lay)
    with tempfile.TemporaryDirectory() as d:
        w.learned = hover.LearnedSlots(os.path.join(d, "l.json"))
        w.open, w.cur, w.hover_last, w.cursor_prev = True, ("k", lay), (None, 0.0), None
        w.tabs = {"k": dict(items=[dict(name="Essence of Abrasion", category="Essences", qty=1, x=78, y=296,
                                        divine=0.1, each=0.1, priced=True, doubt=True)], divine=0.1)}
        w.banner = None
        stashwatch.find_banner = lambda frame, banner: (230, 42)     # панель на месте, как в игре
        frame = np.zeros((1000, 1900, 3), np.uint8)
        cur = (230 - 215 + 78 + 20, 42 + 78 + 296 + 20)              # курсор над ячейкой
        ocr = lambda img: ["Essence of Sorcery", "Stack Size: 7/10"]
        w.hover(frame, cur, ocr)          # первый кадр — курсор ещё двигается
        w.hover(frame, cur, ocr)          # стоит — читаем
        it = w.tabs["k"]["items"][0]
        assert it["name"] == "Essence of Sorcery" and it["qty"] == 7 and not it["doubt"]
        assert abs(w.tabs["k"]["divine"] - 14.0) < 1e-9
        assert w.learned.lookup(lay, 78, 296) == "Essence of Sorcery"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
