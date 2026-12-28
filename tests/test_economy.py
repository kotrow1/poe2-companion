"""Вкладка «Экономика»: дорожает/дешевеет, история цены позиции (без сети — ответы poe.ninja синтетические)."""
import json
import os
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import economy  # noqa: E402
import stash  # noqa: E402


def P(name, change, spark, volume=10.0, divine=1.0, category="Currency"):
    return stash.Price(name=name, category=category, divine=divine, id=name.lower().replace(" ", "-"),
                       change=change, spark=spark, volume=volume, details=name.lower().replace(" ", "-"))


def catalog(*prices):
    return types.SimpleNamespace(by_name={stash.norm(p.name): p for p in prices})


def test_change_periods():
    p = P("A", 120.3, [41.48, 92.38, 161.7, 173.0, 145.2, 145.2, 120.3])
    assert economy.change(p, "7d") == 120.3
    assert round(economy.change(p, "1d"), 1) == round((2.203 / 2.452 - 1) * 100, 1)     # −10.2%
    assert economy.change(P("B", None, None), "1d") is None


def test_movers_volume_category_and_mine():
    cat = catalog(P("Up big", 80, [0, 80]), P("Up small", 10, [0, 10]), P("Down", -40, [0, -40]),
                  P("Thin", 900, [0, 900], volume=0.1), P("Ess", 50, [0, 50], category="Essences"),
                  P("No price", 30, [0, 30], divine=0))
    up, down = economy.movers(cat, "7d")
    assert [p.name for p, _ in up] == ["Up big", "Ess", "Up small"]       # «Thin» — мало торгов, отсеян
    assert [p.name for p, _ in down] == ["Down"]
    up, _ = economy.movers(cat, "7d", category="Essences")
    assert [p.name for p, _ in up] == ["Ess"]
    up, down = economy.movers(cat, "7d", mine={"Thin": 3, "Down": 5})     # своё — без порога объёма
    assert [p.name for p, _ in up] == ["Thin"] and [p.name for p, _ in down] == ["Down"]


def test_sagas_are_expedition():
    cat = catalog(P("Medved's Saga", 50, [0, 50], category="Ritual"), P("Omen of Light", 30, [0, 30], category="Ritual"))
    assert [p.name for p, _ in economy.movers(cat, "7d", category="Ritual")[0]] == ["Omen of Light"]
    assert [p.name for p, _ in economy.movers(cat, "7d", category="Expedition")[0]] == ["Medved's Saga"]


def test_mine_from_tabs():
    tabs = {"a": dict(items=[dict(name="Divine Orb", qty=3), dict(name="Chaos Orb", qty=10)]),
            "b": dict(items=[dict(name="Divine Orb", qty=2)]), "w": dict(items=[], skip=True)}
    assert economy.mine_from_tabs(tabs) == {"Divine Orb": 5, "Chaos Orb": 10}


DETAILS = {"item": {"name": "Chaos Orb"}, "pairs": [
    {"id": "divine", "history": [{"timestamp": "2026-12-27T00:00:00Z", "rate": 0.043, "volumePrimaryValue": 374},
                                 {"timestamp": "2026-12-26T00:00:00Z", "rate": 0.040, "volumePrimaryValue": 329},
                                 {"timestamp": "2026-12-25T00:00:00Z", "rate": 0.040, "volumePrimaryValue": 277}]},
    {"id": "exalted", "history": [{"timestamp": "2026-12-27T00:00:00Z", "rate": 16.0, "volumePrimaryValue": 1}]}]}


def test_history_cache_and_series():
    calls = []

    def fake_get(url, timeout=20):
        calls.append(url)
        return json.dumps(DETAILS).encode()
    orig = stash._get
    stash._get = fake_get
    try:
        with tempfile.TemporaryDirectory() as d:
            p = P("Chaos Orb", 7, [0, 7])
            h = economy.history(d, "Conquerors of Wraeclast", p)
            assert "type=Currency" in calls[0] and "id=chaos-orb" in calls[0]
            economy.history(d, "Conquerors of Wraeclast", p)
            assert len(calls) == 1                                       # второй раз — из кэша
            pts = economy.series(h, "divine")
            assert [r for _, r, _ in pts] == [0.040, 0.040, 0.043]       # по возрастанию времени
            s = economy.summary(pts, qty=100)
            assert round(s["change"], 1) == 7.5 and round(s["was"], 1) == 4.0 and round(s["now"], 1) == 4.3
            assert economy.series(h, "chaos") == []
            div = economy.series({"exalted": [(1.0, 370.0, 5.0)]}, "divine", "Divine Orb")
            assert div == [(1.0, 1.0, 5.0)]                              # Divine в div — всегда 1
    finally:
        stash._get = orig


def test_old_price_cache_still_loads():
    """Кэш цен прежних версий (без change/spark/volume/details) читается."""
    with tempfile.TemporaryDirectory() as d:
        cat = stash.Catalog(d, "X")
        with open(cat._file(), "w", encoding="utf-8") as f:
            json.dump({"ex_per_div": 300, "time": 9e12, "items": [
                dict(name="Divine Orb", category="Currency", divine=1.0, id="divine", icon="")]}, f)
        os.utime(cat._file(), None)
        cat.log = lambda *a: None
        orig = stash._get
        stash._get = lambda *a, **k: (_ for _ in ()).throw(OSError("нет сети"))   # обновить не вышло — старый кэш
        try:
            cat.load()
        finally:
            stash._get = orig
        assert cat.price("Divine Orb").change is None and cat.price("Divine Orb").volume == 0.0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
