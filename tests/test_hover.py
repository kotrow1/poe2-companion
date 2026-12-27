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



def test_hover_reads_full_resolution():
    """Окно 2560×1440: кадр уменьшен до 1009 по высоте, а подсказку OCR читает с исходного (k раз крупнее) кадра."""
    import threading
    price = lambda n: types.SimpleNamespace(name=n, category="Essences", divine=1.0)
    cat = types.SimpleNamespace(price=price, by_name={n: price(n) for n in NAMES}, ex_per_div=100)
    w = stashwatch.Watcher.__new__(stashwatch.Watcher)
    w.lock, w.log, w.catalog, w.version = threading.Lock(), (lambda *a: None), cat, 0
    lay = np.random.RandomState(5).rand(64, 64).astype(np.float32)
    lay -= lay.mean(); lay /= np.linalg.norm(lay)
    with tempfile.TemporaryDirectory() as d:
        w.learned = hover.LearnedSlots(os.path.join(d, "l.json"))
        w.open, w.cur, w.hover_last, w.cursor_prev = True, ("k", lay), (None, 0.0), None
        w.tabs = {"k": dict(items=[dict(name="Essence of Abrasion", category="Essences", qty=1, x=78, y=296,
                                        divine=1.0, each=1.0, priced=True, doubt=True)], divine=1.0)}
        w.banner = None
        stashwatch.find_banner = lambda frame, banner: (230, 42)
        k = 1440 / 1009
        frame = np.zeros((1009, 1920, 3), np.uint8)
        full = np.zeros((1440, 2740, 3), np.uint8)
        cur = (230 - 215 + 78 + 20, 42 + 78 + 296 + 20)
        seen = []
        ocr = lambda img: seen.append(img.shape) or ["Essence of Sorcery", "Stack Size: 3/10"]
        w.hover(frame, cur, ocr, full, k)
        w.hover(frame, cur, ocr, full, k)
        assert seen and seen[0][0] > 800, seen          # область подсказки взята с крупного кадра
        assert w.tabs["k"]["items"][0]["qty"] == 3


def test_hover_ignores_empty_slot_and_stale_tooltip():
    """Подсказка без «Stack Size» (пустая ячейка валютной вкладки) и подсказка о другом предмете над уверенно
    узнанной стопкой (хвост прошлой подсказки) — ничего не меняют."""
    import threading
    price = lambda n: types.SimpleNamespace(name=n, category="Currency", divine=1.0)
    cat = types.SimpleNamespace(price=price, by_name={n: price(n) for n in ("Divine Orb", "Armourer's Scrap")},
                                ex_per_div=100)
    w = stashwatch.Watcher.__new__(stashwatch.Watcher)
    w.lock, w.log, w.catalog, w.version = threading.Lock(), (lambda *a: None), cat, 0
    import stashscan
    w.scanner, w.key_slots = stashscan.Scanner([]), {}
    lay = np.random.RandomState(6).rand(64, 64).astype(np.float32)
    lay -= lay.mean(); lay /= np.linalg.norm(lay)
    with tempfile.TemporaryDirectory() as d:
        w.learned = hover.LearnedSlots(os.path.join(d, "l.json"))
        w.open, w.cur, w.cursor_prev = True, ("k", lay), None
        w.tabs = {"k": dict(items=[dict(name="Armourer's Scrap", category="Currency", qty=10, x=463, y=167,
                                        divine=0.1, each=0.01, priced=True, doubt=False, margin=0.24)], divine=0.1)}
        w.banner = None
        stashwatch.find_banner = lambda frame, banner: (230, 42)
        frame = np.zeros((1009, 1920, 3), np.uint8)
        ox, oy = 230 - 215, 42 + 78
        for cur, lines in (((ox + 463 + 20, oy + 167 + 20), ["Divine Orb", "Stack Size: 23/40"]),   # чужая подсказка
                           ((ox + 412 + 20, oy + 394 + 20), ["Divine Orb"])):                       # пустая ячейка
            w.hover_last = (None, 0.0)
            w.hover(frame, cur, lambda img, l=lines: l)
            w.hover(frame, cur, lambda img, l=lines: l)
        items = w.tabs["k"]["items"]
        assert len(items) == 1 and items[0]["name"] == "Armourer's Scrap" and items[0]["qty"] == 10
        assert w.learned.lookup(lay, 463, 167) is None and w.learned.lookup(lay, 412, 394) is None


