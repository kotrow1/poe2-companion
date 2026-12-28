"""Оценка стэша по Ctrl+C: игрок наводит на стопку и жмёт Ctrl+C (сам), игра кладёт в буфер текст предмета —
мы берём из него название и количество и ищем цену на poe.ninja (в Divine Orb).
Без Windows, тестируется где угодно. Программа ничего не нажимает."""
import json
import os
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

NINJA = "https://poe.ninja/poe2/api"
CDN = "https://web.poecdn.com"            # картинки предметов (официальный CDN игры)
CATEGORIES = ("Currency", "Fragments", "Abyss", "Essences", "SoulCores", "Idols", "Runes", "Ritual",
              "Expedition", "Delirium", "Breach", "UncutGems", "LineageSupportGems", "Verisium")
UA = {"User-Agent": "poe2-companion"}
PRICE_TTL = 3600            # цены обновляем не чаще раза в час

STACK_RE = re.compile(r"^Stack Size:\s*([\d.,\s]+?)\s*/", re.M)
SEP = "--------"


def _get(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def leagues():
    """Текущие лиги экономики poe.ninja: [название]."""
    d = json.loads(_get(f"{NINJA}/data/index-state"))
    return [x["name"] for x in d.get("economyLeagues", [])]


def norm(name):
    return " ".join(name.lower().replace("’", "'").split())


@dataclass
class Price:
    name: str
    category: str
    divine: float
    id: str = ""
    icon: str = ""          # путь к картинке в кэше (для распознавания с экрана)
    change: float = None    # изменение цены за 7 дней, % (sparkline.totalChange poe.ninja)
    spark: list = None      # изменение по дням за неделю, % от начала недели (sparkline.data)
    volume: float = 0.0     # объём торгов за сутки, div
    details: str = ""       # detailsId — страница позиции на poe.ninja (история цены)


class Catalog:
    """Цены одной лиги по названию предмета; кэш — prices_<лига>.json в cache_dir."""

    def __init__(self, cache_dir, league="Standard", log=lambda *a: None):
        self.dir, self.league, self.log = cache_dir, league, log
        self.progress = ""          # для окна: что сейчас качается
        self.by_name, self.ex_per_div, self.updated = {}, 0.0, 0.0
        os.makedirs(cache_dir, exist_ok=True)

    def _file(self):
        return os.path.join(self.dir, "prices_" + re.sub(r"[^\w.-]+", "_", self.league) + ".json")

    def load(self, refresh=False):
        pf = self._file()
        fresh = os.path.isfile(pf) and time.time() - os.path.getmtime(pf) < PRICE_TTL
        if fresh and not refresh:
            try:                                       # кэш версий до 0.10.0 — без динамики цен: скачать заново
                with open(pf, encoding="utf-8") as f:
                    items = json.load(f).get("items") or [{}]
                fresh = "change" in items[0]
            except (OSError, ValueError):
                fresh = False
        if refresh or not fresh:
            try:
                self._download(pf)
            except Exception as e:                 # нет сети — работаем на прошлых ценах, если есть
                self.log(f"PRICES download failed: {e}")
                if not os.path.isfile(pf):
                    raise
        with open(pf, encoding="utf-8") as f:
            data = json.load(f)
        self.ex_per_div, self.updated = data.get("ex_per_div", 0.0), data.get("time", 0.0)
        fields = set(Price.__dataclass_fields__)
        self.by_name = {norm(p["name"]): Price(**{k: v for k, v in p.items() if k in fields}) for p in data["items"]}
        return self

    def refresh_from(self, other):
        """Подменить цены свежими (другой Catalog той же лиги) — одним присваиванием, без остановки разбора."""
        self.by_name, self.ex_per_div, self.updated = other.by_name, other.ex_per_div, other.updated

    def _download(self, pf):
        from concurrent.futures import ThreadPoolExecutor
        out, rate, need = [], 0.0, []
        q = urllib.parse.quote(self.league)
        self.log(f"PRICES download {self.league} ...")
        for i, cat in enumerate(CATEGORIES, 1):
            self.progress = f"prices {i}/{len(CATEGORIES)}"
            d = json.loads(_get(f"{NINJA}/economy/exchange/current/overview?league={q}&type={cat}"))
            # цены poe.ninja — в «основной» валюте лиги (обычно Divine, но бывает Chaos): переводим в Divine
            core = d.get("core", {})
            primary, rates = core.get("primary", "divine"), core.get("rates", {}) or {}
            lines = {l["id"]: l for l in d.get("lines", [])}
            pv = {k: l.get("primaryValue") or 0.0 for k, l in lines.items()}
            div_in_primary = 1.0 if primary == "divine" else (pv.get("divine") or
                                                              (1.0 / rates["divine"] if rates.get("divine") else 0.0))
            if not rate and div_in_primary and rates.get("exalted"):
                rate = rates["exalted"] * div_in_primary          # Exalted за 1 Divine
            for it in d.get("items", []):
                img = it.get("image") or ""
                url = img if img.startswith("http") else (CDN + img if img else "")
                icon = os.path.join(self.dir, "icons", f"{cat}__{it['id']}.png")   # формат внутри любой (png/webp)
                if url and not os.path.isfile(icon):
                    need.append((url, icon))
                value = pv.get(it["id"], 0.0) / div_in_primary if div_in_primary else 0.0
                ln = lines.get(it["id"], {})
                sp = ln.get("sparkline") or {}
                vol = (ln.get("volumePrimaryValue") or 0.0) / div_in_primary if div_in_primary else 0.0
                out.append(dict(name=it["name"], category=cat, divine=value, id=it["id"], icon=icon,
                                change=sp.get("totalChange"), spark=sp.get("data"), volume=round(vol, 4),
                                details=it.get("detailsId") or ""))
        os.makedirs(os.path.join(self.dir, "icons"), exist_ok=True)
        done, failed = [0], [0]

        def fetch(job):
            url, path = job
            try:
                data = _get(url)
                with open(path + ".part", "wb") as f:
                    f.write(data)
                os.replace(path + ".part", path)
            except Exception:
                failed[0] += 1
            done[0] += 1
            self.progress = f"icons {done[0]}/{len(need)}"
        if need:
            self.log(f"ICONS downloading {len(need)} ...")
            with ThreadPoolExecutor(8) as ex:              # параллельно: по одному — несколько минут
                list(ex.map(fetch, need))
            self.log(f"ICONS done: {len(need) - failed[0]} ok, {failed[0]} failed")
        for o in out:
            if not os.path.isfile(o["icon"]):
                o["icon"] = ""
        tmp = pf + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"league": self.league, "ex_per_div": rate, "time": time.time(), "items": out}, f,
                      ensure_ascii=False)
        os.replace(tmp, pf)
        self.progress = ""
        priced = sum(1 for o in out if o["divine"] > 0)
        self.log(f"PRICES {self.league}: {len(out)} items ({priced} with price), 1 div = {rate} ex")

    def price(self, name):
        return self.by_name.get(norm(name))


