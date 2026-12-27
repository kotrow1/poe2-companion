"""Разбор лога, маршрут, уровень области, таймер (без Windows). python tests/test_core.py"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import i18n  # noqa: E402
from logwatch import Area, LevelUp, LogTail, Zone, parse_line  # noqa: E402
from route import Notes, Route, Splits, level_advice, stage, xp_safe_range  # noqa: E402

# строки в формате Client.txt (синтетические: формат как у PoE, имена — пример)
LOG = """2026/12/11 19:00:01 1000 abc [INFO Client 4242] Generating level 1 area "G1_1" with seed 123
2026/12/11 19:00:02 1001 abc [DEBUG Client 4242] [SCENE] Set Source [The Riverbank]
2026/12/11 19:00:03 1002 abc [INFO Client 4242] : Tester (Mercenary) is now level 2
2026/12/11 19:05:00 1003 abc [DEBUG Client 4242] [SCENE] Set Source [(null)]
2026/12/11 19:05:01 1004 abc [INFO Client 4242] Generating level 2 area "G1_town" with seed 1
2026/12/11 19:05:02 1005 abc [INFO Client 4242] : You have entered Clearfell Encampment.
"""


def test_parse_lines():
    ev = [parse_line(l) for l in LOG.splitlines()]
    assert ev[0] == Area(1, "G1_1") and ev[1] == Zone("The Riverbank")
    assert ev[2] == LevelUp("Tester", "Mercenary", 2) and ev[3] is None
    assert ev[5] == Zone("Clearfell Encampment")


def test_tail_reads_incrementally():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "Client.txt")
        with open(p, "w") as f:
            f.write(LOG[:200])                     # обрыв посреди строки
        tail = LogTail(p)
        first = tail.read_events()
        with open(p, "a") as f:
            f.write(LOG[200:])
        rest = tail.read_events()
        assert [type(e).__name__ for e in first + rest] == ["Area", "Zone", "LevelUp", "Area", "Zone"]
        assert tail.read_events() == []


def test_tail_trace_marks_unparsed():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "Client.txt")
        with open(p, "w") as f:
            f.write(LOG + "2026/12/11 19:06:00 1 a [INFO Client 1] [SCENE] New Format {Clearfell}\n"
                    "2026/12/11 19:06:01 1 a [INFO Client 1] #Global: chat message\n")
        tail = LogTail(p)
        tail.read_events()
        kinds = [("ok" if ev else "unparsed") for _, ev in tail.trace]
        assert kinds.count("ok") == 5 and kinds.count("unparsed") == 1       # (null) и чат не пишем
        assert "New Format" in [line for line, ev in tail.trace if ev is None][0]


def test_route_and_tips():
    r = Route.load(os.path.join(ROOT, "data", "route.json"))
    z = r.find("Riverbank")                       # «The» в начале не обязателен
    assert z and z.act == 1 and z.index == 0
    town = r.find("Clearfell Encampment")
    assert town.town and r.next_zone(town).name == "Clearfell"
    assert any("сопротивлен" in x.lower() for x in r.tips(town, "ru"))
    assert r.find("Some Unknown Map") is None
    assert r.find("Фрейторн") is r.find("Freythorn")             # русский клиент
    assert any("+30" in x for x in r.tips(r.find("Freythorn"), "ru"))
    assert any("ПКМ" in x for x in r.tips(r.find("Freythorn"), "ru"))   # общий совет к боссам


def test_route_json_is_clean():
    data = json.load(open(os.path.join(ROOT, "data", "route.json"), encoding="utf-8"))
    names = [z["name"] for a in data["acts"] for z in a["zones"]]
    assert len(names) == len(set(names)), "повтор имени зоны"
    for a in data["acts"]:
        for z in a["zones"]:
            tips = z.get("tips", {})
            assert set(tips) <= {"ru", "en"} and len(tips.get("ru", [])) == len(tips.get("en", [])), z["name"]
    ru = [z["name_ru"] for a in data["acts"] for z in a["zones"] if z.get("name_ru")]
    assert len(ru) == len(set(ru)), "повтор русского имени"


def test_level_advice():
    i18n.set_lang("ru")
    assert xp_safe_range(1) == 3 and xp_safe_range(32) == 5
    assert level_advice(10, 10) == ("", "")
    assert level_advice(20, 10)[0] == "over"
    assert level_advice(5, 12)[0] == "under"
    assert level_advice(10, 13)[0] == "low"


def test_splits_and_notes():
    r = Route.load(os.path.join(ROOT, "data", "route.json"))
    with tempfile.TemporaryDirectory() as d:
        s = Splits(os.path.join(d, "splits.json"))
        s.on_zone(r.find("The Riverbank"), now=0)
        s.on_zone(r.find("Clearfell"), now=60)
        s.on_zone(r.find("Vastiri Outskirts"), now=1800)
        assert s.marks == {2: 1800} and s.best == {2: 1800}
        s2 = Splits(os.path.join(d, "splits.json"))           # лучшие сохранились
        s2.on_zone(r.find("The Riverbank"), now=0)
        s2.on_zone(r.find("Vastiri Outskirts"), now=1700)
        assert s2.delta(2) == 0 and s2.best[2] == 1700        # новый рекорд
        n = Notes(os.path.join(d, "notes.json"))
        n.set("Clearfell", "  сундук справа  ")
        assert Notes(os.path.join(d, "notes.json")).get("Clearfell") == "сундук справа"



def test_stage_campaign_and_endgame():
    """Кампания пройдена: первая карта или область 65+ вне маршрута; зона маршрута ниже 65 — снова кампания."""
    assert stage("MapCrypt", 65, False) == "endgame"
    assert stage("MapCrypt", 70, True) == "endgame"
    assert stage("Hideout_Ruins", 68, False) == "endgame"
    assert stage("G1_1", 1, True) == "campaign"
    assert stage("G1_town", 15, False) is None                   # город — не меняет
    assert stage("Hideout_Ruins", 30, False) is None


def test_route_has_all_acts_of_1_0():
    """Маршрут 1.0: 6 актов без интерлюдий, у каждой зоны (кроме городов) — уровень; русские имена ищутся."""
    r = Route.load(os.path.join(ROOT, "data", "route.json"))
    assert sorted({z.act for z in r.zones}) == [1, 2, 3, 4, 5, 6]
    assert all(z.level for z in r.zones if not z.town)
    assert max(z.level for z in r.zones) < 65                    # кампания ниже ENDGAME_LEVEL
    z = r.find("Nexus of Nightmare")
    assert z.act == 6 and z.boss == "The Beast" and r.find("Средоточие кошмара") is z
    assert z.boss_name("ru") == "Зверь" and r.find("Oriath Harbour").title("ru") == "Гавань Ориата"

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
