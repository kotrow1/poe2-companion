"""Вкладка «Экономика»: что дорожает и дешевеет на poe.ninja, динамика цены позиции (без Windows — тестируется).

Данные — те же, что видит сайт poe.ninja:
- общий список (Catalog, раз в час): у позиции `sparkline` — изменение цены в % по дням за неделю (последняя
  точка = изменение за 7 дней) и объём торгов за сутки (`volumePrimaryValue`, в основной валюте лиги);
- страница позиции `economy/exchange/current/details?league=&type=<категория>&id=<detailsId>`: цена и объём по
  дням с начала лиги в каждой валюте (`pairs`: divine / exalted / chaos). Кэш — prices/details/, на час."""
import json
import os
import re
import time
import urllib.parse
from datetime import datetime

import stash

DETAILS_TTL = 3600
MIN_VOLUME_DIV = 2.0        # по умолчанию: торгов меньше чем на 2 div за сутки — не показываем (шум)
TOP_N = 15
UNITS = ("divine", "exalted", "chaos")


def change(price, period="7d"):
    """Изменение цены в % за период по sparkline poe.ninja или None (нет данных)."""
    data = [x for x in (price.spark or []) if x is not None]
    if period == "7d":
        return price.change
    if len(data) < 2:
        return None
    a, b = 1 + data[-2] / 100, 1 + data[-1] / 100
    return (b / a - 1) * 100 if a > 0 else None


def group(p):
    """Категория для фильтра «Экономики». Берём категорию poe.ninja (= вкладка стэша в игре: все омены, в т.ч. от
    Бездны, лежат во вкладке Ritual), кроме саг Экспедиции (Medved/Olroth/Uhtred/Vorana) — poe.ninja кладёт их в Ritual."""
    if p.category == "Ritual" and p.name.endswith("'s Saga"):
        return "Expedition"
    return p.category


def movers(catalog, period="7d", category="", min_volume=MIN_VOLUME_DIV, mine=None, top=TOP_N):
    """-> (дорожает, дешевеет): [(Price, изменение %)] по убыванию силы изменения.
    mine — {название: штук} из стэша: если задано, только эти позиции (и без порога объёма)."""
    rows = []
    for p in catalog.by_name.values():
        if p.divine <= 0 or (category and group(p) != category):
            continue
        if mine is not None:
            if p.name not in mine:
                continue
        elif (p.volume or 0) < min_volume:
            continue
        ch = change(p, period)
        if ch is None:
            continue
        rows.append((p, ch))
    up = sorted((r for r in rows if r[1] > 0), key=lambda r: -r[1])[:top]
    down = sorted((r for r in rows if r[1] < 0), key=lambda r: r[1])[:top]
    return up, down


def mine_from_tabs(tabs):
    """{название: штук} по всем считаемым вкладкам наблюдателя."""
    out = {}
    for t in tabs.values():
        if t.get("skip"):
            continue
        for it in t["items"]:
            out[it["name"]] = out.get(it["name"], 0) + it["qty"]
    return out


def _ts(s):
    return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").timestamp()


def parse_details(data):
    """Ответ details -> {валюта: [(время, цена в этой валюте, объём)] по возрастанию времени}."""
    out = {}
    for pair in data.get("pairs", []):
        pts = sorted((_ts(h["timestamp"]), float(h["rate"]), float(h.get("volumePrimaryValue") or 0))
                     for h in pair.get("history", []) if h.get("timestamp") and h.get("rate") is not None)
        if pts:
            out[pair["id"]] = pts
    return out


def history(cache_dir, league, price, refresh=False):
    """История цены позиции по дням: {валюта: [(время, цена, объём)]}. Кэш на час; нет сети — прошлый кэш."""
    d = os.path.join(cache_dir, "details")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, re.sub(r"[^\w.-]+", "_", f"{league}__{price.category}__{price.details or price.id}")
                        + ".json")
    fresh = os.path.isfile(path) and time.time() - os.path.getmtime(path) < DETAILS_TTL
    if refresh or not fresh:
        q = urllib.parse.urlencode({"league": league, "type": price.category, "id": price.details or price.id})
        try:
            raw = stash._get(f"{stash.NINJA}/economy/exchange/current/details?{q}")
            json.loads(raw)                                  # не JSON — не сохраняем
            with open(path + ".part", "wb") as f:
                f.write(raw)
            os.replace(path + ".part", path)
        except Exception:
            if not os.path.isfile(path):
                raise
    with open(path, encoding="utf-8") as f:
        return parse_details(json.load(f))


def series(hist, unit, name=""):
    """Точки графика в выбранной валюте: [(время, цена, объём)]. Divine Orb в div — всегда 1 (пары divine у него
    нет); нет пары этой валюты — пусто."""
    if unit in hist:
        return hist[unit]
    if unit == "divine" and name == "Divine Orb":
        any_pair = next(iter(hist.values()), [])
        return [(t, 1.0, v) for t, _r, v in any_pair]
    return []


def summary(points, qty=0):
    """Цена в начале и в конце, изменение %, мин/макс; со стопкой — её стоимость тогда и сейчас."""
    if not points:
        return None
    first, last = points[0][1], points[-1][1]
    out = dict(first=first, last=last, change=(last / first - 1) * 100 if first else 0.0,
               low=min(p[1] for p in points), high=max(p[1] for p in points))
    if qty:
        out.update(qty=qty, was=first * qty, now=last * qty)
    return out
