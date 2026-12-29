"""Снимки стэша на диске и история стоимости (без Windows — тестируется где угодно).

state_<лига>.json — разобранные вкладки наблюдателя: стопки, номер, отпечаток закладки и раскладки, карта ячеек,
отпечаток последнего снимка. После перезапуска все вкладки сразу в таблице, а открытую вкладку, если она не
изменилась, программа узнаёт и не разбирает заново.

history_<лига>.json — точки «время -> стоимость каждой вкладки (div, без «проверить»)» для графика и «плюс/минус
за период». Точка пишется, когда стоимость изменилась (новые стопки, цены poe.ninja), не чаще раза в HISTORY_MIN_SEC."""
import base64
import json
import os
import re
import time

import stashscan

import numpy as np

STATE_VERSION = 1
HISTORY_MIN_SEC = 120            # точки не чаще раза в 2 минуты
HISTORY_KEEP_DAYS = 90
HISTORY_EPS = 0.005              # изменение стоимости вкладки меньше 0.5% (и меньше 0.01 div) — не новая точка


def safe_name(league):
    return re.sub(r"[^0-9A-Za-z_-]+", "_", league or "league").strip("_") or "league"


def _arr(a):
    a = np.asarray(a, np.float32)
    return {"shape": list(a.shape), "b64": base64.b64encode(a.tobytes()).decode("ascii")}


def _unarr(d):
    return np.frombuffer(base64.b64decode(d["b64"]), np.float32).reshape(d["shape"]).copy()


def _write(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ---------- состояние вкладок ----------
def save_state(path, w):
    """Сохранить разобранные вкладки наблюдателя (stashwatch.Watcher)."""
    with w.lock:
        tabs = {k: dict(v, content=[list(c) for c in v.get("content", [])]) for k, v in w.tabs.items()}
        data = {
            "version": STATE_VERSION, "saved": time.time(), "scan_version": stashscan.SCAN_VERSION,
            "tabs": tabs,
            "tab_no": dict(w.tab_no),
            "done_keys": dict(w.done_keys),
            "alias": dict(getattr(w, "alias", {})),
            "key_slots": {k: [list(s) for s in v] for k, v in w.key_slots.items()},
            "labels": [{"key": k, "small": _arr(img), "width": int(width), "lay": _arr(lay)}
                       for k, img, width, lay in w.labels],
        }
    _write(path, data)


def load_state(path, w, log=print):
    """Вернуть сохранённые вкладки в наблюдатель. -> сколько вкладок загружено."""
    data = _read(path)
    if not data or data.get("version") != STATE_VERSION:
        return 0
    try:
        labels = [(d["key"], _unarr(d["small"]), int(d["width"]), _unarr(d["lay"])) for d in data.get("labels", [])]
        tabs = {}
        for k, v in data.get("tabs", {}).items():
            v["content"] = [tuple(c) for c in v.get("content", [])]
            v["restored"] = True                    # снято в прошлый запуск (ещё не видели в этом)
            tabs[k] = v
        with w.lock:
            w.tabs.update(tabs)
            w.tab_no.update({k: int(n) for k, n in data.get("tab_no", {}).items()})
            if data.get("scan_version") == stashscan.SCAN_VERSION:
                w.done_keys.update(data.get("done_keys", {}))
            else:                   # распознавание с тех пор улучшилось — открытую вкладку разобрать заново, не верить
                log("STASH saved tabs are from an older recognizer — they will be rescanned when opened")
            if hasattr(w, "alias"):
                w.alias.update(data.get("alias", {}))
            for k, slots in data.get("key_slots", {}).items():
                w.key_slots.setdefault(k, [tuple(s) for s in slots])
            known = {k for k, *_ in w.labels}
            w.labels.extend(lb for lb in labels if lb[0] not in known)
            w.version += 1
    except (KeyError, ValueError, TypeError) as e:
        log(f"STASH state {path}: unreadable ({e}) — ignored")
        return 0
    return len(tabs)


def clear_state(path):
    try:
        os.remove(path)
    except OSError:
        pass


# ---------- история стоимости ----------
def tab_values(tabs):
    """{ключ: стоимость вкладки в div без «проверить»} — вкладки, которые считаются."""
    return {k: round(sum(i["divine"] for i in t["items"] if not i.get("doubt")), 4)
            for k, t in tabs.items() if not t.get("skip")}


class History:
    def __init__(self, path):
        self.path = path
        data = _read(path) or {}
        self.points = [(float(p["t"]), {k: float(v) for k, v in p["v"].items()}) for p in data.get("points", [])
                       if "t" in p and "v" in p]
        self.points.sort(key=lambda p: p[0])

    def add(self, values, now=None):
        """Записать точку, если стоимость заметно изменилась. -> True, если записана."""
        now = time.time() if now is None else now
        if not values:
            return False
        if self.points:
            t_last, last = self.points[-1]
            if now - t_last < HISTORY_MIN_SEC:
                return False
            same = set(values) == set(last) and all(
                abs(values[k] - last[k]) <= max(0.01, HISTORY_EPS * abs(last[k])) for k in values)
            if same:
                return False
        self.points.append((now, dict(values)))
        cut = now - HISTORY_KEEP_DAYS * 86400
        self.points = [p for p in self.points if p[0] >= cut]
        self.save()
        return True

    def save(self):
        _write(self.path, {"points": [{"t": round(t, 1), "v": v} for t, v in self.points]})

    def series(self, since, keys_off=()):
        """[(время, сумма видимых вкладок)] с момента since; первая точка — значение на начало периода."""
        out, before = [], None
        for t, v in self.points:
            s = sum(x for k, x in v.items() if k not in keys_off)
            if t < since:
                before = (since, s)
            else:
                out.append((t, s))
        return ([before] if before else []) + out

    def buckets(self, since, until, step, keys_off=()):
        """Точки графика по часам/дням: [(конец интервала, стоимость на тот момент)] от since до until.
        Значение — последнее известное к концу интервала (стоимость держится до следующего изменения);
        интервалы до первой известной точки пропускаются. Последняя точка — until («сейчас»)."""
        pts = self.series(since, keys_off)
        out, i, cur = [], 0, None
        tt = since - since % step + step if step >= 3600 else since + step
        if step >= 86400:                                   # дни — по местной полуночи
            lt = time.localtime(since)
            tt = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, 0, 0, 0, 0, 0, -1))
        edges = []
        while tt < until:
            edges.append(tt)
            tt = tt + step if step < 86400 else time.mktime(
                (*time.localtime(tt)[:2], time.localtime(tt).tm_mday + 1, 0, 0, 0, 0, 0, -1))
        edges.append(until)
        if pts:                                             # начало линии — первая известная точка
            out.append(pts[0])
            cur, i = pts[0][1], 1
        for e in edges:
            if pts and e <= pts[0][0]:
                continue
            while i < len(pts) and pts[i][0] <= e:
                cur = pts[i][1]
                i += 1
            if cur is not None:
                out.append((e, cur))
        return out

    def change(self, since, keys_off=()):
        """За период: (плюс, минус, итог) в div. Плюс/минус — сумма приростов/убыли вкладок между соседними
        точками; вкладка, впервые появившаяся (её только что сняли), — не прибыль."""
        gain = loss = 0.0
        prev = None
        for t, v in self.points:
            if prev is not None and t >= since:
                for k, x in v.items():
                    if k in keys_off or k not in prev:
                        continue
                    d = x - prev[k]
                    if d > 0:
                        gain += d
                    else:
                        loss += d
            prev = v
        return gain, loss, gain + loss
