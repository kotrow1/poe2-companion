"""Наблюдение за стэшем: панель открыта -> вкладка сменилась и устоялась -> снимок в очередь ->
разбор в фоне (stashscan) -> стоимость по вкладкам. Только смотрит на экран: ничего не нажимает.

Части без Windows (поиск панели, ключ вкладки, очередь) тестируются на снимках."""
import json
import os
import queue
import threading
import time

import cv2
import numpy as np

import stashscan

# относительно левого верхнего угла надписи «STASH» (у окна 1920×1009; масштабируется по размеру надписи)
PANEL_OFF = (-215, 78, 590, 580)      # x, y, ширина, высота области ячеек
TABBAR_OFF = (-220, 44, 600, 26)      # полоса закладок
BANNER_MIN = 0.85
DIM_MEAN = 20.0                       # средняя яркость панели ниже — экран притемнён (обычно 30+, притемнённый ~14)
# «проверить» (в итог не входит): дорогая стопка, а значок мало отличается от значка другого предмета.
# Отрыв от следующего по похожести (Hit.margin) надёжнее самой похожести: у валюты, наполовину закрытой цифрами,
# похожесть 0.67–0.8, но отрыв 0.15–0.37; у рун и эссенций (почти одинаковые значки) отрыв 0.001–0.1
DOUBT_DIV = 2.0
SAME_STACKS = 0.8          # доля совпавших стопок (имя + ячейка), чтобы две записи считать одной вкладкой
UNREAD_BROKEN = 0.6        # доля стопок без числа, при которой кадр считаем испорченным
GONE_CONFIRM_DIV = 0.5      # стопка дороже — «потрачена» только если её ячейка пуста на двух снимках подряд
                            # (журнал 28.12: Exalted / Vaal «spent» на одном снимке и вернулись через 3 с)
DOUBT_MARGIN = 0.1
UNSURE_CATS = {"Essences"}            # тип эссенции — по строке (голосованием), отрыв значка тут не мерило
STABLE_FRAMES = 2                     # столько одинаковых кадров подряд — вкладка устоялась
PIX_DIFF = 40                         # пиксель «изменился», если яркость отличается больше
STILL_PIX = 60                        # меньше стольких изменившихся пикселей между кадрами — картинка стоит
COVER_CELL = 0.10                     # доля изменившихся пикселей ячейки — её закрыла подсказка игры
COVER_ALL = 0.7                       # столько ячеек с подписями изменилось — сменилась вкладка, прячем все
CELL = 46                             # размер ячейки (эталон 1009)
LABEL_STRIP = 18                      # высота подписи цены внизу ячейки (с запасом)
NEW_PIX = 25                          # больше стольких отличий от прошлого снимка — снимаем заново
                                      # (даже смена одной цифры 398 -> 397 — это десятки пикселей)


