"""Язык интерфейса: перевод строк, множественные формы и запись чисел.

Русский - основной язык. Тексты в коде пишутся по-русски и оборачиваются в tr(), английский
перевод лежит в i18n_en.py, ключ - сам русский текст. Код так остаётся читаемым, а забытый
перевод ловит tests/test_i18n.py.

    tr("Сохранено")                          # просто строка
    tr("Скачано {done} из {total}", done=3, total=10)
    plural(n, "{n} забег|{n} забега|{n} забегов")   # в переводе две формы: "{n} run|{n} runs"

Строки, которые лежат в константах модулей (названия групп, серверов, дней), помечаются N_():
она ничего не делает, а tr() вызывается там, где строку показывают. Иначе перевод застынет
на языке, который был при импорте.

Игровые названия (персонажи, материалы, подземелья) не переводятся здесь: GameData берёт
нужный язык прямо из базы.
"""

from __future__ import annotations

from .i18n_en import EN_TEXTS

RU, EN = "ru", "en"
LANGUAGES = {RU: "Русский", EN: "English"}  # самоназвания: так язык подписан в переключателе

NBSP = "\u00a0"

_lang = RU


def set_language(lang: str) -> None:
    global _lang
    _lang = lang if lang in LANGUAGES else RU


def language() -> str:
    return _lang


def is_en() -> bool:
    return _lang == EN


def detect(ui_languages: list[str]) -> str:
    """Язык при первом запуске: русский, если система на русском, иначе английский.
    ui_languages - языки интерфейса системы по порядку (QLocale.system().uiLanguages())."""
    first = ui_languages[0].lower() if ui_languages else ""
    return RU if first.startswith("ru") else EN


def from_args(argv: list[str]) -> str:
    """--language=ru|en: так установщик передаёт язык, выбранный в нём. Пусто - не передан."""
    for arg in argv:
        if arg.startswith("--language="):
            lang = arg.split("=", 1)[1].lower()
            return lang if lang in LANGUAGES else ""
    return ""


def N_(text: str) -> str:
    """Пометка «переведи меня» для строк в константах. Переводит tr() в момент показа."""
    return text


def tr(text: str, **kwargs) -> str:
    if _lang == EN:
        text = EN_TEXTS.get(text, text)
    return text.format(**kwargs) if kwargs else text


def _plural_index(n: int) -> int:
    if _lang == EN:
        return 0 if n == 1 else 1
    if n % 10 == 1 and n % 100 != 11:
        return 0
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return 1
    return 2


def plural(n: int, forms: str, **kwargs) -> str:
    """forms - русские формы через «|»: для 1, 2 и 5 («{n} день|{n} дня|{n} дней»).
    {n} подставляется уже с разрядами, остальные поля - из kwargs."""
    variants = tr(forms).split("|")
    return variants[min(_plural_index(n), len(variants) - 1)].format(n=fmt_int(n), **kwargs)


# --- числа

def fmt_int(n: int) -> str:
    """12 345 по-русски (неразрывный пробел), 12,345 по-английски."""
    return f"{n:,}" if _lang == EN else f"{n:,}".replace(",", NBSP)


def fmt_short(n: int) -> str:
    """Компактная запись для маленьких плашек: 12 345, 420 тыс., 2,09 млн или 12,345, 420k, 2.09M."""
    if n >= 1_000_000:
        value = f"{n / 1_000_000:.2f}".rstrip("0").rstrip(".")
        return f"{value}M" if _lang == EN else value.replace(".", ",") + f"{NBSP}млн"
    if n >= 100_000:
        return f"{n // 1000}k" if _lang == EN else f"{n // 1000}{NBSP}тыс."
    return fmt_int(n)


def fmt_float(x: float, digits: int = 1) -> str:
    """Дробное число: 2,5 по-русски, 2.5 по-английски."""
    text = f"{x:.{digits}f}"
    return text if _lang == EN else text.replace(".", ",")
