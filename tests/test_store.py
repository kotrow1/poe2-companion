import json
"""Снимки стэша на диске и история стоимости (stashstore) — без Windows и сети."""
import os
import sys
import tempfile
import threading
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import numpy as np  # noqa: E402

import stashstore  # noqa: E402


def _watcher():
    return types.SimpleNamespace(lock=threading.Lock(), tabs={}, tab_no={}, done_keys={}, key_slots={}, labels=[],
                                 version=0)


def test_state_roundtrip():
    """Сохранили вкладки — новый наблюдатель (после перезапуска) получает их же: стопки, номера, отпечаток снимка,
    карту ячеек и отпечаток закладки/раскладки (по нему вкладка узнаётся без нового разбора)."""
    w = _watcher()
    rs = np.random.RandomState(1)
    small, lay = rs.rand(12, 96).astype(np.float32), rs.rand(64, 64).astype(np.float32)
    w.tabs["k1"] = dict(items=[dict(name="Divine Orb", qty=3, divine=3.0, x=10, y=20)], divine=3.0, no=1,
                        name="Currency", content=[("Divine Orb", 3)], skip=False)
    w.tab_no["k1"], w.done_keys["k1"] = 1, "abc123"
    w.key_slots["k1"] = [(10, 20, "Divine Orb", 0.3)]
    w.labels.append(("k1", small, 120, lay))
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "state_x.json")
        stashstore.save_state(path, w)
        w2 = _watcher()
        assert stashstore.load_state(path, w2, log=lambda *a: None) == 1
        t = w2.tabs["k1"]
        assert t["items"][0]["name"] == "Divine Orb" and t["restored"] and t["content"] == [("Divine Orb", 3)]
        assert w2.tab_no == {"k1": 1} and w2.done_keys == {"k1": "abc123"}
        assert w2.key_slots["k1"] == [(10, 20, "Divine Orb", 0.3)]
        key, s2, width, l2 = w2.labels[0]
        assert key == "k1" and width == 120 and np.array_equal(s2, small) and np.array_equal(l2, lay)
        assert w2.version == 1
        stashstore.clear_state(path)
        assert stashstore.load_state(path, _watcher()) == 0                 # файла нет — ничего


def test_history_points_and_change():
    """Точка пишется только при заметном изменении и не чаще HISTORY_MIN_SEC; плюс/минус — по вкладкам между
    точками, новая вкладка (её только что сняли) прибылью не считается."""
    with tempfile.TemporaryDirectory() as d:
        h = stashstore.History(os.path.join(d, "history_x.json"))
        t0 = 1_000_000.0
        assert h.add({"a": 10.0}, t0)
        assert not h.add({"a": 10.02}, t0 + 600)                            # меньше 0.5% — не точка
        assert not h.add({"a": 12.0}, t0 + 30)                              # слишком скоро
        assert h.add({"a": 12.0}, t0 + 600)                                 # +2
        assert h.add({"a": 9.0, "b": 50.0}, t0 + 1200)                      # −3; «b» новая — не прибыль
        assert h.add({"a": 9.0, "b": 55.0}, t0 + 1800)                      # +5
        gain, loss, net = h.change(t0 - 1)
        assert (round(gain, 2), round(loss, 2), round(net, 2)) == (7.0, -3.0, 4.0)
        assert [round(v, 1) for _, v in h.series(t0 - 1)] == [10.0, 12.0, 59.0, 64.0]
        assert [round(v, 1) for _, v in h.series(t0 - 1, keys_off={"b"})] == [10.0, 12.0, 9.0, 9.0]
        s = h.series(t0 + 700)                                              # начало периода — значение до него
        assert s[0] == (t0 + 700, 12.0) and len(s) == 3
        assert stashstore.History(h.path).points == h.points                # сохранено на диск


