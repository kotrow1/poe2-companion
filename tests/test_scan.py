"""Быстрый разбор по карте вкладки, карта на диске, подписи (без Windows и сети, на синтетических значках)."""
import os
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

import hover  # noqa: E402
import overlay  # noqa: E402
import stashscan  # noqa: E402
import stashwatch  # noqa: E402

SLOTS = [(30, 30), (110, 30), (190, 30), (30, 120), (110, 120), (190, 120)]


def make_icons(d, n=4):
    rs = np.random.RandomState(7)
    prices = []
    for i in range(n):
        im = np.zeros((108, 108, 4), np.uint8)
        im[..., :3] = cv2.resize(rs.randint(40, 255, (6, 6, 3)).astype(np.uint8), (108, 108),
                                 interpolation=cv2.INTER_NEAREST)
        a = np.zeros((108, 108), np.uint8)
        cv2.circle(a, (54, 54), 50, 255, -1)
        im[..., 3] = a
        path = os.path.join(d, f"i{i}.png")
        cv2.imwrite(path, im)
        prices.append(types.SimpleNamespace(name=f"Item {i}", category="Currency", divine=1.0, id=f"item-{i}",
                                            icon=path))
    return prices


def panel_with(scanner, placed):
    """placed — {(x, y): индекс значка}; занятая ячейка — тёмно-синий фон."""
    img = np.full((300, 300, 3), (30, 40, 50), np.uint8)
    for (x, y), i in placed.items():
        img[y - 4:y + 50, x - 4:x + 50] = (90, 30, 20)
        _p, full, fm, *_ = scanner.t[i]
        alpha = cv2.resize(cv2.imread(_p.icon, cv2.IMREAD_UNCHANGED)[..., 3], (46, 46)) > 128
        roi = img[y:y + 46, x:x + 46]
        roi[alpha] = full[alpha]
    return img


def test_verify_by_map():
    with tempfile.TemporaryDirectory() as d:
        sc = stashscan.Scanner(make_icons(d))
        placed = {SLOTS[0]: 0, SLOTS[1]: 1, SLOTS[2]: 2, SLOTS[3]: 3}
        img = panel_with(sc, placed)
        hits = sc.scan(img)
        got = {(h.x, h.y): h.name for h in hits if h.occupied}
        assert len(got) == 4 and sorted(got.values()) == ["Item 0", "Item 1", "Item 2", "Item 3"], got
        slots = [(h.x, h.y, h.name, h.margin) for h in hits]
        fast = sc.verify(img, slots)
        assert fast is not None and {(h.x, h.y): h.name for h in fast if h.occupied} == got
        # в ячейке оказался другой предмет — карта не подходит, нужен полный разбор
        swapped = panel_with(sc, {SLOTS[0]: 1, SLOTS[1]: 1, SLOTS[2]: 2, SLOTS[3]: 3})
        assert sc.verify(swapped, slots) is None


def test_slot_maps_roundtrip():
    lay = np.random.RandomState(1).rand(64, 64).astype(np.float32)
    lay -= lay.mean(); lay /= np.linalg.norm(lay)
    other = np.random.RandomState(2).rand(64, 64).astype(np.float32)
    other -= other.mean(); other /= np.linalg.norm(other)
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "maps.json")
        hover.SlotMaps(p).put(lay, [(10, 20, "Divine Orb", 0.21), (60, 20, "Chaos Orb", 0.3)])
        m = hover.SlotMaps(p)
        assert m.get(lay) == [(10, 20, "Divine Orb", 0.21), (60, 20, "Chaos Orb", 0.3)]
        assert m.get(other) is None
        m.put(lay, [(10, 20, "Exalted Orb", 0.5)])                 # та же вкладка — карта заменяется
        assert hover.SlotMaps(p).get(lay) == [(10, 20, "Exalted Orb", 0.5)]


def test_changed_outside_slots():
    w = stashwatch.Watcher.__new__(stashwatch.Watcher)
    w.log, w.scanner = (lambda *a: None), types.SimpleNamespace(size=46)
    a = np.zeros((300, 300, 3), np.uint8)
    w.panels = {"k": stashwatch.signature(a)}
    slots = [(30, 30, "Item 0")]
    b = a.copy()
    b[25:40, 30:60] = 255                                          # цифры над ячейкой поменялись — это ячейка карты
    assert not w._changed_outside("k", b, slots)
    b[200:240, 200:240] = 255                                      # новая стопка там, где карты нет
    assert w._changed_outside("k", b, slots)