def find_banner(frame, banner):
    """Где надпись «STASH» (ищем в левой половине окна — справа такая же у инвентаря). -> (x, y) или None."""
    h, w = frame.shape[:2]
    area = frame[:min(h, 200), :w // 2]
    if area.shape[0] < banner.shape[0] or area.shape[1] < banner.shape[1]:
        return None
    r = cv2.matchTemplate(area, banner, cv2.TM_CCOEFF_NORMED)
    _, v, _, loc = cv2.minMaxLoc(r)
    return loc if v >= BANNER_MIN else None


def _far(a, b, tol=3):
    """Надпись «STASH» сдвинулась больше чем на tol px (другое место панели или ложная находка на смазанном кадре)."""
    return abs(a[0] - b[0]) > tol or abs(a[1] - b[1]) > tol


def crop(frame, origin, off):
    x, y = origin[0] + off[0], origin[1] + off[1]
    return frame[max(0, y):max(0, y + off[3]), max(0, x):max(0, x + off[2])]


def tab_key(tabbar):
    """Ключ вкладки — по подсвеченной (зелёной) закладке: её текст, в двоичном виде, уменьшенный.
    -> (ключ, картинка закладки) или (None, None)."""
    if tabbar.size == 0:
        return None, None
    b, g, r = [tabbar[..., i].astype(int) for i in range(3)]
    green = (g > r + 15) & (g > b + 25) & (g > 60)
    cols = green.mean(0) > 0.25
    if not cols.any():
        return None, None
    runs, start = [], None
    for i, c in enumerate(list(cols) + [False]):
        if c and start is None:
            start = i
        elif not c and start is not None:
            if runs and start - runs[-1][1] < 14:          # текст разрывает зелёную заливку — склеиваем
                runs[-1] = (runs[-1][0], i)
            else:
                runs.append((start, i))
            start = None
    x0, x1 = max(runs, key=lambda s: s[1] - s[0])
    if x1 - x0 < 30:
        return None, None
    tab = tabbar[:, x0:x1]
    g = cv2.cvtColor(tab, cv2.COLOR_BGR2GRAY)
    g = g[3:-3, 6:-6] if g.shape[0] > 10 and g.shape[1] > 20 else g
    small = cv2.resize(g, (24, 4), interpolation=cv2.INTER_AREA) // 48   # грубо: устойчиво к мелкому шуму
    import hashlib
    return "t" + hashlib.sha1(small.tobytes() + bytes([min(255, tab.shape[1] // 8)])).hexdigest()[:10], tab


def layout_sig(panel):
    """Раскладка вкладки: рамки и сетка ячеек (границы), не зависят от того, что лежит. Сходство двух —
    скалярное произведение: та же вкладка ~1.0, закрытая наполовину ~0.65, другая вкладка 0.0–0.2."""
    e = cv2.Canny(cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY), 40, 120)
    s = cv2.resize(e.astype(np.float32), (64, 64), interpolation=cv2.INTER_AREA)
    s -= s.mean()
    n = float(np.linalg.norm(s))
    return s / n if n else s


LAYOUT_SAME = 0.5
DEBUG_KEEP = 60                       # файлов в stash_debug/ (≈ 12 последних снимков)
HOVER_TRIES = 6                       # попыток прочитать подсказку над одной ячейкой подряд (через 0.6 с)
OUTSIDE_PIX = 120                     # столько изменившихся пикселей вне ячеек карты — нужен полный разбор


def signature(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def changed_pixels(a, b):
    if a is None or b is None or a.shape != b.shape:
        return 10 ** 9
    return int(np.count_nonzero(cv2.absdiff(a, b) > PIX_DIFF))


def same_stacks(a, b, need=SAME_STACKS):
    """Две записи вкладки — одна и та же вкладка: те же предметы в тех же ячейках (количества могут отличаться).
    Две разные обычные вкладки с одинаковыми стопками на тех же местах почти не бывают, а специальная вкладка
    каждого вида у игрока одна. Нужно не меньше 3 стопок с обеих сторон."""
    a = [i for i in a if i.get("priced", True)]
    b = [i for i in b if i.get("priced", True)]
    if min(len(a), len(b)) < 3:
        return False
    hit = sum(any(j["name"] == i["name"] and abs(j["x"] - i["x"]) < 14 and abs(j["y"] - i["y"]) < 14 for j in b)
              for i in a)
    return hit >= need * max(len(a), len(b))


def dedupe(tabs, tab_no, log=lambda *a: None):
    """Склеить уже накопленные дубли (сохранённые вкладки прошлых версий): остаётся самая свежая запись."""
    keys = sorted(tabs, key=lambda k: tabs[k].get("time", 0), reverse=True)
    gone = {}                                 # склеенный ключ -> оставшийся
    for i, k in enumerate(keys):
        if k in gone or tabs[k].get("skip"):
            continue
        for o in keys[i + 1:]:
            if o not in gone and not tabs[o].get("skip") and same_stacks(tabs[k]["items"], tabs[o]["items"]):
                gone[o] = k
                if o in tab_no and (k not in tab_no or tab_no[o] < tab_no[k]):
                    tab_no[k] = tab_no[o]
                    tabs[k]["no"] = tab_no[o]
                log(f"STASH tab {o} is an older copy of {k} — merged")
    for o in gone:
        del tabs[o]
    return gone


class Watcher:
    """Принимает кадры окна игры (feed), сам решает, когда снять вкладку, и разбирает снимки в фоне.
    Результат по вкладкам — self.tabs: ключ -> dict(items, divine, time, name, hits)."""

    def __init__(self, banner, scanner, digits, catalog, log=print, debug_dir=None, learned=None, maps=None):
        self.banner, self.scanner, self.digits, self.catalog = banner, scanner, digits, catalog
        self.learned = learned          # hover.LearnedSlots: ячейки, узнанные по подсказке при наведении
        self.maps = maps                # hover.SlotMaps: где какой предмет — быстрый разбор по карте
        self.key_slots = {}             # ключ вкладки -> карта этого сеанса [(x, y, название)]
        self.panels = {}                # ключ вкладки -> серый снимок последнего разбора (где изменилось)
        self.full_done = set()          # вкладки, разобранные полностью в этом сеансе
        self.bg = {}                    # ключ -> снимок для фоновой полной проверки (после быстрого разбора)
        # для подписей на ячейках: что сейчас видно и совпадает ли с разобранным
        self.loc = None                 # где надпись «STASH» в кадре
        self.view_key, self.view_ok, self.cursor = None, False, None
        self.view_tab = None            # картинка подсвеченной закладки у последнего снимка
        self.cur = None                 # текущая вкладка: (ключ, раскладка) — для чтения подсказки
        self.hover_last = (None, 0.0)   # (ячейка, время) последнего прочтения — не читать одно и то же
        self.cursor_prev = None
        self.log, self.debug_dir = log, debug_dir
        self.open = False
        self.prev_sig, self.stable, self.last_snap_sig = None, 0, None
        self.q = queue.Queue()
        self.pending = {}            # ключ вкладки -> снимок, ещё не разобранный (берём последний)
        self.done_keys = {}          # ключ вкладки -> отпечаток последнего разобранного снимка
        self.alias = {}              # склеенный ключ -> ключ, под которым вкладка живёт теперь
        self.tabs = {}
        self.tab_no = {}             # ключ вкладки -> номер по порядку появления (для подписи)
        self.version = 0             # растёт при каждом изменении результата — окну есть что перерисовать
        self.labels = []             # [(ключ, уменьшенная картинка закладки)] — узнаём вкладку по похожести
        self.busy = ""
        self.hi_last = None             # панель последнего разбора в полном разрешении (окно выше 1009) — в отладку
        self.lock = threading.Lock()
        self.worker = threading.Thread(target=self._work, daemon=True)
        self.worker.start()

    # ---------- кадры ----------
    def feed(self, frame, cursor=None, full=None, k=1.0):
        """frame — кадр, приведённый к высоте 1009; full — исходный кадр (в k раз крупнее) — с него цифры."""
        loc = find_banner(frame, self.banner)
        self.cursor = cursor
        if loc is None:
            if self.open:
                self.log("STASH closed")
            self.open, self.prev_sig, self.stable, self.view_ok = False, None, 0, False
            return
        if not self.open:
            self.log(f"STASH open at banner {loc}")
        elif self.loc is not None and _far(loc, self.loc) and time.time() - getattr(self, "moved_log", 0) > 5:
            self.moved_log = time.time()
            self.log(f"STASH banner moved {tuple(self.loc)} -> {tuple(loc)} (labels hidden)")
        self.open, self.loc = True, loc
        panel = crop(frame, loc, PANEL_OFF)
        if panel.shape[0] < 100 or panel.shape[1] < 100:
            self.view_ok = False
            return
        if float(panel.mean()) < DIM_MEAN:
            self.view_ok = False
            return                                       # экран притемнён (меню / окно поверх игры)
        sig = signature(panel)
        over = self._over_cells(cursor, loc)
        # подписи верны, пока панель та же, что снята последней, и на том же месте (мышь над ячейками — там
        # подсказка игры, она меняет картинку, но не вкладку); иначе вкладку переключили или стопки поменялись — прячем
        snap_loc = getattr(self, "snap_loc", None)
        here = snap_loc is not None and not _far(loc, snap_loc)
        self.view_ok = here and changed_pixels(sig, self.last_snap_sig) <= NEW_PIX
        covered = set()
        if over and here and not self.view_ok:
            # под мышью подсказка игры меняет картинку — но вкладку могли и переключить (стрелками, колесом).
            # Прячем только подписи ячеек, чья картинка не как на снимке (их закрыла подсказка) — остальные стоят
            # на месте, без моргания (0.9.1). Подсвечена другая закладка или изменилось > COVER_ALL ячеек
            # (быстрая прокрутка колесом, закладку не видно) — прячем все.
            _, tab_now = tab_key(crop(frame, loc, TABBAR_OFF))
            with self.lock:
                covered, n = self._covered(sig)
            if tab_now is not None:
                self.view_ok = self._same_tab(tab_now, self.view_tab)
            else:
                self.view_ok = not n or len(covered) < COVER_ALL * n
        self.covered = covered if self.view_ok else set()
        if changed_pixels(sig, self.prev_sig) < STILL_PIX:
            self.stable += 1
        else:
            self.stable = 0
        self.prev_sig = sig
        if self.stable != STABLE_FRAMES:
            return
        if over:
            self.stable = 0          # мышь над ячейками — там подсказка, она закрывает ячейки и закладки:
            return                   # не снимаем, ждём, пока мышь уйдёт (подсказку читает hover)
        if changed_pixels(sig, self.last_snap_sig) <= NEW_PIX:
            if getattr(self, "snap_loc", None) is not None and _far(loc, self.snap_loc):
                with self.lock:                          # та же панель, устоялась на новом месте — подписи туда
                    self.snap_loc, self.view_ok = loc, True
            return                                       # та же картинка, что уже снята
        self.last_snap_sig = sig
        key, tab = tab_key(crop(frame, loc, TABBAR_OFF))
        if not key:
            # подсвеченной закладки не видно — экран притемнён (меню, окно поверх игры): такой кадр не считаем
            self.log("STASH skip: active tab not visible (screen dimmed or covered)")
            self.view_ok = False
            return
        lay = layout_sig(panel)
        key = self._known_tab(key, tab, lay)
        for _ in range(8):                    # вкладку склеили с другой записью — дальше она под тем ключом
            if key not in getattr(self, "alias", {}):
                break
            key = self.alias[key]
        snap = stashscan.snapshot_key(panel)
        with self.lock:
            self.view_key, self.view_ok, self.view_tab, self.snap_loc = key, True, tab, loc
            self.cur = (key, lay)            # и когда вкладка не менялась: подсказку читаем для неё, а не для прошлой
            if self.done_keys.get(key) == snap:
                return
            first = key not in self.pending
            hi = None
            if full is not None and k != 1.0:
                hi = crop(full, (round(loc[0] * k), round(loc[1] * k)), tuple(round(v * k) for v in PANEL_OFF)).copy()
            self.pending[key] = (panel.copy(), snap, time.time(), lay, hi, k)
        if first:
            self.q.put(key)
        self.log(f"STASH snap tab={key} snap={snap} queued={self.q.qsize()}")

    def _covered(self, sig):
        """Ячейки с подписями, где картинка не как на снимке (закрыла подсказка игры). -> ({(x, y)}, всего подписей)."""
        tab = self.tabs.get(self.view_key) if self.view_key else None
        snap = self.last_snap_sig
        if not tab or snap is None or snap.shape != sig.shape:
            return set(), 0
        out, n = set(), 0
        for it in tab["items"]:
            if it.get("carried"):
                continue
            n += 1
            x, y = int(it["x"]), int(it["y"])
            y0 = y + CELL - LABEL_STRIP                         # полоса внизу ячейки — там стоит подпись
            a, b = sig[y0:y + CELL, x:x + CELL], snap[y0:y + CELL, x:x + CELL]
            if a.size and np.count_nonzero(cv2.absdiff(a, b) > PIX_DIFF) > COVER_CELL * a.size:
                out.add((x, y))
        return out, n

    @staticmethod
    def _over_cells(cursor, loc):
        if cursor is None:
            return False
        px, py = cursor[0] - (loc[0] + PANEL_OFF[0]), cursor[1] - (loc[1] + PANEL_OFF[1])
        return 0 <= px < PANEL_OFF[2] and 0 <= py < PANEL_OFF[3]

    def overlay(self):
        """Для подписей поверх игры: None (прятать) или dict(loc, items, divine, doubt, busy, hover).
        loc — надпись «STASH» в кадре; x, y стопок — от левого верхнего угла панели ячеек (PANEL_OFF)."""
        with self.lock:
            key = self.view_key
            tab = self.tabs.get(key) if key else None
            loc = getattr(self, "snap_loc", None)       # координаты стопок — от места панели в момент снимка
            if not self.open or not self.view_ok or loc is None:
                return None
            busy = key in self.pending or self.busy == key
            if tab is None:
                return dict(loc=loc, items=[], divine=0.0, doubt=0.0, busy=True, hover=False)
            if tab.get("skip"):
                return None                              # вкладку не считаем — подписей нет
            items = [dict(i) for i in tab["items"] if not i.get("carried")]
        cov = getattr(self, "covered", set())
        for i in items:
            i["covered"] = (int(i["x"]), int(i["y"])) in cov       # под подсказкой игры — эту подпись не рисуем
        return dict(loc=loc, items=items, busy=busy, hover=False,
                    divine=sum(i["divine"] for i in items if not i.get("doubt")),
                    doubt=sum(i["divine"] for i in items if i.get("doubt")))

    @staticmethod
    def _tab_small(tab):
        return cv2.resize(cv2.cvtColor(tab, cv2.COLOR_BGR2GRAY), (96, 12), interpolation=cv2.INTER_AREA).astype(np.float32)

    def _same_tab(self, a, b):
        if a is None or b is None or abs(a.shape[1] - b.shape[1]) > 10:
            return False
        return float(np.abs(self._tab_small(a) - self._tab_small(b)).mean()) < 14

    def _known_tab(self, key, tab, lay):
        """Та же вкладка: похожая закладка (сдвиг на пиксель, подсветка не мешают) И та же раскладка панели.
        Похожие названия у разных вкладок (expedition / Essences) различаются раскладкой."""
        small = cv2.resize(cv2.cvtColor(tab, cv2.COLOR_BGR2GRAY), (96, 12), interpolation=cv2.INTER_AREA).astype(np.float32)
        best_key, best = None, 1e9
        for k, img, width, klay in self.labels:
            if abs(width - tab.shape[1]) > 10 or float((klay * lay).sum()) < LAYOUT_SAME:
                continue
            d = float(np.abs(img - small).mean())
            if d < best:
                best_key, best = k, d
        if best_key is not None and best < 14:
            return best_key
        while any(k == key for k, *_ in self.labels):       # тот же отпечаток закладки, но другая раскладка
            key += "x"
        self.labels.append((key, small, tab.shape[1], lay))
        self.log(f"STASH new tab {key} (width {tab.shape[1]})")
        return key

    # ---------- фоновый разбор ----------
    def _work(self):
        while True:
            try:
                key = self.q.get(timeout=0.5)
            except queue.Empty:
                self._background()                       # очередь пуста — полная проверка быстрых разборов
                continue
            with self.lock:
                item = self.pending.pop(key, None)
            if item is None:
                continue
            panel, snap, t_snap, lay, hi, k = item
            self.busy = key
            t0 = time.time()
            try:
                hits, mode = None, "full"
                slots = self.key_slots.get(key)
                if slots is None and self.maps:
                    slots = self.maps.get(lay)
                if slots == [] and not self._changed_outside(key, panel, []):
                    # вкладка без стопок валюты (вейстоуны, таблички, обычная вкладка): не считаем и не разбираем
                    # заново при каждом заходе — только если на ней что-то заметно поменялось
                    self.panels[key] = signature(panel)
                    self.result(key, snap, panel, [], time.time() - t0, "skip")
                    continue
                if slots:
                    # что-то изменилось вне ячеек карты (новая стопка на пустом месте? или просто оверлей Discord,
                    # анимация фона) — всё равно сразу показываем сверку по карте, а полный разбор — в фоне
                    outside = self._changed_outside(key, panel, slots)
                    hits = self.scanner.verify(panel, slots)
                    if hits is not None:
                        mode = "fast"
                        if outside:
                            self.full_done.discard(key)
                        if key not in self.full_done:
                            with self.lock:
                                self.bg[key] = (panel, snap, lay, hi, k)   # полный разбор в фоне
                    else:
                        self.log(f"STASH tab={key}: map does not fit — full scan")
                if hits is None:
                    hits = self.scanner.scan(panel)
                    self._remember(key, lay, hits)
                self.panels[key] = signature(panel)
                self._apply_learned(lay, hits, panel)
                self.digits(panel, hits, hi, k)
                self.hi_last = hi
                self.result(key, snap, panel, hits, time.time() - t0, mode)
            except Exception as e:
                import traceback
                self.log(f"STASH scan error tab={key}: {e}\n{traceback.format_exc()}")
            finally:
                self.busy = ""

    def _remember(self, key, lay, hits):
        # ни одной занятой ячейки — это не вкладка стопок (вейстоуны, таблички и т.п.): пустая карта = «не считаем»
        slots = [(h.x, h.y, h.name, h.margin) for h in hits] if any(h.occupied for h in hits) else []
        if not slots:
            self.log(f"STASH tab={key}: no stacks found — tab is not counted")
        self.key_slots[key] = slots
        self.full_done.add(key)
        if self.maps is not None:
            self.maps.put(lay, slots)

    def _background(self):
        """Быстрый разбор видит только ячейки карты. Раз за сеанс вкладку всё равно разбираем полностью (в фоне,
        когда нет срочного): вдруг предмет лежит там, где раньше не было и блёклого значка."""
        with self.lock:
            if not self.bg:
                return
            key, (panel, snap, lay, hi, k) = self.bg.popitem()
        if key in self.full_done:
            return
        self.busy = key
        t0 = time.time()
        try:
            hits = self.scanner.scan(panel)
            self._remember(key, lay, hits)
            with self.lock:
                fast = self.tabs.get(key)
                current = self.done_keys.get(key) == snap and key not in self.pending
            self._apply_learned(lay, hits, panel)
            self.digits(panel, hits, hi, k)
            got = sorted((h.name, h.qty) for h in hits if h.occupied)
            had = sorted((i["name"], i["qty"]) for i in (fast["items"] if fast else []) if not i.get("carried"))
            if got != had and current:
                self.log(f"STASH check tab={key}: full scan differs from fast — taking full")
                self.result(key, snap, panel, hits, time.time() - t0, "check")
            else:
                self.log(f"STASH check tab={key}: full scan agrees ({time.time() - t0:.1f}s)")
        except Exception as e:
            self.log(f"STASH check error tab={key}: {e}")
        self.busy = ""

    def _changed_outside(self, key, panel, slots):
        """Изменилось ли что-то вне ячеек карты (с прошлого разбора этой вкладки) — тогда нужен полный разбор."""
        prev = self.panels.get(key)
        if prev is None:
            return False
        sig = signature(panel)
        if prev.shape != sig.shape:
            return True
        diff = (cv2.absdiff(prev, sig) > PIX_DIFF).astype(np.uint8)
        s = self.scanner.size
        for x, y, *_ in slots:
            diff[max(0, y - 16):y + s + 6, max(0, x - 12):x + s + 6] = 0     # значок и цифры над ним
        n = int(diff.sum())
        if n > OUTSIDE_PIX:
            self.log(f"STASH tab={key}: {n} px changed outside known slots — full scan in background")
            return True
        return False

    def _grid_slot(self, key, px, py):
        s = self.scanner.size
        xs = sorted({x for x, *_ in self.key_slots.get(key, [])})
        ys = sorted({y for _x, y, *_ in self.key_slots.get(key, [])})
        gx = min(xs, key=lambda x: abs(x + s / 2 - px), default=None)
        gy = min(ys, key=lambda y: abs(y + s / 2 - py), default=None)
        x = gx if gx is not None and abs(gx + s / 2 - px) < s * 0.6 else int(px - s / 2)
        y = gy if gy is not None and abs(gy + s / 2 - py) < s * 0.6 else int(py - s / 2)
        return int(x), int(y)

    def _apply_learned(self, lay, hits, panel=None):
        """Ячейки, уже прочитанные по подсказке, — точно: название из памяти, а не по значку.
        На вкладке эссенций строка — один тип, столбец — тир: прочитанная стопка задаёт тип всей своей строки."""
        if not self.learned:
            return
        if panel is not None:
            # прочитанная ячейка, которую значок не узнал вовсе: стопка там лежит (синий фон) — добавляем её
            near = self.learned.NEAR
            for x, y, name in self.learned.slots(lay):
                if any(abs(h.x - x) <= near and abs(h.y - y) <= near for h in hits if h.occupied):
                    continue
                p = self.catalog.price(name)
                if not p or not self.scanner._occupied(panel, x, y):
                    continue
                hits[:] = [h for h in hits if not (abs(h.x - x) <= near and abs(h.y - y) <= near)]
                hits.append(stashscan.Hit(name, p.category, x, y, self.scanner.size, 1.0, True))
                self.log(f"STASH learned slot {x},{y}: not recognized by icon -> {name}")
        known = []
        for h in hits:
            if not h.occupied:
                continue
            name = self.learned.lookup(lay, h.x, h.y)
            if name and self.catalog.price(name):
                if name != h.name and h.margin >= DOUBT_MARGIN and h.category not in UNSURE_CATS:
                    continue     # значок узнан уверенно — запомненное (могло записаться с чужой подсказки) не перебивает
                if name != h.name:
                    self.log(f"STASH learned slot {h.x},{h.y}: {h.name} -> {name}")
                h.name, h.category, h.score = name, self.catalog.price(name).category, 1.0
                known.append(h)
        sc = self.scanner
        for k in known:
            m = getattr(sc, "ESS_RE", None) and sc.ESS_RE.match(k.name)
            if not m:
                continue
            base = m.group(2)
            kb = 0 if k.x < (sc.ESS_BLOCKS[0] + sc.ESS_BLOCKS[1]) / 2 else 1          # левый или правый блок
            bx = sc.ESS_BLOCKS[kb] * sc.size / 46.0
            for h in hits:
                if h is k or h.score >= 1.0 or abs(h.y - k.y) > 15:
                    continue
                hb = 0 if h.x < (sc.ESS_BLOCKS[0] + sc.ESS_BLOCKS[1]) / 2 else 1
                col = round((h.x - bx) / (50.7 * sc.size / 46.0))
                if hb != kb or not 0 <= col <= 3:
                    continue
                name = f"{sc.ESS_TIERS[col]}Essence of {base}"
                if self.catalog.price(name):
                    if name != h.name:
                        self.log(f"STASH row of learned {k.name}: {h.x},{h.y} {h.name} -> {name}")
                    h.name, h.category, h.score = name, "Essences", max(h.score, 0.99)

    # ---------- подсказка при наведении ----------
    def hover(self, frame, cursor, ocr, full=None, k=1.0):
        """Мышь стоит над стопкой текущей вкладки -> читаем подсказку (ocr(картинка) -> [строки]),
        исправляем стопку и запоминаем ячейку. Ничего не нажимаем — только смотрим на экран."""
        if not self.open or not self.cur or cursor is None:
            self.cursor_prev = cursor
            return
        still, self.cursor_prev = cursor == self.cursor_prev, cursor
        if not still:
            return
        loc = find_banner(frame, self.banner)
        if loc is None:
            return
        key, lay = self.cur
        px, py = cursor[0] - (loc[0] + PANEL_OFF[0]), cursor[1] - (loc[1] + PANEL_OFF[1])
        if not (0 <= px < PANEL_OFF[2] and 0 <= py < PANEL_OFF[3]):
            return
        with self.lock:
            tab = self.tabs.get(key)
            item = next((i for i in (tab["items"] if tab else [])
                         if i["x"] - 4 <= px <= i["x"] + 50 and i["y"] - 4 <= py <= i["y"] + 50), None)
        if tab is None or tab.get("skip"):
            return                                       # вкладку не считаем — и подсказку не читаем
        if item:
            sx, sy = item["x"], item["y"]
        else:
            # стопку не узнали по значку (её нет в таблице) — всё равно читаем подсказку; ячейку берём по сетке
            # вкладки (столбцы и строки других ячеек), иначе — квадрат вокруг курсора
            sx, sy = self._grid_slot(key, px, py)
        slot = (key, sx, sy)
        now = time.time()
        last_slot, last_t = self.hover_last[:2]
        fails = self.hover_last[2] if len(self.hover_last) > 2 and last_slot == slot else 0
        # прочитали — не перечитываем 8 с; не вышло (подсказка ещё не появилась, мигнула) — повтор через 0.6 с, до 6 раз
        wait = 8 if fails == 0 or fails >= HOVER_TRIES else 0.6
        if last_slot == slot and now - last_t < wait:
            return
        if last_slot != slot or (fails >= HOVER_TRIES and now - last_t >= 8):
            fails = 0
        if full is None or k == 1.0:
            full, k = frame, 1.0
        cx, cy = round(cursor[0] * k), round(cursor[1] * k)          # подсказку читаем с полного кадра — текст чётче
        h, w = full.shape[:2]
        region = full[max(0, cy - round(650 * k)):min(h, cy + round(150 * k)),
                      max(0, cx - round(250 * k)):min(w, cx + round(650 * k))]
        try:
            lines = ocr(region)
        except Exception as e:
            self.log(f"HOVER ocr error: {e}")
            return
        import hover as hv
        name, qty = hv.parse_tooltip(lines, [p.name for p in self.catalog.by_name.values()])
        self.hover_last = (slot, time.time(), 0 if (name and qty) else fails + 1)
        if not (name and qty) and fails + 1 == HOVER_TRIES and self.debug_dir:
            try:                                             # все попытки не удались — кадр подсказки для разбора
                os.makedirs(self.debug_dir, exist_ok=True)
                stashscan.imwrite(os.path.join(self.debug_dir, time.strftime("%Y%m%d-%H%M%S")
                                               + f"_hover_{sx}_{sy}.png"), region)
            except Exception:
                pass
        was = f"{item['qty']} x {item['name']}" if item else "not recognized"
        self.log(f"HOVER slot {sx},{sy} tab={key} try {fails + 1}: read {name!r} qty={qty} (was {was})"
                 + ("" if name else f" | lines: {' / '.join(lines[:8])[:200]}"))
        if not name:
            return
        if not qty:
            # без «Stack Size» — это не стопка: в валютной вкладке игра показывает подсказку и над пустой ячейкой
            # (какой предмет туда кладётся), а под мышью мог остаться хвост прошлой подсказки — не учим, не меняем
            self.log(f"HOVER slot {sx},{sy}: no stack size — ignored (empty slot or stale tooltip)")
            return
        if item and name != item["name"] and not item.get("doubt") and item.get("margin", 1.0) >= DOUBT_MARGIN \
                and not item.get("learned"):
            # значок узнан уверенно, а подсказка о другом — скорее всего, под мышью ещё подсказка соседней ячейки
            self.log(f"HOVER slot {sx},{sy}: tooltip says {name!r}, icon is {item['name']!r} — ignored")
            return
        p = self.catalog.price(name)
        if self.learned:
            self.learned.learn(lay, sx, sy, name)
        with self.lock:
            if item is None:
                item = dict(name=name, category=p.category if p else "", qty=1, qty_read=False, score=1.0, margin=1.0,
                            x=sx, y=sy, each=0.0, divine=0.0, priced=bool(p), doubt=False)
                tab["items"].append(item)
            item.update(name=name, category=p.category if p else item.get("category"), score=1.0, doubt=False,
                        learned=True, priced=bool(p), each=p.divine if p else 0.0)
            if qty:
                item.update(qty=qty, qty_read=True)
            item["divine"] = round(item["each"] * item["qty"], 5)
            tab["divine"] = sum(i["divine"] for i in tab["items"])
            tab["content"] = sorted((i["name"], i["qty"]) for i in tab["items"])
            self.version += 1

    def reprice(self):
        """Цены обновились (раз в час) — пересчитать уже разобранные вкладки, не разбирая их заново."""
        with self.lock:
            for tab in self.tabs.values():
                for it in tab["items"]:
                    p = self.catalog.price(it["name"])
                    it["each"] = p.divine if p else 0.0
                    it["priced"] = bool(p)
                    it["divine"] = round(it["each"] * it["qty"], 5)
                    if not it.get("learned") and it.get("score", 0) < 0.99:
                        it["doubt"] = bool(p) and it["divine"] >= DOUBT_DIV and (
                            it.get("margin", 1.0) < DOUBT_MARGIN or it.get("category") in UNSURE_CATS)
                tab["divine"] = sum(i["divine"] for i in tab["items"])
            self.version += 1

    def result(self, key, snap, panel, hits, sec, mode="full"):
        occ = [h for h in hits if h.occupied]
        rate = self.catalog.ex_per_div
        items, div = [], 0.0
        for h in sorted(occ, key=lambda h: (h.y // 25, h.x)):
            p = self.catalog.price(h.name)
            value = p.divine * h.qty if p else 0.0
            div += value
            doubt = bool(p) and value >= DOUBT_DIV and (h.margin < DOUBT_MARGIN or h.category in UNSURE_CATS)
            if h.score >= 0.99:
                doubt = False                                # ячейка (или её строка эссенций) узнана по подсказке
            items.append(dict(name=h.name, category=h.category, qty=h.qty, qty_read=h.qty_read, score=h.score,
                              margin=h.margin,
                              x=h.x, y=h.y, each=p.divine if p else 0.0, divine=round(value, 5), priced=bool(p),
                              doubt=doubt))
        cats = {}
        for h in occ:
            cats[h.category] = cats.get(h.category, 0) + 1
        name = max(cats, key=cats.get) if cats else "—"
        skip = not occ and self.key_slots.get(key) == []       # вкладка не считается (см. _remember)
        with self.lock:
            old = None if skip else self.tabs.get(key)
            if old:
                # на снимке не прочиталось ни одного (почти) числа, а на прошлом читались — кадр испорчен (журнал 28.12:
                # все 29 стопок валюты «1?», в т.ч. «1? x Divine Orb» вместо 87 — минус 130 div на графике): берём
                # прежние количества тех же стопок на тех же местах. Одиночное «1?» — норма (у стопки из 1 нет числа).
                unread = sum(not i["qty_read"] for i in items)
                old_unread = sum(not (i.get("qty_read") or i.get("qty_prev")) for i in old["items"])
                broken = len(items) >= 4 and unread >= len(items) * UNREAD_BROKEN and \
                    old_unread < len(old["items"]) * UNREAD_BROKEN
                if broken:
                    self.log(f"STASH tab {key}: {unread} of {len(items)} quantities not read — keeping previous ones")
                for it in items if broken else ():
                    if it["qty_read"]:
                        continue
                    prev = next((o for o in old["items"] if o["name"] == it["name"] and (o.get("qty_read") or o.get("qty_prev"))
                                 and abs(o["x"] - it["x"]) < 14 and abs(o["y"] - it["y"]) < 14), None)
                    if prev:
                        div += (prev["qty"] - it["qty"]) * it["each"]
                        it.update(qty=prev["qty"], divine=round(prev["qty"] * it["each"], 5), qty_prev=True)
                # ячейка прежней стопки: видна пустой — стопку потратили; не видна вовсе — закрыта (подсказка под
                # мышью, окно) — тогда берём прежнее значение этой стопки
                near = lambda a, b: abs(a["x"] - b.x) < 14 and abs(a["y"] - b.y) < 14
                cats_now = {i["category"] for i in items}
                for it in old["items"]:
                    if cats_now and it.get("category") not in cats_now:
                        continue                         # чужая категория — это была другая вкладка, не переносим
                    if any(abs(it["x"] - n["x"]) < 14 and abs(it["y"] - n["y"]) < 14 for n in items):
                        continue
                    if any(near(it, h) for h in hits):
                        if it["divine"] >= GONE_CONFIRM_DIV and not it.get("gone_once"):
                            carried = dict(it, carried=True, gone_once=True)   # ждём второй снимок
                            items.append(carried)
                            div += carried["divine"]
                            self.log(f"STASH tab {key}: {it['qty']} x {it['name']} slot looks empty — "
                                     f"waiting for the next snapshot")
                            continue
                        self.log(f"STASH tab {key}: {it['qty']} x {it['name']} gone (slot empty) — spent")
                        continue
                    carried = dict(it, carried=True)
                    items.append(carried)
                    div += carried["divine"]
                    self.log(f"STASH tab {key}: {it['qty']} x {it['name']} not visible — kept previous")
            content = sorted((i["name"], i["qty"]) for i in items)
            for other, tab in list(self.tabs.items()):     # та же вкладка под другим ключом — склеить
                if other == key or not content:
                    continue
                if tab.get("content") == content:
                    why = "the same content"
                elif same_stacks(items, tab["items"]):
                    why = "the same stacks in the same slots"   # числа другие — потратили/добавили (дубли 28.12)
                else:
                    continue
                del self.tabs[other]
                self.alias[other] = key
                self.alias.pop(key, None)
                if key not in self.tab_no and other in self.tab_no:
                    self.tab_no[key] = self.tab_no[other]      # номер в списке — прежний
                self.log(f"STASH tab {other} has {why} as {key} — merged")
            if not skip:
                self.tab_no.setdefault(key, len(self.tab_no) + 1)
            self.tabs[key] = dict(items=items, divine=div, time=time.time(), name=name, empty=len(hits) - len(occ),
                                  content=content, no=self.tab_no.get(key, 0), skip=skip)
            self.version += 1
            self.done_keys[key] = snap
        self.log(f"STASH scan tab={key} ({name}) {mode} {sec:.2f}s: {len(occ)} stacks, {len(hits) - len(occ)} empty, "
                 f"{div:.3f} div = {div * rate:.0f} ex")
        for it in items:
            self.log(f"  {it['x']:4d},{it['y']:4d} s={it['score']:.2f} m={it.get('margin', 1.0):.2f} {it['qty']:6d}{'' if it['qty_read'] else '?'} x "
                     f"{it['name']} = {it['divine'] * rate:.1f} ex" + ("" if it["priced"] else "  NO PRICE")
                     + ("  DOUBT" if it.get("doubt") else "") + ("  (prev)" if it.get("carried") else ""))
        if self.debug_dir:
            self._save_debug(key, snap, panel, items, hits)

    def _prices_image(self, panel, items):
        """Как подписи поверх игры (сами они в скриншоты не попадают): цена под стопкой, итог снизу.
        Белая — посчитана, оранжевая с «?» — «проверить» (не в итоге), красная рамка — нет цены."""
        import overlay
        rate = self.catalog.ex_per_div
        h, w = panel.shape[:2]
        img = cv2.copyMakeBorder(panel, 0, 28, 0, 0, cv2.BORDER_CONSTANT, value=(20, 24, 28))
        font = cv2.FONT_HERSHEY_SIMPLEX
        for it in items:
            x, y, s = it["x"], it["y"], 46
            if not it["priced"]:
                cv2.rectangle(img, (x, y), (x + s, y + s), (40, 40, 230), 1)
                continue
            text = overlay.short(it["divine"], rate) + ("?" if it.get("doubt") else "")
            if not text:
                continue
            color = (38, 167, 255) if it.get("doubt") else (245, 245, 245)
            cv2.rectangle(img, (x, y + s - 12), (x + s, y + s), (28, 24, 20), -1)
            (tw, _), _ = cv2.getTextSize(text, font, 0.32, 1)
            cv2.putText(img, text, (x + max(0, (s - tw) // 2), y + s - 3), font, 0.32, color, 1, cv2.LINE_AA)
        sure = sum(i["divine"] for i in items if not i.get("doubt"))
        doubt = sum(i["divine"] for i in items if i.get("doubt"))
        total = f"tab: {sure:.2f} div = {sure * rate:.0f} ex" + (f"   to check: {doubt:.2f} div" if doubt else "")
        cv2.putText(img, total, (8, h + 19), font, 0.5, (79, 213, 255), 1, cv2.LINE_AA)
        return img

    def _save_debug(self, key, snap, panel, items, hits):
        try:
            os.makedirs(self.debug_dir, exist_ok=True)
            base = os.path.join(self.debug_dir, time.strftime("%Y%m%d-%H%M%S") + f"_{key}")
            vis = panel.copy()
            for h in hits:
                color = (0, 200, 0) if h.occupied else (0, 140, 255)
                cv2.rectangle(vis, (h.x, h.y), (h.x + h.size, h.y + h.size), color, 1)
            stashscan.imwrite(base + ".png", panel)
            stashscan.imwrite(base + "_marked.png", vis)
            stashscan.imwrite(base + "_prices.png", self._prices_image(panel, items))
            if self.hi_last is not None:               # окно выше 1009: исходная панель — для разбора цифр
                stashscan.imwrite(base + "_full.png", self.hi_last)
            with open(base + ".json", "w", encoding="utf-8") as f:
                json.dump({"tab": key, "snap": snap, "items": items,
                           "all": [dict(name=h.name, x=h.x, y=h.y, score=h.score, occupied=h.occupied) for h in hits]},
                          f, ensure_ascii=False, indent=1)
            files = sorted(os.listdir(self.debug_dir))
            for old in files[:-DEBUG_KEEP]:
                os.remove(os.path.join(self.debug_dir, old))
        except OSError as e:
            self.log(f"STASH debug save failed: {e}")

    def total(self, doubtful=False):
        with self.lock:
            return sum(i["divine"] for t in self.tabs.values() for i in t["items"] if doubtful or not i.get("doubt"))