def test_history_buckets_hourly():
    """Точки графика по часам: значение — последнее к концу часа; до первой точки — ничего; конец — «сейчас»."""
    with tempfile.TemporaryDirectory() as d:
        h = stashstore.History(os.path.join(d, "history_x.json"))
        t0 = 1_800_000_000.0 - 1_800_000_000.0 % 3600 + 600                 # 10 минут после начала часа
        h.add({"a": 10.0}, t0)
        h.add({"a": 20.0}, t0 + 1200)                                       # тот же час
        h.add({"a": 30.0}, t0 + 3 * 3600)                                   # через 3 часа
        b = h.buckets(t0 - 3600, t0 + 4 * 3600, 3600)
        assert b[0] == (t0, 10.0)                                           # начало — первая точка
        vals = [v for _, v in b[1:]]
        assert vals == [20.0, 20.0, 20.0, 30.0, 30.0]                       # конец часа ×4 + «сейчас»
        assert b[-1][0] == t0 + 4 * 3600
        assert all(b[i][0] < b[i + 1][0] for i in range(len(b) - 1))
        days = h.buckets(t0 - 3600, t0 + 3 * 86400, 86400)
        assert days[-1] == (t0 + 3 * 86400, 30.0) and len(days) <= 5


def test_tab_values_skip_and_doubt():
    tabs = {"a": dict(items=[dict(divine=2.0), dict(divine=5.0, doubt=True)]),
            "w": dict(items=[], skip=True)}
    assert stashstore.tab_values(tabs) == {"a": 2.0}



def test_restored_tab_is_not_rescanned():
    """После перезапуска: та же вкладка в том же состоянии узнаётся по сохранённым закладке/раскладке и отпечатку
    снимка — в очередь разбора не попадает (сразу в таблице и с подписями), а изменившаяся — попадает."""
    import queue
    import stashscan
    import stashwatch
    rs = np.random.RandomState(5)
    frame = rs.randint(40, 200, (1009, 1920, 3)).astype(np.uint8)
    loc = (230, 42)
    tab_img = rs.randint(0, 255, (26, 120, 3)).astype(np.uint8)
    panel = stashwatch.crop(frame, loc, stashwatch.PANEL_OFF)

    def fresh():
        w = stashwatch.Watcher.__new__(stashwatch.Watcher)
        w.lock, w.log, w.banner, w.q = threading.Lock(), (lambda *a: None), None, queue.Queue()
        w.open, w.prev_sig, w.stable, w.last_snap_sig, w.loc = False, None, 0, None, None
        w.tabs, w.tab_no, w.done_keys, w.key_slots, w.labels, w.pending = {}, {}, {}, {}, [], {}
        w.view_key, w.view_ok, w.view_tab, w.cur, w.cursor, w.version = None, False, None, None, None, 0
        return w
    orig = (stashwatch.find_banner, stashwatch.tab_key)
    stashwatch.find_banner = lambda f, b: loc
    stashwatch.tab_key = lambda bar: ("tabX", tab_img)
    try:
        w = fresh()
        for _ in range(3):
            w.feed(frame)
        key = w.view_key
        assert key and w.q.qsize() == 1                             # первый раз — разбор
        w.tabs[key] = dict(items=[dict(name="Divine Orb", qty=1, divine=1.0, x=0, y=0)], no=1, name="Currency",
                           content=[("Divine Orb", 1)])
        w.done_keys[key] = stashscan.snapshot_key(panel)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.json")
            stashstore.save_state(path, w)
            w2 = fresh()                                            # перезапуск программы
            stashstore.load_state(path, w2, log=lambda *a: None)
            for _ in range(3):
                w2.feed(frame)
            assert w2.view_key == key and w2.view_ok and w2.q.qsize() == 0   # узнана, не разбирается заново
            changed = frame.copy()
            changed[loc[1] + 200:loc[1] + 260, loc[0] - 100:loc[0] + 100] = 0
            w3 = fresh()
            stashstore.load_state(path, w3, log=lambda *a: None)
            for _ in range(3):
                w3.feed(changed)
            assert w3.view_key == key and w3.q.qsize() == 1          # та же вкладка, но изменилась — разбор
            # сохранено прошлой версией распознавания (0.10.1: Perfect Transmutation так и не находился — вкладка не
            # разбиралась, раз не менялась) — та же вкладка разбирается заново
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            data["scan_version"] = stashscan.SCAN_VERSION - 1
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f)
            w4 = fresh()
            stashstore.load_state(path, w4, log=lambda *a: None)
            for _ in range(3):
                w4.feed(frame)
            assert w4.view_key == key and w4.q.qsize() == 1 and key in w4.tabs
    finally:
        stashwatch.find_banner, stashwatch.tab_key = orig

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