def test_overlay_texts():
    assert overlay.short(0.0, 974) == ""
    assert overlay.short(0.0179, 974) == "17 ex"
    assert overlay.short(0.0007, 974) == "0.7 ex"
    assert overlay.short(1.0, 974) == "1 div"
    assert overlay.short(2.69, 974) == "2.69 div"
    assert overlay.short(16.7, 974) == "16.7 div"
    assert overlay.short(295, 974) == "295 div"
    st = dict(divine=405.5, doubt=0.0, busy=False)
    assert overlay.bar_text(st, 974).endswith("394 957 ex")


def test_watcher_overlay_state():
    import threading
    w = stashwatch.Watcher.__new__(stashwatch.Watcher)
    w.lock, w.pending, w.busy = threading.Lock(), {}, ""
    w.open, w.loc, w.view_key, w.view_ok, w.cursor = True, (230, 42), "k", True, None
    w.snap_loc, w.covered = w.loc, set()
    w.tabs = {"k": dict(items=[dict(name="Divine Orb", x=336, y=86, divine=295.0, doubt=False),
                               dict(name="Rune", x=30, y=30, divine=5.0, doubt=True),
                               dict(name="Old", x=90, y=30, divine=1.0, carried=True)])}
    st = w.overlay()
    assert st["divine"] == 295.0 and st["doubt"] == 5.0 and len(st["items"]) == 2 and not st["hover"]
    ox, oy = 230 + stashwatch.PANEL_OFF[0], 42 + stashwatch.PANEL_OFF[1]
    w.covered = {(336, 86)}                                        # ячейку закрыла подсказка игры
    items = {i["name"]: i for i in w.overlay()["items"]}
    assert items["Divine Orb"]["covered"] and not items["Rune"]["covered"]
    assert w.overlay()["divine"] == 295.0                          # итог считает и закрытые
    w.view_ok = False                                              # вкладку переключают — подписи прячем
    assert w.overlay() is None


def test_tab_switch_under_mouse_hides_labels():
    """Мышь над ячейками, вкладку переключили (стрелками / колесом): раньше подписи прошлой вкладки оставались
    на чужих ячейках. Та же закладка (картинка сменилась из-за подсказки) — подписи остаются."""
    import threading
    w = stashwatch.Watcher.__new__(stashwatch.Watcher)
    w.lock, w.log, w.banner = threading.Lock(), (lambda *a: None), None
    w.open, w.prev_sig, w.stable, w.loc = True, None, 0, None
    rs = np.random.RandomState(1)
    tab_a = rs.randint(0, 255, (26, 120, 3)).astype(np.uint8)
    tab_b = rs.randint(0, 255, (26, 120, 3)).astype(np.uint8)
    panel_a = np.full((580, 590, 3), 60, np.uint8)
    w.last_snap_sig, w.view_key, w.view_tab, w.view_ok = stashwatch.signature(panel_a), "k", tab_a, True
    w.snap_loc, w.tabs = (230, 42), {}
    shown = {"tab": tab_a}
    orig = (stashwatch.find_banner, stashwatch.tab_key)
    stashwatch.find_banner = lambda frame, banner: (230, 42)
    stashwatch.tab_key = lambda tabbar: ("x", shown["tab"])
    try:
        frame = np.full((1009, 1920, 3), 60, np.uint8)
        ox, oy = 230 + stashwatch.PANEL_OFF[0], 42 + stashwatch.PANEL_OFF[1]
        frame[oy + 100:oy + 300, ox + 100:ox + 400] = 200           # подсказка игры поверх ячеек
        cur = (ox + 150, oy + 150)
        w.feed(frame, cur)
        assert w.view_ok                                            # та же закладка — подписи на месте
        shown["tab"] = tab_b
        w.feed(frame, cur)
        assert not w.view_ok                                        # другая закладка — прячем
    finally:
        stashwatch.find_banner, stashwatch.tab_key = orig


def test_reprice_updates_tabs():
    """Цены обновились (раз в час) — разобранные вкладки пересчитываются без нового разбора."""
    import threading
    prices = {"Divine Orb": 1.0, "Chaos Orb": 0.01}
    price = lambda n: types.SimpleNamespace(name=n, divine=prices[n]) if n in prices else None
    w = stashwatch.Watcher.__new__(stashwatch.Watcher)
    w.lock, w.version = threading.Lock(), 0
    w.catalog = types.SimpleNamespace(price=price)
    w.tabs = {"k": dict(items=[dict(name="Divine Orb", category="Currency", qty=10, each=1.0, divine=10.0, margin=0.3,
                                    score=0.8, doubt=False),
                               dict(name="Chaos Orb", category="Currency", qty=100, each=0.01, divine=1.0, margin=0.3,
                                    score=0.8, doubt=False)], divine=11.0)}
    prices["Divine Orb"], prices["Chaos Orb"] = 1.0, 0.02
    w.reprice()
    assert abs(w.tabs["k"]["divine"] - 12.0) < 1e-9 and w.version == 1

