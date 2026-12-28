"""Распознавание вкладки стэша по снимку (без Windows): какие предметы лежат и сколько их.

Как работает:
1. Грубый поиск на снимке в половинном размере — для каждой точки лучший из всех значков каталога.
2. В найденных местах — уточнение в полном размере, но только по 12 лучшим кандидатам.
3. Пустые ячейки (блёклый «призрак» значка) отсеиваются по синему фону занятой ячейки.
4. Одинаковые значки тиров (Orb / Greater / Perfect) различаются по положению в ряду: слева направо.
5. Количество — OCR белых цифр в левом верхнем углу ячейки (функция передаётся снаружи).

Снимок можно разбирать в фоне: функция чистая, окна не трогает. Ничего не нажимает."""
import hashlib
import os
import re
from dataclasses import dataclass

import cv2
import numpy as np


def imread(path, flags=cv2.IMREAD_COLOR):
    """cv2.imread на Windows не открывает пути с не-ASCII (папка пользователя «Максим») — читаем байты сами."""
    try:
        data = np.fromfile(path, dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, flags) if data.size else None


def imwrite(path, img):
    """Пара к imread: cv2.imwrite с кириллицей в пути молча ничего не пишет."""
    ok, buf = cv2.imencode(os.path.splitext(path)[1] or ".png", img)
    if ok:
        buf.tofile(path)
    return bool(ok)

TIER_ORDER = ("", "greater", "perfect")


@dataclass
class Hit:
    name: str
    category: str
    x: int
    y: int
    size: int
    score: float
    occupied: bool
    qty: int = 1
    qty_read: bool = False
    margin: float = 1.0       # отрыв от следующего по похожести значка (другого предмета): чем больше, тем надёжнее


