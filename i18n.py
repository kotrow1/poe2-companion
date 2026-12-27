"""Язык интерфейса: русский (исходный текст в коде) и английский.

t("русский текст {x}", x=...) -> строка на текущем языке. Ключ — сам русский текст; перевод на
английский — в EN. Нет перевода — показывается русский (и тест tests/test_i18n.py это ловит).
"""
import ctypes
import locale

LANGS = {"ru": "Русский", "en": "English"}
LANG = "ru"


def set_lang(lang):
    global LANG
    LANG = lang if lang in LANGS else "ru"


def detect():
    """Язык Windows (или системы) при первом запуске: русский — ru, остальное — en."""
    try:
        return "ru" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x19 else "en"
    except Exception:
        pass
    try:
        return "ru" if (locale.getlocale()[0] or "").lower().startswith("ru") else "en"
    except Exception:
        return "ru"


def t(text, **kw):
    s = EN.get(text, text) if LANG == "en" else text
    return s.format(**kw) if kw else s


EN = {
    "Лог игры": "Game log",
    "Выбрать…": "Choose…",
    "не найден — укажи Client.txt в папке игры (logs)": "not found — choose Client.txt in the game's logs folder",
    "Показывать окно поверх игры": "Show the window above the game",
    "Закрепить окно (не двигать мышью)": "Lock the window (no dragging)",
    "Прозрачность": "Opacity",
    "Шрифт": "Font",
    "Закрыть": "Close",
    "Зелёная рамка — область, которую считает программа.": "The green frame is the area the program reads.",
    "Настройки": "Settings",
    "Обновить цены сейчас": "Refresh prices now",
    "Обновлять цены poe.ninja": "Refresh poe.ninja prices",
    "Открой окно «Стэш» и стэш в игре, потом нажми ещё раз.": "Open the Stash window and the stash in game, then press again.",
    "Оценка стэша по ценам poe.ninja": "Stash valuation with poe.ninja prices",
    "Панель стэша программа находит сама по надписи «STASH» (любое разрешение).": "The program finds the stash panel by its “STASH” title (any resolution).",
    "Показать найденную панель": "Show detected panel",
    "Проверять обновления программы": "Check for program updates",
    "Программа": "Program",
    "Скачиваю цены… итог пересчитается сам": "Downloading prices… totals will update",
    "Сначала открой окно «Стэш»": "Open the Stash window first",
    "Цены": "Prices",
    "Язык окна «Стэш» сменится после его повторного открытия": "The Stash window language changes after reopening it",
    "⚙ Настройки": "⚙ Settings",
    "15 минут": "15 minutes",
    "30 минут": "30 minutes",
    "1 час": "1 hour",
    "3 часа": "3 hours",
    "6 часов": "6 hours",
    "по {p}": "{p} each",
    "Выдели список наград один раз — дальше цены появятся справа от строк сами.": "Select the reward list once — prices will then appear to the right of the rows by themselves.",
    "Выделить панель наград": "Select reward panel",
    "Награды экспедиции": "Expedition rewards",
    "Обведи мышью список наград (строки с названиями). Esc — отмена": "Drag a box around the reward list (the rows with names). Esc to cancel",
    "Область выделена": "Area selected",
    "Область сброшена": "Area cleared",
    "Кампания пройдена — помощник по актам спрятан (новый персонаж — покажется сам)": "Campaign done — the act helper is hidden (shows again for a new character)",
    "Показать снова (кампания пройдена)": "Show again (campaign done)",
    "Показывать советы по зонам поверх игры (сам прячется после кампании)": "Show zone tips over the game (hides itself after the campaign)",
    "Помощник по актам": "Act helper",
    "Помощник по актам выключен": "Act helper is off",
    "Помощник по актам: лог игры не найден — укажи Client.txt в настройках": "Act helper: game log not found — choose Client.txt in Settings",
    "Укажи лог игры в настройках": "Choose the game log in Settings",
    "Язык": "Language",
    "Сбросить таймер": "Reset timer",
    "Журнал": "Log",
    "Показать в папке": "Show in folder",
    "Открой стэш в игре и переключай вкладки — каждая посчитается сама. Программа узнаёт стопки по значкам, читает количество и считает цену по poe.ninja. Итог по вкладкам и по всему стэшу — в окне «Стэш»; поиск, фильтр по сумме, «проверить» — где распознавание не уверено.": "Open your stash in game and switch tabs — each one is counted on its own. The program recognizes stacks by their icons, reads the quantity and prices them with poe.ninja. Per-tab and whole-stash totals are in the “Stash” window; search, a sum filter, and “check” where recognition is unsure.",
    "Поверх панели стэша у каждой стопки — её цена (дорогое в div, дешёвое в ex), итог — под панелью. Подписи прозрачны для мыши и прячутся, пока вкладка меняется.": "Each stack on the stash panel gets its price (expensive in div, cheap in ex), with the total under the panel. Labels let the mouse through and hide while the tab changes.",
    "Наведение мыши": "Mouse hover",
    "Наведи мышь на стопку — программа прочитает подсказку игры, исправит название и количество и запомнит ячейку (✓) — дальше эта вкладка считается точнее.": "Hover over a stack — the program reads the game tooltip, fixes the name and quantity and remembers the slot (✓), so the tab is counted more accurately from then on.",
    "Цены poe.ninja": "poe.ninja prices",
    "Цены своей лиги обновляются сами (по умолчанию раз в час, «Цены» в настройках), итоги пересчитываются без перезапуска. Вкладки без стопок (вейстоуны, таблички) не считаются.": "Prices for your league refresh on their own (hourly by default, “Prices” in settings) and totals update without a restart. Tabs without stacks (waystones, tablets) are not counted.",
    "Выдели список наград один раз («Награды экспедиции» в настройках) — справа от каждой строки появится цена, самая дорогая — зелёным.": "Select the reward list once (“Expedition rewards” in settings) — each row gets its price on the right, the most expensive in green.",
    "По логу игры показывает текущую зону: уровень области и твой, боссов, постоянные бонусы (очки умений, сопротивления, дух), что дальше, таймер актов и заметки. Клик по совету — зачеркнуть. После кампании прячется сам.": "From the game log it shows the current zone: area and character level, bosses, permanent rewards (skill points, resistances, spirit), what's next, an act timer and notes. Click a tip to strike it out. Hides itself after the campaign.",
    "Честная игра": "Fair play",
    "Программа только смотрит на экран и читает лог игры — ничего не нажимает и не кликает за тебя, не читает память игры и не меняет её файлы.": "The program only looks at the screen and reads the game log — it never presses keys or clicks for you, doesn't read game memory and doesn't change game files.",
    "Есть новая версия {v}": "New version {v} is available",
    "Не удалось проверить: {e}": "Check failed: {e}",
    "О программе": "About",
    "Обновления проверяются сами: при запуске и каждые 6 часов.": "Updates are checked automatically: at start and every 6 hours.",
    "Общие": "General",
    "Помощник по актам не запустился — пришли companion.log": "The act helper failed to start \u2014 send companion.log",
    "Проверить обновления": "Check for updates",
    "Проверяю…": "Checking\u2026",
    "Сообщить об ошибке": "Report a bug",
    "Установлена последняя версия ({v})": "You have the latest version ({v})",
    "Цены берутся с poe.ninja и обновляются сами, без перезапуска.": "Prices come from poe.ninja and refresh on their own, no restart needed.",
    "Что нового": "What's new",
    "Журнал пока пуст": "The log is empty so far",
    "Сохранить": "Save",
    "Версия {v} · Created by kotrow": "Version {v} · Created by kotrow",
    "Сейчас: {zone} · {who}": "Now: {zone} · {who}",
    "персонаж ещё не виден в логе": "character not seen in the log yet",
    "Заметка: {zone}": "Note: {zone}",
    "Укажи лог игры в окне программы": "Choose the game log in the program window",
    "Зайди в игру — зона появится здесь": "Enter the game — the zone will show here",
    "Акт {n}": "Act {n}",
    "область {n}": "area {n}",
    "ты {n}": "you {n}",
    "Босс: {name}": "Boss: {name}",
    "советы — черновик, сверяются с 1.0": "tips are a draft, being checked against 1.0",
    "Дальше: {name}": "Next: {name}",
    "акт {n}: {d}": "act {n}: {d}",
    "Установить версию {v}": "Install version {v}",
    "Обновлено до {v} — перезапусти программу": "Updated to {v} — restart the program",
    "Перекач на {n} ур. — опыт режется, иди дальше по сюжету": "Overlevelled by {n} — XP is reduced, move on with the story",
    "Недокач на {n} ур. — монстры опаснее, опыт режется; подкачайся": "Underlevelled by {n} — monsters are deadlier and XP is reduced; level up",
    "Ты ниже области на {n} ур. — будь осторожнее": "You are {n} levels below the area — be careful",
    "Стэш": "Stash",
    "Для лиги «{league}» на poe.ninja почти нет цен ({n}) — выбери другую лигу": "poe.ninja has almost no prices for “{league}” ({n}) — pick another league",
    "Открой стэш и переключай вкладки — каждая посчитается сама. Наведи мышь на стопку — программа прочитает подсказку, исправит стопку и запомнит ячейку (✓).": "Open your stash and switch tabs — each tab is counted automatically. Hover a stack — the program reads the tooltip, fixes the stack and remembers the slot (✓).",
    "запомнено ячеек: {n}": "slots learned: {n}",
    "Вкладки": "Tabs",
    "Поиск": "Search",
    "Сумма от, ex": "Total from, ex",
    "Учитывать «проверить»": "Include “check”",
    "Кол-во": "Qty",
    "Выбрано: {div} div  ({ex} ex)": "Selected: {div} div  ({ex} ex)",
    "Стопок: {n}": "Stacks: {n}",
    "«проверить» не в итоге: {div} div": "“check” not in total: {div} div",
    "Скачиваю значки предметов: {p} (только первый раз)": "Downloading item icons: {p} (first time only)",
    "Загружаю цены: {p}": "Loading prices: {p}",
    "Готовлю распознавание…": "Preparing recognition…",
    "Загружаю цены и значки…": "Loading prices and icons…",
    "Вкладка": "Tab",
    "Стопок": "Stacks",
    "Ошибка: {e}": "Error: {e}",
    "Стэш открыт": "Stash open",
    "Стэш закрыт": "Stash closed",
    "1 div = {ex} ex": "1 div = {ex} ex",
    "Сохранять снимки для отладки": "Save snapshots for debugging",
    "Значки не открылись — распознавать нечем. Пришли companion.log": "Icons failed to load — nothing to match against. Send companion.log",
    "цены от {hm}": "prices from {hm}",
    "Цены на ячейках": "Prices on slots",
    "Вкладка: {div} div": "Tab: {div} div",
    "⚠ проверить: {div} div": "⚠ to check: {div} div",
    "считаю…": "counting…",
    "Открой стэш в игре и переключай вкладки — каждая посчитается сама.": "Open your stash in game and switch tabs — each one is counted automatically.",
    "Сбросить": "Reset",
    "Папка отладки": "Debug folder",
    "разбираю вкладок: {n}": "scanning tabs: {n}",
    # стэш
    "Подсчёт стэша": "Stash value",
    "Прошлый итог {when}: {div} div": "Previous total {when}: {div} div",
    "Предмет": "Item",
    "Шт.": "Qty",
    "Цена, ex": "Each, ex",
    "Сумма, ex": "Total, ex",
    "Загружаю цены {league}…": "Loading {league} prices…",
    "Цены {league}: {n} предметов, обновлены в {when}; 1 div = {ex} ex": "{league} prices: {n} items, updated at {when}; 1 div = {ex} ex",
    "Итого: {div} div  ({ex} ex)": "Total: {div} div  ({ex} ex)",
    "Без цены: {names}": "No price: {names}",
    "Итог сохранён": "Total saved",
    "Лига": "League",
    "Обновить цены": "Refresh prices",
    "Ловить Ctrl+C": "Catch Ctrl+C",
    "Наведи на стопку в стэше и нажми Ctrl+C — она добавится сюда. Так по всем вкладкам.": "Hover a stack in your stash and press Ctrl+C — it's added here. Do this across your tabs.",
    "Отменить последнее": "Undo last",
    "Очистить": "Clear",
    "Сохранить итог": "Save total",
    "Добавлено: {qty} × {name}": "Added: {qty} × {name}",
    "Цены не загрузились: {e}": "Prices didn't load: {e}",
    "нет цены на poe.ninja": "no price on poe.ninja",
    # updater.py
    "выпусков не найдено (репозиторий закрыт или выпусков ещё нет)": "no releases found (private repository or no releases yet)",
    "GitHub временно ограничил запросы, попробуй позже": "GitHub is rate-limiting requests, try later",
    "GitHub ответил {code}": "GitHub responded {code}",
    "нет связи с GitHub ({e})": "can't reach GitHub ({e})",
    "непонятный ответ GitHub": "unexpected response from GitHub",
    "в выпуске нет тега или архива": "the release has no tag or archive",
    "скачанный архив повреждён": "the downloaded archive is damaged",
    "в архиве нет {files}": "the archive lacks {files}",
    "папка программы — клон git, обнови через git pull": "the program folder is a git clone, update with git pull",
    "архив выпуска слишком большой": "the release archive is too large",
    "в выпуске нет {name}": "the release has no {name}",
    "скачанный файл — не программа Windows": "the downloaded file is not a Windows program",
    "скачанный файл повреждён (не совпала контрольная сумма)": "the downloaded file is damaged (checksum mismatch)",
    "не удалось заменить программу: {e}": "couldn't replace the program: {e}",
}
