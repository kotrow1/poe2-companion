"""Цены на панели наград экспедиции (Runeshape Combinations / награды Verisium Remnant).

Панель — список строк текстом («1x Thaumaturgic Flux (Level 19)», «Verisium Pile», «Support: …»), поэтому
читаем её не значками, а текстом: Windows OCR по области, которую пользователь один раз выделил мышью.
Строка -> количество + название -> цена poe.ninja. Гемы/флюсы с уровнем — только точное совпадение уровня
(соседние уровни стоят в разы по-разному): уровень не прочитан — «?», а не чужая цена.
Без Windows: разбор строк и сопоставление тестируются на синтетике (tests/test_rewards.py)."""
import difflib
import re

PAPER_MIN = 0.3            # доля светлой «бумаги» в самой светлой полосе области: панель открыта
PAPER_BANDS = 16           # полос по высоте (полоса ~ строка награды): у панели с 1–3 наградами светлые только строки
                           # сверху, ниже — тёмная пустая «бумага». Журнал пользователя 28.12 (8 полос): открыта 0.41–0.65,
                           # закрыта 0.03; по скрину с 16 полосами: строки 0.62, игра ≤ 0.1
TITLE = re.compile(r"runeshape|combination", re.I)
MATCH_MIN = 0.86           # нечёткое совпадение названия (ошибки OCR), как в poecraft
LEVEL_RE = re.compile(r"\(\s*(?:level|lvl|ур(?:овень)?\.?)\s*([0-9lIoOSB]{1,2})\s*\)", re.I)
# «3x Name» (x бывает латинской, кириллической х или знаком ×; OCR приклеивает его к слову)
LEAD_QTY = re.compile(r"^\s*([0-9lIoO]{1,4})\s*[xх×]\s*(?=\S)", re.I)
TAIL_QTY = re.compile(r"\s+(?:[xх×]\s*([0-9lIoOSB]{1,3})|[(\[{]\s*([0-9lIoOSB]{1,3})\s*[)\]}])\s*$", re.I)
# названия наград без цены на poe.ninja (готовые гемы Калгуура, не «неогранённые»)
NO_PRICE = re.compile(r"^(skill|support|skill level \d+)\s*:", re.I)
DIGITS = str.maketrans({"l": "1", "I": "1", "i": "1", "o": "0", "O": "0", "S": "5", "B": "8"})


def to_int(s):
    try:
        return int(s.translate(DIGITS))
    except (TypeError, ValueError):
        return None