def test_hover_retries_when_tooltip_late():
    """Подсказка появляется не сразу: неудачное чтение повторяется через 0.6 с, а не через 8 с."""
    import threading
    price = lambda n: types.SimpleNamespace(name=n, category="Essences", divine=1.0)
    cat = types.SimpleNamespace(price=price, by_name={n: price(n) for n in NAMES}, ex_per_div=100)
    w = stashwatch.Watcher.__new__(stashwatch.Watcher)
    w.lock, w.log, w.catalog, w.version, w.debug_dir = threading.Lock(), (lambda *a: None), cat, 0, None
    lay = np.random.RandomState(7).rand(64, 64).astype(np.float32)
    lay -= lay.mean(); lay /= np.linalg.norm(lay)
    with tempfile.TemporaryDirectory() as d:
        w.learned = hover.LearnedSlots(os.path.join(d, "l.json"))
        w.open, w.cur, w.hover_last, w.cursor_prev = True, ("k", lay), (None, 0.0), None
        w.tabs = {"k": dict(items=[dict(name="Essence of Abrasion", category="Essences", qty=1, x=78, y=296,
                                        divine=1.0, each=1.0, priced=True, doubt=True)], divine=1.0)}
        w.banner = None
        stashwatch.find_banner = lambda frame, banner: (230, 42)
        frame = np.zeros((1009, 1920, 3), np.uint8)
        cur = (230 - 215 + 78 + 20, 42 + 78 + 296 + 20)
        reads = [["STASH"], ["Essence of Sorcery", "Stack Size: 4/10"]]
        ocr = lambda img: reads.pop(0)
        w.hover(frame, cur, ocr)
        w.hover(frame, cur, ocr)                  # подсказки ещё нет
        assert w.tabs["k"]["items"][0]["qty"] == 1 and len(reads) == 1
        w.hover(frame, cur, ocr)                  # сразу — не повторяем
        assert len(reads) == 1
        w.hover_last = (w.hover_last[0], w.hover_last[1] - 0.7, w.hover_last[2])
        w.hover(frame, cur, ocr)                  # через 0.6 с — повтор
        assert w.tabs["k"]["items"][0]["qty"] == 4 and not reads

def test_learned_essence_sets_row():
    import stashscan
    names = ["Lesser Essence of Haste", "Essence of Haste", "Greater Essence of Haste", "Essence of Sorcery",
             "Greater Essence of Sorcery", "Essence of Flames"]
    price = lambda n: types.SimpleNamespace(name=n, category="Essences", divine=1.0) if n in names else None
    cat = types.SimpleNamespace(price=price, ex_per_div=100)
    sc = stashscan.Scanner([])
    w = stashwatch.Watcher.__new__(stashwatch.Watcher)
    w.catalog, w.scanner, w.log = cat, sc, (lambda *a: None)
    lay = np.random.RandomState(4).rand(64, 64).astype(np.float32)
    lay -= lay.mean(); lay /= np.linalg.norm(lay)
    with tempfile.TemporaryDirectory() as d:
        w.learned = hover.LearnedSlots(os.path.join(d, "l.json"))
        w.learned.learn(lay, 414, 183, "Essence of Haste")             # правый блок, столбец 1 (обычная)
        H = stashscan.Hit
        hits = [H("Essence of Sorcery", "Essences", 414, 183, 46, 0.8, True),     # прочитанная
                H("Essence of Flames", "Essences", 465, 183, 46, 0.8, True),      # та же строка, Greater
                H("Essence of Flames", "Essences", 364, 183, 46, 0.8, True),      # та же строка, Lesser
                H("Essence of Flames", "Essences", 78, 183, 46, 0.8, True),       # левый блок — не трогаем
                H("Essence of Sorcery", "Essences", 414, 296, 46, 0.8, True)]     # другая строка
        w._apply_learned(lay, hits)
        assert [h.name for h in hits] == ["Essence of Haste", "Greater Essence of Haste", "Lesser Essence of Haste",
                                          "Essence of Flames", "Essence of Sorcery"]


