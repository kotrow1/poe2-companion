"""Чтение лога игры (Client.txt) — без Windows, тестируется где угодно.

Игра сама пишет в лог, куда вошёл персонаж и какой у области уровень; так делают и другие
разрешённые программы (Awakened PoE Trade и т. п.). Мы только читаем файл — ничего в игру не шлём.
"""
import os
import re
from dataclasses import dataclass

# Где лежит лог PoE 2 (Steam и отдельный клиент); путь можно задать в настройках
DEFAULT_LOGS = [
    r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
    r"C:\Program Files\Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
    r"D:\SteamLibrary\steamapps\common\Path of Exile 2\logs\Client.txt",
    r"E:\SteamLibrary\steamapps\common\Path of Exile 2\logs\Client.txt",
    r"C:\Program Files (x86)\Grinding Gear Games\Path of Exile 2\logs\Client.txt",
    r"C:\Program Files\Grinding Gear Games\Path of Exile 2\logs\Client.txt",
]

AREA_RE = re.compile(r'Generating level (\d+) area "([^"]+)"')
SCENE_RE = re.compile(r"\[SCENE\] Set Source \[(.+?)\]")
ENTERED_RE = re.compile(r": You have entered (.+?)\.?\s*$")
LEVEL_RE = re.compile(r": (\S+) \(([^)]+)\) is now level (\d+)")
SKIP_SCENES = {"(null)", "(unknown)", ""}
# строки, похожие на нужные: если такая не разобралась — формат лога поменялся (пишем в журнал программы)
HINTS = ("[SCENE]", "Generating level", "is now level", "You have entered")


@dataclass
class Area:                 # новая область сгенерирована: уровень и внутренний код (G1_2 …)
    level: int
    code: str


@dataclass
class Zone:                 # персонаж вошёл в зону (имя на языке клиента)
    name: str


@dataclass
class LevelUp:
    character: str
    char_class: str
    level: int


def parse_line(line):
    """Строка лога -> событие или None."""
    m = AREA_RE.search(line)
    if m:
        return Area(int(m.group(1)), m.group(2))
    m = SCENE_RE.search(line)
    if m:
        name = m.group(1).strip()
        return None if name in SKIP_SCENES else Zone(name)
    m = ENTERED_RE.search(line)
    if m:
        return Zone(m.group(1).strip())
    m = LEVEL_RE.search(line)
    if m:
        return LevelUp(m.group(1), m.group(2), int(m.group(3)))
    return None


def find_log(extra=()):
    for p in list(extra) + DEFAULT_LOGS:
        if p and os.path.isfile(p):
            return p
    return ""


class LogTail:
    """Читает новые строки лога с места прошлого чтения. При старте — последние ~200 КБ,
    чтобы сразу знать текущую зону и уровень. Лог перезаписали (стал короче) — с начала."""

    def __init__(self, path, backlog=200_000):
        self.path = path
        self.pos = None
        self.backlog = backlog
        self.buf = b""
        self.trace = []           # [(строка, событие или None)] — для журнала программы; забирает app

    def read_events(self):
        try:
            size = os.path.getsize(self.path)
        except OSError:
            return []
        if self.pos is None:
            self.pos = max(0, size - self.backlog)
        if size < self.pos:
            self.pos, self.buf = 0, b""
        if size == self.pos:
            return []
        with open(self.path, "rb") as f:
            f.seek(self.pos)
            data = f.read(size - self.pos)
        self.pos = size
        data = self.buf + data
        lines = data.split(b"\n")
        self.buf = lines.pop()                       # недописанная строка — дочитаем в следующий раз
        out = []
        for raw in lines:
            line = raw.decode("utf-8", "replace").rstrip("\r")
            ev = parse_line(line)
            if ev:
                out.append(ev)
                self.trace.append((line, ev))
            elif any(h in line for h in HINTS) and not any(f"[{s}]" in line for s in SKIP_SCENES if s):
                self.trace.append((line, None))       # похоже на нужное, но не разобрали
        del self.trace[:-500]
        return out