def parse_clipboard(text):
    """Текст Ctrl+C предмета -> (название, количество) или None, если это не предмет игры."""
    if not text or "Rarity:" not in text and "Item Class:" not in text:
        return None
    lines = [l.strip() for l in text.replace("\r", "").split("\n")]
    head = []
    for l in lines:
        if l.startswith(SEP):
            break
        if l and not l.startswith(("Item Class:", "Rarity:")):
            head.append(l)
    if not head:
        return None
    name = head[-1] if len(head) == 1 else head[0]       # у валюты одна строка-название
    m = STACK_RE.search(text)
    qty = int(re.sub(r"[^\d]", "", m.group(1))) if m else 1
    return name, qty


@dataclass
class Line:
    name: str
    qty: int
    price: Price = None

    @property
    def value(self):
        return self.price.divine * self.qty if self.price else 0.0


@dataclass
class Tally:
    """Список скопированных стопок. Каждое нажатие Ctrl+C — новая строка (две стопки по 10 — это 20);
    случайно скопировал дважды — «Отменить последнее»."""
    lines: list = field(default_factory=list)

    def add(self, name, qty, catalog):
        ln = Line(name, qty, catalog.price(name))
        self.lines.append(ln)
        return ln

    def undo(self):
        return self.lines.pop() if self.lines else None

    def totals(self):
        div = sum(l.value for l in self.lines)
        unknown = [l.name for l in self.lines if l.price is None]
        return div, unknown

    def grouped(self):
        """По названию: (название, всего штук, цена за штуку или None, сумма в div) — по убыванию суммы."""
        g = {}
        for l in self.lines:
            n, q, p, v = g.get(l.name, (l.name, 0, l.price, 0.0))
            g[l.name] = (n, q + l.qty, p, v + l.value)
        return sorted(g.values(), key=lambda x: -x[3])
