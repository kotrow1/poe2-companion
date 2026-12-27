"""Чтение подсказки при наведении мыши (без Windows — разбор и память ячеек; само распознавание текста
передаётся снаружи). Игрок просто наводит мышь на стопку — игра показывает подсказку с названием и
«Stack Size: N/M». Мы читаем её с экрана и запоминаем: в этой раскладке вкладки в этой ячейке — этот предмет.
Ничего не нажимаем."""
import difflib
import json
import os
import re

import cv2
import numpy as np

STACK_RE = re.compile(r"stack\s*size\s*[:;]?\s*([\d][\d\s,.]*)\s*/", re.I)


def norm(s):
    return " ".join(re.sub(r"[^a-z' ]", " ", s.lower().replace("’", "'")).split())


def parse_tooltip(lines, names):
    """Строки распознанной подсказки -> (название из каталога или None, количество или None)."""
    by_norm = {norm(n): n for n in names}
    keys = list(by_norm)
    qty, qty_line = None, None
    for i, l in enumerate(lines):
        m = STACK_RE.search(l)
        if m:
            digits = re.sub(r"\D", "", m.group(1))
            if digits:
                qty, qty_line = int(digits), i
            break
    best, best_score = None, 0.0
    for i, l in enumerate(lines):
        n = norm(l)
        if len(n) < 4:
            continue
        hit = difflib.get_close_matches(n, keys, n=1, cutoff=0.82)
        if not hit:
            continue
        score = difflib.SequenceMatcher(None, n, hit[0]).ratio()
        if qty_line is not None and i < qty_line:
            score += 0.05 * (1 - (qty_line - i) / max(1, len(lines)))   # название — выше строки количества
        if score > best_score:
            best, best_score = by_norm[hit[0]], score
    return best, qty


def small_sig(lay):
    """Раскладка 64×64 -> 16×16 для хранения на диске (нормированная)."""
    s = cv2.resize(lay.astype(np.float32), (16, 16), interpolation=cv2.INTER_AREA)
    s = s - s.mean()
    n = float(np.linalg.norm(s))
    return s / n if n else s


class LearnedSlots:
    """Запомненные ячейки: раскладка вкладки -> {(x, y): название}. Файл learned_slots.json рядом с программой."""

    SAME = 0.85          # сходство раскладок 16×16 — та же вкладка
    NEAR = 14            # пикселей: та же ячейка

    def __init__(self, path):
        self.path = path
        self.layouts = []                       # [{"sig": np 16×16, "slots": {"x,y": name}}]
        try:
            with open(path, encoding="utf-8") as f:
                for e in json.load(f):
                    self.layouts.append({"sig": np.asarray(e["sig"], np.float32).reshape(16, 16),
                                         "slots": e["slots"]})
        except (OSError, ValueError, KeyError):
            pass

    def _find(self, lay16, create=False):
        best, best_c = None, self.SAME
        for e in self.layouts:
            c = float((e["sig"] * lay16).sum())
            if c >= best_c:
                best, best_c = e, c
        if best is None and create:
            best = {"sig": lay16, "slots": {}}
            self.layouts.append(best)
        return best

    def lookup(self, lay, x, y):
        e = self._find(small_sig(lay))
        if not e:
            return None
        for key, name in e["slots"].items():
            sx, sy = map(int, key.split(","))
            if abs(sx - x) <= self.NEAR and abs(sy - y) <= self.NEAR:
                return name
        return None

    def slots(self, lay):
        e = self._find(small_sig(lay))
        return [(*map(int, k.split(",")), n) for k, n in e["slots"].items()] if e else []

    def learn(self, lay, x, y, name):
        e = self._find(small_sig(lay), create=True)
        for key in list(e["slots"]):
            sx, sy = map(int, key.split(","))
            if abs(sx - x) <= self.NEAR and abs(sy - y) <= self.NEAR:
                del e["slots"][key]
        e["slots"][f"{x},{y}"] = name
        self.save()

    def count(self):
        return sum(len(e["slots"]) for e in self.layouts)

    def save(self):
        try:
            tmp = self.path + ".part"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump([{"sig": e["sig"].ravel().round(5).tolist(), "slots": e["slots"]} for e in self.layouts],
                          f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError:
            pass


class SlotMaps:
    """Карта вкладки: где какой предмет (у специальных вкладок у каждого предмета своё место). Раскладка 16×16 ->
    [[x, y, название]] из последнего полного разбора. По карте вкладка разбирается за доли секунды
    (stashscan.Scanner.verify). Файл slot_maps.json рядом с программой."""

    SAME = 0.9
    LIMIT = 80

    def __init__(self, path):
        self.path = path
        self.layouts = []
        try:
            with open(path, encoding="utf-8") as f:
                for e in json.load(f):
                    self.layouts.append({"sig": np.asarray(e["sig"], np.float32).reshape(16, 16),
                                         "slots": [tuple(s) for s in e["slots"] if len(s) >= 3]})
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def _find(self, sig):
        best, best_c = None, self.SAME
        for e in self.layouts:
            c = float((e["sig"] * sig).sum())
            if c >= best_c:
                best, best_c = e, c
        return best

    def get(self, lay):
        e = self._find(small_sig(lay))
        return list(e["slots"]) if e else None

    def put(self, lay, slots):
        sig = small_sig(lay)
        e = self._find(sig)
        if e is None:
            e = {"sig": sig, "slots": []}
            self.layouts.append(e)
        e["slots"] = [(int(x), int(y), str(n), round(float(r[0]) if r else 1.0, 3)) for x, y, n, *r in slots]
        self.layouts = [x for x in self.layouts if x is not e][-(self.LIMIT - 1):] + [e]   # свежие — в конце
        try:
            tmp = self.path + ".part"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump([{"sig": x["sig"].ravel().round(5).tolist(), "slots": x["slots"]} for x in self.layouts],
                          f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError:
            pass
