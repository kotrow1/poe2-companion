"""Маршрут по актам, советы, уровень области и таймер — без Windows, тестируется где угодно."""
import json
import os
import time
from dataclasses import dataclass, field

from i18n import t


@dataclass
class ZoneInfo:
    act: int
    index: int              # порядок в акте
    name: str
    name_ru: str = ""
    town: bool = False
    boss: str = ""
    tips: dict = field(default_factory=dict)     # {"ru": [...], "en": [...]}
    draft: bool = True      # совет не сверен с игрой 1.0
    boss_ru: str = ""
    level: int = 0          # уровень области (у городов 0)

    def title(self, lang):
        return self.name_ru if lang == "ru" and self.name_ru else self.name

    def boss_name(self, lang):
        return self.boss_ru if lang == "ru" and self.boss_ru else self.boss


class Route:
    def __init__(self, data):
        self.acts = []          # [(номер, заголовок)]
        self.zones = []         # [ZoneInfo] по порядку прохождения
        self.general = data.get("general", {})
        for act in data.get("acts", []):
            self.acts.append((act["act"], act.get("title", f"Act {act['act']}")))
            for i, z in enumerate(act.get("zones", [])):
                self.zones.append(ZoneInfo(act["act"], i, z["name"], z.get("name_ru", ""), z.get("town", False),
                                           z.get("boss", ""), z.get("tips", {}), z.get("draft", True),
                                           z.get("boss_ru", ""), z.get("level", 0)))
        self.by_name = {}
        for z in self.zones:                       # английский и русский клиент пишут в лог разные имена
            for n in (z.name, z.name_ru):
                if n:
                    self.by_name.setdefault(self._key(n), z)

    @staticmethod
    def _key(name):
        name = (name or "").lower().replace("ё", "е")
        return " ".join((name[4:] if name.startswith("the ") else name).split())

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f))

    def find(self, name):
        return self.by_name.get(self._key(name))

    def next_zone(self, zone):
        """Следующая не-городская зона по маршруту."""
        if zone is None:
            return None
        i = self.zones.index(zone)
        return next((z for z in self.zones[i + 1:] if not z.town), None)

    def tips(self, zone, lang):
        if zone is None:
            return []
        out = list(zone.tips.get(lang) or zone.tips.get("en") or [])
        if zone.town:
            out += self.general.get("town", {}).get(lang, [])
        if zone.boss and not zone.town:
            out += self.general.get("boss", {}).get(lang, [])
        return out


def xp_safe_range(char_level):
    """Сколько уровней разницы с областью без штрафа к опыту (как в PoE: 3 + уровень/16)."""
    return 3 + char_level // 16


def level_advice(char_level, area_level):
    """Совет по уровню персонажа относительно области, или ('', '') если всё в порядке."""
    if not char_level or not area_level:
        return "", ""
    safe = xp_safe_range(char_level)
    diff = char_level - area_level
    if diff > safe:
        return "over", t("Перекач на {n} ур. — опыт режется, иди дальше по сюжету", n=diff - safe)
    if diff < -safe:
        return "under", t("Недокач на {n} ур. — монстры опаснее, опыт режется; подкачайся", n=-diff - safe)
    if diff < -2:
        return "low", t("Ты ниже области на {n} ур. — будь осторожнее", n=-diff)
    return "", ""


def fmt_time(sec):
    sec = int(max(0, sec))
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class Splits:
    """Таймер прохождения: старт при входе в первую зону акта 1, отсечки — при входе в новый акт.
    Лучшие отсечки хранятся в файле (splits.json)."""

    def __init__(self, path):
        self.path = path
        self.start = None
        self.marks = {}           # акт -> секунд от старта
        try:
            with open(path, encoding="utf-8") as f:
                self.best = {int(k): v for k, v in json.load(f).get("best", {}).items()}
        except (OSError, ValueError):
            self.best = {}

    def on_zone(self, zone, now=None):
        now = time.time() if now is None else now
        if zone is None:
            return
        if zone.act == 1 and zone.index == 0 and (self.start is None or self.marks):
            self.start, self.marks = now, {}            # новый забег: снова первая зона игры
            return
        if self.start is not None and zone.act not in self.marks and zone.act > 1:
            self.marks[zone.act] = now - self.start
            if zone.act not in self.best or self.marks[zone.act] < self.best[zone.act]:
                self.best[zone.act] = self.marks[zone.act]
                self.save()

    def elapsed(self, now=None):
        return 0 if self.start is None else (time.time() if now is None else now) - self.start

    def delta(self, act):
        """Отсечка акта против лучшей: отрицательная — быстрее."""
        if act in self.marks and act in self.best:
            return self.marks[act] - self.best[act]
        return None

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump({"best": self.best}, f)
        except OSError:
            pass


class Notes:
    """Свои заметки к зонам (notes.json): правишь прямо в оверлее, сохраняются между запусками."""

    def __init__(self, path):
        self.path = path
        try:
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    def get(self, zone_name):
        return self.data.get(zone_name, "")

    def set(self, zone_name, text):
        text = text.strip()
        if text:
            self.data[zone_name] = text
        else:
            self.data.pop(zone_name, None)
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
        except OSError:
            pass


ENDGAME_LEVEL = 65          # кампания 1.0 кончается ниже (акт 6 — 61–64); выше — карты


def stage(code, area_level, zone_in_route):
    """Кампания или эндгейм по новой области: "endgame" — карты (код Map…) или уровень области ≥ 65 вне маршрута;
    "campaign" — зона маршрута ниже 65 (новый персонаж, второй проход); None — непонятно (город, убежище)."""
    if code and code.startswith("Map"):
        return "endgame"
    if area_level >= ENDGAME_LEVEL and not zone_in_route:
        return "endgame"
    if zone_in_route and 0 < area_level < ENDGAME_LEVEL:
        return "campaign"
    return None