def test_hover_unrecognized_stack():
    """Стопку не узнали по значку — подсказка всё равно читается, стопка добавляется, ячейка запоминается,
    и при следующем разборе стопка берётся из памяти."""
    import threading
    import stashscan
    price = lambda n: types.SimpleNamespace(name=n, category="Essences", divine=3.0) if n in NAMES else None
    cat = types.SimpleNamespace(price=price, by_name={n: price(n) for n in NAMES}, ex_per_div=100)
    w = stashwatch.Watcher.__new__(stashwatch.Watcher)
    w.lock, w.log, w.catalog, w.version = threading.Lock(), (lambda *a: None), cat, 0
    w.scanner = stashscan.Scanner([])
    lay = np.random.RandomState(5).rand(64, 64).astype(np.float32)
    lay -= lay.mean(); lay /= np.linalg.norm(lay)
    with tempfile.TemporaryDirectory() as d:
        w.learned = hover.LearnedSlots(os.path.join(d, "l.json"))
        w.open, w.cur, w.hover_last, w.cursor_prev = True, ("k", lay), (None, 0.0), None
        w.key_slots = {"k": [(27, 13, "Essence of Abrasion", 0.5), (78, 70, "Essence of Abrasion", 0.5)]}
        w.tabs = {"k": dict(items=[], divine=0.0)}
        w.banner = None
        stashwatch.find_banner = lambda frame, banner: (230, 42)
        frame = np.zeros((1000, 1900, 3), np.uint8)
        cur = (230 - 215 + 78 + 30, 42 + 78 + 13 + 15)               # над ячейкой (78, 13): столбец 78, строка 13
        ocr = lambda img: ["Greater Essence of Sorcery", "Stack Size: 4/10"]
        w.hover(frame, cur, ocr)
        w.hover(frame, cur, ocr)
        it = w.tabs["k"]["items"][0]
        assert (it["x"], it["y"], it["name"], it["qty"]) == (78, 13, "Greater Essence of Sorcery", 4)
        assert abs(w.tabs["k"]["divine"] - 12.0) < 1e-9
        assert w.learned.slots(lay) == [(78, 13, "Greater Essence of Sorcery")]
        panel = np.zeros((300, 300, 3), np.uint8)
        panel[13:59, 78:124] = (90, 30, 20)                            # стопка лежит: синий фон
        hits = [stashscan.Hit("Essence of Abrasion", "Essences", 27, 13, 46, 0.7, False)]
        w._apply_learned(lay, hits, panel)
        assert [(h.name, h.x, h.y, h.occupied) for h in hits][-1] == ("Greater Essence of Sorcery", 78, 13, True)
        panel[:] = 0                                                   # стопку потратили — не добавляем
        hits = []
        w._apply_learned(lay, hits, panel)
        assert hits == []



def test_labels_hidden_while_scrolling_and_when_banner_jumps():
    """0.9.1. Мышь над ячейками, закладку не видно (подсказка закрыла / смазана прокруткой). Подсказка игры над
    одной ячейкой — прячется только её подпись (раньше моргали все); картинка сменилась везде (быстрая прокрутка
    колесом — у друга ценники разлетались) — прячем все; надпись «STASH» не на месте снимка — прячем все."""
    import threading
    w = stashwatch.Watcher.__new__(stashwatch.Watcher)
    w.lock, w.log, w.open, w.stable, w.pending, w.q = threading.Lock(), (lambda *a: None), True, 0, {}, None
    w.banner, w.cursor, w.busy = None, None, ""
    rs = np.random.RandomState(3)
    base = rs.randint(40, 200, (1009, 1920, 3)).astype(np.uint8)
    loc0 = (230, 42)
    ox, oy = loc0[0] + stashwatch.PANEL_OFF[0], loc0[1] + stashwatch.PANEL_OFF[1]
    panel0 = stashwatch.crop(base, loc0, stashwatch.PANEL_OFF)
    w.loc, w.snap_loc, w.last_snap_sig = loc0, loc0, stashwatch.signature(panel0)
    w.prev_sig, w.view_tab, w.view_key, w.view_ok = w.last_snap_sig, None, "k", True
    cells = [(10, 10), (60, 10), (110, 10), (10, 60), (60, 60)]
    w.tabs = {"k": dict(items=[dict(name=f"I{i}", x=x, y=y, divine=1.0) for i, (x, y) in enumerate(cells)],
                        divine=5.0)}
    orig_fb, orig_tk = stashwatch.find_banner, stashwatch.tab_key
    try:
        stashwatch.tab_key = lambda bar: (None, None)               # закладку закрыла подсказка / смазана
        banner = [loc0]
        stashwatch.find_banner = lambda frame, b: banner[0]
        cur = (ox + 30, oy + 30)                                    # мышь над ячейками
        tip = base.copy()
        tip[oy + 55:oy + 120, ox + 55:ox + 400] = 15                # подсказка игры закрыла ячейку (60, 60)
        for _ in range(3):
            w.feed(tip, cur)
            st = w.overlay()
            assert st is not None
            hidden = {(i["x"], i["y"]) for i in st["items"] if i["covered"]}
            assert hidden == {(60, 60)}, hidden                     # остальные подписи не моргают
        scroll = rs.randint(40, 200, base.shape).astype(np.uint8)  # прокрутка: другая картинка везде
        w.feed(scroll, cur)
        assert not w.view_ok and w.overlay() is None
        w.feed(base, cur)
        assert w.view_ok and w.overlay() is not None
        banner[0] = (600, 30)                                       # ложная находка «STASH» на смазанном кадре
        w.feed(base, (600 - 215 + 30, 30 + 78 + 30))
        assert not w.view_ok and w.overlay() is None
    finally:
        stashwatch.find_banner, stashwatch.tab_key = orig_fb, orig_tk

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