def test_tab_without_stacks_is_not_counted():
    """Вкладка без стопок (вейстоуны, таблички): разбираем один раз, дальше не считаем и не разбираем заново."""
    import time
    with tempfile.TemporaryDirectory() as d:
        icons = make_icons(d)
        sc = stashscan.Scanner(icons)
        calls = []
        real = sc.scan
        sc.scan = lambda img: calls.append(1) or real(img)
        price = lambda n: next((p for p in icons if p.name == n), None)
        cat = types.SimpleNamespace(price=price, ex_per_div=100)
        maps = hover.SlotMaps(os.path.join(d, "maps.json"))
        logs = []
        w = stashwatch.Watcher(None, sc, lambda *a: None, cat, log=logs.append, maps=maps)
        img = np.full((300, 300, 3), (60, 60, 60), np.uint8)
        cv2.rectangle(img, (20, 20), (280, 280), (200, 200, 200), 3)     # что-то, но не стопки
        lay = stashwatch.layout_sig(img)

        def run(key):
            with w.lock:
                w.pending[key] = (img, "snap", 0.0, lay, None, 1.0)
            w.q.put(key)
            for _ in range(200):
                time.sleep(0.02)
                if w.q.empty() and not w.busy and key in w.tabs:
                    return
        run("k1")
        assert len(calls) == 1 and w.tabs["k1"]["skip"] and not w.tabs["k1"]["items"]
        run("k1")                                    # повторный заход — без разбора
        run("k2")                                    # тот же вид под другим ключом (новый сеанс) — по карте
        assert len(calls) == 1, calls
        w.view_key, w.view_ok, w.open, w.loc = "k1", True, True, (0, 0)
        assert w.overlay() is None
        assert any("not counted" in m for m in logs)