def norm(s):
    s = s.lower().replace("’", "'").replace("`", "'")
    s = re.sub(r"[^a-zа-яё0-9' ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def strip_noise(text):
    """Начало строки — значки рун слева читаются обрывками («l8», «%», «ф»): токены без трёх букв подряд до
    названия — прочь (кроме количества «3x»)."""
    words = text.split()
    while len(words) > 1 and not LEAD_QTY.match(" ".join(words)) \
            and not re.search(r"[A-Za-zА-Яа-яЁё]{3}", words[0]):
        words.pop(0)
    return " ".join(words)


def parse_row(text):
    """Строка панели -> (количество, название без количества, уровень или None). Название — как в игре."""
    text = strip_noise(text.strip())
    qty = 1
    m = LEAD_QTY.match(text)
    if m and to_int(m.group(1)):
        qty, text = to_int(m.group(1)), text[m.end():]
    level = None
    lm = LEVEL_RE.search(text)
    if lm:
        level = to_int(lm.group(1))
        text = (text[:lm.start()] + text[lm.end():]).strip()
    else:
        m = TAIL_QTY.search(text)
        if m and to_int(m.group(1) or m.group(2)):
            qty, text = to_int(m.group(1) or m.group(2)), text[:m.start()]
    return qty, text.strip(" .,:;-"), level


class Pricer:
    """Сопоставление названий наград с ценами каталога (stash.Catalog). Уровень — частью имени на poe.ninja:
    «Thaumaturgic Flux (Level 19)», «Uncut Skill Gem (Level 20)»."""

    def __init__(self, catalog):
        self.catalog = catalog
        self.base, self.levels = {}, {}
        for p in catalog.by_name.values():
            m = LEVEL_RE.search(p.name)
            if m:
                b = norm(p.name[:m.start()])
                self.levels.setdefault(b, {})[int(m.group(1))] = p
            else:
                self.base[norm(p.name)] = p
        self.names = list(self.base) + list(self.levels)

    def _best(self, key):
        if key in self.base or key in self.levels:
            return key
        best = difflib.get_close_matches(key, self.names, n=1, cutoff=MATCH_MIN)
        return best[0] if best else None

    def price(self, text):
        """Строка OCR -> dict(name, qty, each, divine, unsure) или None (не цена: «Support: …», не узнано)."""
        qty, name, level = parse_row(text)
        if len(name) < 4 or NO_PRICE.match(name):
            return None
        key = self._best(norm(name))
        if key is None:
            return None
        if key in self.levels:
            p = self.levels[key].get(level) if level else None
            if p is None:                       # уровень не прочитан / такого на poe.ninja нет — не гадаем
                return dict(name=name, qty=qty, each=0.0, divine=0.0, unsure=True)
        else:
            p = self.base[key]
        return dict(name=p.name, qty=qty, each=p.divine, divine=p.divine * qty, unsure=False)


def paper_share(region_bgr):
    """Доля светлых малонасыщенных пикселей (бумага строк панели) в самой светлой из PAPER_BANDS полос по высоте."""
    import cv2
    hsv = cv2.cvtColor(region_bgr, cv2.COLOR_BGR2HSV)
    light = (hsv[..., 2] > 150) & (hsv[..., 1] < 90)
    h = light.shape[0]
    step = max(1, h // PAPER_BANDS)
    return max(float(light[y:y + step].mean()) for y in range(0, max(1, h - step + 1), step))


def group_rows(lines):
    """Строки OCR [(текст, x, y, w, h)] -> строки панели: куски на одной высоте склеиваются слева направо
    (значки рун и текст OCR отдаёт отдельными строками). -> [(текст, y_центр, высота)]."""
    rows = []
    for text, x, y, w, h in sorted(lines, key=lambda l: l[2] + l[4] / 2):
        cy = y + h / 2
        for r in rows:
            if abs(r["cy"] - cy) < max(r["h"], h) * 0.6:
                r["parts"].append((x, text))
                r["h"] = max(r["h"], h)
                break
        else:
            rows.append(dict(cy=cy, h=h, parts=[(x, text)]))
    return [(" ".join(t for _, t in sorted(r["parts"])), r["cy"], r["h"]) for r in rows]


def read_panel(region_bgr, ocr_boxes, pricer):
    """Область панели -> [dict(... как Pricer.price, y=центр строки в области, h)] или None, если панель закрыта."""
    if paper_share(region_bgr) < PAPER_MIN:
        return None
    out = []
    for text, cy, h in group_rows(ocr_boxes(region_bgr)):
        r = pricer.price(text)
        if r:
            r.update(y=cy, h=h, text=text)
            out.append(r)
        else:
            _q, name, _l = parse_row(text)
            if len(re.sub(r"[^A-Za-zА-Яа-я]", "", name)) >= 6 and not TITLE.search(text):
                # прочитана, но цены нет («Unique Ring» — случайная уникальная, готовый гем) — «нет цены»,
                # чтобы было видно, что панель читается
                out.append(dict(name=name, qty=_q, each=0.0, divine=0.0, unsure=False, noprice=True,
                                y=cy, h=h, text=text))
    priced = [r for r in out if r["divine"] > 0]
    if priced:
        max(priced, key=lambda r: r["divine"])["best"] = True
    return out