def snapshot_key(img):
    """Отпечаток снимка: одинаковая вкладка в том же состоянии -> тот же ключ (разбор не повторяем)."""
    small = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (96, 96), interpolation=cv2.INTER_AREA)
    return hashlib.sha1((small // 8).tobytes()).hexdigest()[:16]


SCAN_VERSION = 2                 # поднимать, когда распознавание заметно меняется: сохранённые вкладки разберутся заново
TIER_Y, TIER_X = 0.66, 0.62      # угол с римской цифрой тира (доли ячейки): строки ниже TIER_Y, столбцы правее TIER_X


def _tier_base(item_id):
    m = re.match(r"(greater|perfect)-(.+)", item_id)
    return (m.group(1), m.group(2)) if m else ("", item_id)


class Scanner:
    def __init__(self, prices, size=46, coarse_min=0.55, accept=0.62, occupied_min=0.25):
        """prices — [stash.Price] с иконками. size — размер значка на экране (у 1920×1009 — 46)."""
        self.size, self.coarse_min, self.accept, self.occupied_min = size, coarse_min, accept, occupied_min
        h = size // 2
        self.t = []
        for p in prices:
            if not p.icon:
                continue
            im = imread(p.icon, cv2.IMREAD_UNCHANGED)
            if im is None or im.ndim != 3 or im.shape[2] != 4 or im.shape[0] != im.shape[1]:
                continue
            full = cv2.resize(im[..., :3], (size, size), interpolation=cv2.INTER_AREA)
            fm = (cv2.resize(im[..., 3], (size, size)) > 128).astype(np.uint8)
            fm[:int(size * 0.32), :int(size * 0.62)] = 0        # там цифры количества — они закрывают значок
            if fm.sum() < size * size * 0.12:
                continue
            half = cv2.resize(im[..., :3], (h, h), interpolation=cv2.INTER_AREA)
            hm = (cv2.resize(im[..., 3], (h, h)) > 128).astype(np.uint8)
            hm[:int(h * 0.32), :int(h * 0.62)] = 0
            self.t.append((p, full, fm, half, hm))
        self.index = {p.name: i for i, (p, *_rest) in enumerate(self.t)}
        # одинаковые картинки (тиры одной сферы) — одна группа
        self.same = {}
        seen = {}
        for p, full, *_ in self.t:
            key = hashlib.sha1(full.tobytes()).hexdigest()
            seen.setdefault(key, []).append(p)
        for group in seen.values():
            for p in group:
                self.same[p.name] = group
        # тиры одной сферы (одинаковая картинка): игра рисует поверх значка римскую II / III в правом нижнем углу,
        # на значках poe.ninja её нет — этот угол не сравниваем (Perfect Chaos 0.62 -> 0.71, Perfect Transmutation
        # 0.68 -> 0.80 на снимках 28.12; у одиночных предметов угол оставляем — там это часть значка)
        for i, (p, full, fm, half, hm) in enumerate(self.t):
            if len(self.same.get(p.name, ())) > 1:
                fm, hm = fm.copy(), hm.copy()
                fm[int(size * TIER_Y):, int(size * TIER_X):] = 0
                hm[int(h * TIER_Y):, int(h * TIER_X):] = 0
                self.t[i] = (p, full, fm, half, hm)

    def scan(self, img):
        """img — BGR снимок панели стэша. -> [Hit] (и занятые, и пустые — у пустых occupied=False)."""
        s, h = self.size, self.size // 2
        small = cv2.resize(img, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        if small.shape[0] < h or small.shape[1] < h:
            return []
        shape = (small.shape[0] - h + 1, small.shape[1] - h + 1)
        best = np.full(shape, -1, np.float32)
        arg = np.zeros(shape, np.int32)
        second = np.full(shape, -1, np.float32)              # второй по силе значок в точке
        arg2 = np.zeros(shape, np.int32)
        for i, (_, _, _, half, hm) in enumerate(self.t):
            r = np.nan_to_num(cv2.matchTemplate(small, half, cv2.TM_CCOEFF_NORMED, mask=hm),
                              nan=-1, posinf=-1, neginf=-1)
            up = r > best
            mid = ~up & (r > second)
            second[up], arg2[up] = best[up], arg[up]
            best[up], arg[up] = r[up], i
            second[mid], arg2[mid] = r[mid], i
        cands = []
        for idx in np.argsort(best, axis=None)[::-1]:
            y, x = divmod(int(idx), shape[1])
            if best[y, x] < self.coarse_min:
                break
            if any(abs(x - a) < h * 0.8 and abs(y - b) < h * 0.8 for a, b, _ in cands):
                continue
            ys, xs = slice(max(0, y - 3), y + 4), slice(max(0, x - 3), x + 4)
            near = set(arg[ys, xs].ravel().tolist()) | set(arg2[ys, xs].ravel().tolist())
            cands.append((x, y, near))
        hits = []
        for cx, cy, near in cands:
            X, Y = cx * 2, cy * 2
            x0, y0 = max(0, X - 6), max(0, Y - 6)
            reg = img[y0:Y + s + 6, x0:X + s + 6]
            if reg.shape[0] < s or reg.shape[1] < s:
                continue
            scores = []
            for i in near:
                p, full, fm, _, _ = self.t[i]
                r = np.nan_to_num(cv2.matchTemplate(reg, full, cv2.TM_CCOEFF_NORMED, mask=fm),
                                  nan=-1, posinf=-1, neginf=-1)
                _, v, _, loc = cv2.minMaxLoc(r)
                scores.append((v, p, loc))
            if not scores:
                continue
            best_v, best_p, best_loc = max(scores, key=lambda z: z[0])
            same = {q.name for q in self.same.get(best_p.name, [best_p])}
            others = [v for v, p, _ in scores if p.name not in same]
            margin = best_v - max(others) if others else 1.0
            if best_v < self.accept:
                continue
            X, Y = x0 + best_loc[0], y0 + best_loc[1]
            if any(abs(X - o.x) < s * 0.6 and abs(Y - o.y) < s * 0.6 for o in hits):
                continue
            hits.append(Hit(best_p.name, best_p.category, X, Y, s, round(best_v, 3), self._occupied(img, X, Y, best_v),
                            margin=round(float(margin), 3)))
        self._drop_strangers(hits)
        self._resolve_tiers(hits)
        self._resolve_essences(hits)
        return hits

    VERIFY_EMPTY = 0.45       # блёклый значок пустой ячейки похож на свой шаблон хотя бы так
    VERIFY_SHARE = 0.7        # столько пустых ячеек карты должно узнаться — иначе это другая вкладка

    def verify(self, img, slots, pad=5):
        """Быстрый разбор по карте вкладки (у специальных вкладок у каждого предмета своё место).
        slots — [(x, y, название[, отрыв])] из прошлого полного разбора этой раскладки. Каждую ячейку сверяем только
        с её значком: десятки сравнений вместо тысяч. -> [Hit] или None (не сошлось — нужен полный разбор)."""
        s = self.size
        hits, ghosts, ghosts_ok = [], 0, 0
        for x, y, name, *rest in slots:
            margin = float(rest[0]) if rest else 1.0
            i = self.index.get(name)
            if i is None:
                return None
            p, full, fm, _, _ = self.t[i]
            x0, y0 = max(0, x - pad), max(0, y - pad)
            reg = img[y0:y + s + pad, x0:x + s + pad]
            if reg.shape[0] < s or reg.shape[1] < s:
                return None
            r = np.nan_to_num(cv2.matchTemplate(reg, full, cv2.TM_CCOEFF_NORMED, mask=fm),
                              nan=-1, posinf=-1, neginf=-1)
            _, v, _, loc = cv2.minMaxLoc(r)
            X, Y = x0 + loc[0], y0 + loc[1]
            occ = self._occupied(img, X, Y, v)
            if occ and v < self.accept:
                return None                        # в ячейке что-то другое (или карта не от этой вкладки)
            if not occ:
                ghosts += 1
                if v >= self.VERIFY_EMPTY:
                    ghosts_ok += 1
                else:
                    X, Y = x, y
            hits.append(Hit(p.name, p.category, X, Y, s, round(float(v), 3), occ, margin=margin))
        if ghosts and ghosts_ok < ghosts * self.VERIFY_SHARE:
            return None
        return hits

    ESS_RE = re.compile(r"^(Lesser |Greater |Perfect )?Essence of (.+)$")
    ESS_TIERS = ("Lesser ", "", "Greater ", "Perfect ")
    ESS_BLOCKS = (27, 364)        # левые столбцы двух блоков эссенций (x значка в панели, при 46 px)
    ESS_Y0 = 13                   # y верхней строки

    def _resolve_essences(self, hits):
        """Вкладка эссенций: строка блока — один тип, столбец — тир (Lesser, обычная, Greater, Perfect).
        Тип строки — голосованием всех ячеек строки (и занятых, и блёклых пустых), тир — по столбцу."""
        ess = [h for h in hits if h.category == "Essences" and self.ESS_RE.match(h.name)]
        if len(ess) < 8 or len(ess) < len(hits) * 0.5:
            return
        names = {p.name for p, *_ in self.t}
        k = self.size / 46.0                               # раскладка снята при значке 46 px
        px, py = 50.7 * k, 56.7 * k                        # шаг столбцов и строк
        rows = {}
        for h in ess:
            for bi, bx in enumerate(self.ESS_BLOCKS):
                col = round((h.x - bx * k) / px)
                if 0 <= col <= 3 and abs(h.x - (bx * k + col * px)) < px * 0.35:
                    rows.setdefault((bi, round((h.y - self.ESS_Y0 * k) / py)), []).append((h, col))
                    break
        # голоса каждой строки за типы
        votes_by_row = {}
        for key, row in rows.items():
            votes = {}
            for h, _col in row:
                base = self.ESS_RE.match(h.name).group(2)
                votes[base] = votes.get(base, 0) + h.score
            votes_by_row[key] = votes
        # каждый тип — ровно в одной строке вкладки: раздаём пары (строка, тип) от самых уверенных;
        # тип годится строке, только если у него есть тир для каждой занятой ячейки этой строки
        pairs = sorted(((v, key, base) for key, votes in votes_by_row.items() for base, v in votes.items()),
                       reverse=True)
        row_type, used = {}, set()
        for v, key, base in pairs:
            if key in row_type or base in used:
                continue
            need = {col for h, col in rows[key] if h.occupied}
            if all(f"{self.ESS_TIERS[c]}Essence of {base}" in names for c in need):
                row_type[key] = base
                used.add(base)
        for key, row in rows.items():
            base = row_type.get(key)
            if base is None:
                continue
            for h, col in row:
                name = f"{self.ESS_TIERS[col]}Essence of {base}"
                if name in names:
                    h.name = name

    @staticmethod
    def _drop_strangers(hits, share=0.15, sure=0.8):
        """Во вкладке лежат предметы одного-двух видов; одиночка из чужой категории с не очень высокой
        уверенностью — скорее ошибка (так «идол» находился на месте сферы)."""
        if len(hits) < 5:
            return
        count = {}
        for hh in hits:
            count[hh.category] = count.get(hh.category, 0) + 1
        hits[:] = [hh for hh in hits if count[hh.category] / len(hits) >= share or hh.score >= sure]

    OCC_BRIGHT = 150          # яркий значок (90-й перцентиль яркости): у лежащих 160–240, у блёклых пустых — до 60
    OCC_SURE = 0.8            # …и узнан уверенно (ложные находки на узорах панели — 0.62–0.74)

    def _occupied(self, img, x, y, score=0.0):
        """Занятая ячейка: тёмно-синий фон по верхнему и нижнему краю значка, либо (крупные значки — Perfect-эссенции —
        закрывают край целиком) значок яркий, а не блёклый «призрак», и узнан уверенно."""
        s = self.size
        edge = np.concatenate([img[y:y + 3, x:x + s].reshape(-1, 3), img[y + s - 3:y + s, x:x + s].reshape(-1, 3)])
        c = img[y + s // 6:y + s - s // 6, x + s // 6:x + s - s // 6]
        if edge.size == 0 or c.size == 0:
            return False
        e = edge.astype(int)
        share = float(((e[:, 0] > e[:, 1] + 10) & (e[:, 0] > e[:, 2] + 10)).mean())
        v90 = float(np.percentile(cv2.cvtColor(c, cv2.COLOR_BGR2HSV)[..., 2], 90))
        if share >= self.occupied_min:
            return v90 >= 45                     # синий фон, но совсем тёмная середина — это не стопка
        return v90 >= self.OCC_BRIGHT and score >= self.OCC_SURE

    def _resolve_tiers(self, hits):
        """Тиры с одинаковым значком: в одном ряду слева направо — обычный, Greater, Perfect."""
        pitch = self.size * 1.22
        groups = {}
        for hh in hits:
            grp = self.same.get(hh.name, [])
            if len(grp) < 2:
                continue
            key = (tuple(sorted(p.name for p in grp)), round(hh.y / (self.size * 0.6)))
            groups.setdefault(key, []).append(hh)
        all_x = [hh.x for row in groups.values() for hh in row]
        for (names, _), row in groups.items():
            by_tier = {}
            for p in self.same[row[0].name]:
                tier, _base = _tier_base(p.id)
                by_tier[tier] = p
            # столбцы тиров одинаковы для всех рядов вкладки: считаем от самого левого значка-тира
            xmin = min(x for x in all_x if abs(x - min(hh.x for hh in row)) < pitch * 3)
            for hh in row:
                idx = min(2, max(0, round((hh.x - xmin) / pitch)))
                p = by_tier.get(TIER_ORDER[idx])
                if p:
                    hh.name, hh.category = p.name, p.category


def read_quantities(img, hits, ocr):
    """Белые цифры в левом верхнем углу занятой ячейки. ocr(картинка BGR) -> текст. Не прочитали — 1."""
    for hh in hits:
        if not hh.occupied:
            continue
        s = hh.size
        crop = img[max(0, hh.y - 6):hh.y + int(s * 0.27), max(0, hh.x - 6):hh.x + int(s * 0.75)]
        if crop.size == 0:
            continue
        digits = re.sub(r"\D", "", ocr(text_mask(crop)) or "")
        if digits:
            hh.qty, hh.qty_read = int(digits[:6]), True
    return hits


def text_mask(crop):
    """Светлые бесцветные пиксели (цифры) — чёрным на белом, крупно: так OCR читает надёжнее."""
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 2] > 165) & (hsv[..., 1] < 70)).astype(np.uint8) * 255
    m = cv2.resize(m, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    m = cv2.copyMakeBorder(255 - m, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=255)
    return cv2.cvtColor(m, cv2.COLOR_GRAY2BGR)


# ---------- свои цифры: шрифт и размер у игрока не меняются, шаблоны 0–9 надёжнее общего OCR ----------
def digit_glyphs(band, with_ring=False, k=1.0):
    """Белые цифры в полосе над значком -> [(x, глиф 8×12)] слева направо.
    with_ring=True — ещё и яркость обводки вокруг знака: у цифр игры обводка чёрная, у символов рун — свечение.
    k — во сколько раз полоса крупнее эталонной (окно игры выше 1009: цифры читаем с полного кадра, не размытыми)."""
    hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 2] > 160) & (hsv[..., 1] < 80)).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    comps = [list(st[i]) + [i] for i in range(1, n) if st[i][3] >= 8 * k and st[i][4] >= 10 * k * k]
    if not comps:
        return []
    first = min(comps, key=lambda c: c[0])
    row = sorted((c for c in comps if abs(c[1] - first[1]) <= 3 * k and abs(c[3] - first[3]) <= 3 * k), key=lambda c: c[0])
    seq = [row[0]]
    for c in row[1:]:
        if c[0] - (seq[-1][0] + seq[-1][2]) > 3 * k:
            break
        seq.append(c)
    dw = max(5 * k, max(c[3] for c in seq) * 0.62)
    v = hsv[..., 2]
    out = []
    for x, y, w, h, _a, idx in seq:
        comp = (lab == idx).astype(np.uint8)
        if k > 1.15:    # крупнее эталона — у края цифры ореол сглаживания; обводку смотрим на пиксель дальше
            r = int(np.ceil(k)) + 1
            ring = cv2.dilate(comp, np.ones((2 * r + 1, 2 * r + 1), np.uint8)) - cv2.dilate(comp, np.ones((3, 3), np.uint8))
        else:
            ring = cv2.dilate(comp, np.ones((3, 3), np.uint8)) - comp
        ring_v = float(v[ring > 0].mean()) if ring.any() else 0.0
        parts = max(1, round(w / dw))
        for k in range(parts):
            xs, xe = x + k * w // parts, x + (k + 1) * w // parts
            g = cv2.resize(m[y:y + h, xs:xe] * 255, (8, 12), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
            out.append((xs, g, ring_v) if with_ring else (xs, g))
    return out


RING_MAX = 70          # яркость обводки: у цифр игры 13–45, у значков/символов рун 100+
RING_MAX_BIG = 95      # окно крупнее 1009 (2560×1440): обводка тоньше относительно ореола — у цифр до 84


class DigitReader:
    """Шаблоны цифр (data/digits.json): {"0": [[...12×8...]], ...}."""

    def __init__(self, templates, max_dist=0.27):
        self.t = {d: np.asarray(v, np.float32) for d, v in templates.items()}
        self.max_dist = max_dist

    def read(self, band, k=1.0):
        text = ""
        for _, g, ring in digit_glyphs(band, with_ring=True, k=k):
            if ring > (RING_MAX_BIG if k > 1.15 else RING_MAX):   # нет чёрной обводки — кусок значка или символ руны
                break
            dist, best = min((float(np.abs(self.t[d] - g).mean()), d) for d in self.t)
            if dist > self.max_dist:            # не похоже на цифру — число кончилось
                break
            text += best[0]                     # «5b» — второй образец той же цифры
        return text

    def __call__(self, img, hits, src=None, k=1.0):
        """src — та же панель в полном разрешении окна (в k раз крупнее img): цифры читаем с неё."""
        if src is None or k == 1.0:
            src, k = img, 1.0
        for hh in hits:
            if not hh.occupied:
                continue
            txt = ""
            for dy in (-8, -2, -14):        # значок бывает меньше или больше ячейки — пробуем полосу пониже и повыше
                y0, y1 = round(max(0, hh.y + dy) * k), round((hh.y + dy + 20) * k)
                x0, x1 = round(max(0, hh.x - 10) * k), round((hh.x + 36) * k)
                cands = [(src[y0:y1, x0:x1], k)]
                if k != 1.0:                # крупное окно: и с полного кадра, и с уменьшенного — что прочтётся полнее
                    cands.append((img[max(0, hh.y + dy):hh.y + dy + 20, max(0, hh.x - 10):hh.x + 36], 1.0))
                for band, kk in cands:
                    got = self.read(band, kk) if band.size else ""
                    if len(got) > len(txt):     # полоса могла срезать первую цифру («16» -> «6») — берём самое длинное
                        txt = got
            if txt:
                hh.qty, hh.qty_read = int(txt[:6]), True
        return hits