def test_tier_numeral_corner_ignored():
    """Тиры одной сферы (одинаковый значок): игра рисует римскую III в правом нижнем углу — этот угол шаблона не
    сравнивается; у одиночного предмета угол остаётся."""
    with tempfile.TemporaryDirectory() as d:
        prices = make_icons(d, 3)
        tier = types.SimpleNamespace(name="Perfect Item 0", category="Currency", divine=1.0, id="perfect-item-0",
                                     icon=prices[0].icon)
        sc = stashscan.Scanner(prices + [tier])
        s = sc.size
        y, x = int(s * stashscan.TIER_Y) + 2, int(s * stashscan.TIER_X) + 2
        by = {p.name: fm for p, _f, fm, *_ in sc.t}
        assert by["Item 0"][y:, x:].sum() == 0 and by["Perfect Item 0"][y:, x:].sum() == 0
        assert by["Item 1"][y:, x:].sum() > 0
        img = panel_with(sc, {(30, 30): sc.index["Item 0"]})
        cv2.putText(img, "III", (30 + x - 2, 30 + s - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (235, 235, 235), 2)
        hit = [h for h in sc.scan(img) if h.occupied]
        assert hit and hit[0].name in ("Item 0", "Perfect Item 0") and hit[0].score > 0.9


def test_imread_imwrite_non_ascii_path():
    """Папка пользователя с кириллицей: cv2.imread/imwrite на Windows её не открывают — свои imread/imwrite."""
    import tempfile
    d = os.path.join(tempfile.mkdtemp(), "Максим")
    os.makedirs(d)
    p = os.path.join(d, "значок.png")
    im = np.zeros((8, 8, 4), np.uint8); im[..., 3] = 255; im[2:5, 2:5, 2] = 200
    assert stashscan.imwrite(p, im)
    back = stashscan.imread(p, cv2.IMREAD_UNCHANGED)
    assert back is not None and back.shape == (8, 8, 4) and (back == im).all()
    assert stashscan.imread(os.path.join(d, "нет.png")) is None

def _watcher_for_result(prices):
    import threading
    price = lambda n: types.SimpleNamespace(name=n, category="Currency", divine=prices[n]) if n in prices else None
    w = stashwatch.Watcher.__new__(stashwatch.Watcher)
    w.lock, w.catalog, w.version, w.debug_dir = threading.Lock(), types.SimpleNamespace(price=price, ex_per_div=370), 0, None
    w.tabs, w.tab_no, w.done_keys, w.key_slots, w.alias = {}, {}, {}, {}, {}
    w.logs = []
    w.log = w.logs.append
    return w


def H(name, x, y, qty=None, occupied=True):
    return stashscan.Hit(name=name, category="Currency", x=x, y=y, size=46, score=0.8, occupied=occupied,
                         qty=qty or 1, qty_read=qty is not None, margin=0.2)


def test_frame_without_numbers_keeps_quantities():
    """Журнал 28.12: на снимке валюты ни одно число не прочиталось («1?» у всех 29) — Divine 87 стал 1, график упал
    на 130 div. Такой кадр — испорчен: количества берём прежние. Одиночная «1?» (стопка из 1) — как есть."""
    w = _watcher_for_result({"Divine Orb": 1.0, "Chaos Orb": 0.04, "Vaal Orb": 0.01, "Regal Orb": 0.002, "Exalted Orb": 0.003})
    names = ["Divine Orb", "Chaos Orb", "Vaal Orb", "Regal Orb", "Exalted Orb"]
    w.result("k", "s1", None, [H(n, 20 + 60 * i, 20, q) for i, (n, q) in enumerate(zip(names, (87, 400, 140, 88, None)))], 0)
    assert abs(w.tabs["k"]["divine"] - (87 + 16 + 1.4 + 0.176 + 0.003)) < 1e-6
    w.result("k", "s2", None, [H(n, 20 + 60 * i, 20) for i, n in enumerate(names)], 0)
    qty = {i["name"]: i["qty"] for i in w.tabs["k"]["items"]}
    assert qty == {"Divine Orb": 87, "Chaos Orb": 400, "Vaal Orb": 140, "Regal Orb": 88, "Exalted Orb": 1}, qty
    assert abs(w.tabs["k"]["divine"] - (87 + 16 + 1.4 + 0.176 + 0.003)) < 1e-6
    # обычный снимок: одна стопка без числа — не трогаем (могли потратить до 1 шт)
    w.result("k", "s3", None, [H(n, 20 + 60 * i, 20, q) for i, (n, q) in enumerate(zip(names, (None, 400, 140, 88, None)))], 0)
    assert {i["name"]: i["qty"] for i in w.tabs["k"]["items"]}["Divine Orb"] == 1


def test_expensive_stack_spent_only_after_second_snapshot():
    """Журнал 28.12: «74 x Exalted Orb gone (slot empty) — spent», через 3 с снова на месте. Дорогая стопка, чья ячейка
    видна пустой, держится до второго такого снимка; дешёвая — сразу."""
    w = _watcher_for_result({"Divine Orb": 1.0, "Chaos Orb": 0.04, "Scroll of Wisdom": 0.0001})
    full = [H("Divine Orb", 20, 20, 87), H("Chaos Orb", 80, 20, 400), H("Scroll of Wisdom", 140, 20, 5)]
    w.result("k", "s1", None, full, 0)
    gone = [H("Chaos Orb", 80, 20, 400), H("x", 20, 20, occupied=False), H("y", 140, 20, occupied=False)]
    w.result("k", "s2", None, gone, 0)
    names = {i["name"] for i in w.tabs["k"]["items"]}
    assert "Divine Orb" in names and "Scroll of Wisdom" not in names
    assert abs(w.tabs["k"]["divine"] - (87 + 16)) < 1e-6
    w.result("k", "s3", None, gone, 0)                     # и на следующем снимке пусто — потрачена
    assert {i["name"] for i in w.tabs["k"]["items"]} == {"Chaos Orb"}
    w.result("k", "s4", None, full, 0)
    assert abs(w.tabs["k"]["divine"] - (87 + 16 + 0.0005)) < 1e-6


def test_same_tab_under_new_key_is_merged():
    """Скрин 28.12: «2. Ritual», «12. Ritual», «20. Ritual» — одна вкладка под разными ключами (числа разные, поэтому
    прежняя склейка «то же содержимое» не срабатывала). Те же предметы в тех же ячейках — склеиваем, номер прежний."""
    w = _watcher_for_result({"Omen of Light": 18.0, "Omen of Abyssal Echoes": 2.1, "Preserved Rib": 0.02,
                             "Omen of the Sovereign": 0.001})
    def tab(q):
        return [H("Omen of Light", 366, 484, 2), H("Omen of Abyssal Echoes", 58, 484, q),
                H("Preserved Rib", 273, 331, 21), H("Omen of the Sovereign", 119, 484, 86)]
    w.result("a", "s1", None, tab(3), 0)
    w.result("other", "s2", None, [H("Omen of Light", 20, 20, 1), H("Preserved Rib", 80, 20, 5),
                                   H("Omen of the Sovereign", 140, 20, 3)], 0)
    w.result("b", "s3", None, tab(5), 0)
    assert set(w.tabs) == {"b", "other"} and w.tab_no["b"] == 1 and w.alias == {"a": "b"}
    assert any("same stacks" in m for m in w.logs)
    # накопленные раньше дубли (сохранённое состояние) — склеиваются при загрузке, остаётся свежая
    tabs = {"x": dict(w.tabs["b"], time=1), "y": dict(w.tabs["b"], time=2), "z": w.tabs["other"]}
    no = {"x": 2, "y": 12, "z": 5}
    assert stashwatch.dedupe(tabs, no) == {"x": "y"} and set(tabs) == {"y", "z"} and no["y"] == 2


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
