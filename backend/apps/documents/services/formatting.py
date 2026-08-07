"""Форматирование для печатных форм: деньги, даты, склонение единиц."""

from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

_ONES = (
    "",
    "один",
    "два",
    "три",
    "четыре",
    "пять",
    "шесть",
    "семь",
    "восемь",
    "девять",
)
_ONES_FEM = (
    "",
    "одна",
    "две",
    "три",
    "четыре",
    "пять",
    "шесть",
    "семь",
    "восемь",
    "девять",
)
_TEENS = (
    "десять",
    "одиннадцать",
    "двенадцать",
    "тринадцать",
    "четырнадцать",
    "пятнадцать",
    "шестнадцать",
    "семнадцать",
    "восемнадцать",
    "девятнадцать",
)
_TENS = (
    "",
    "",
    "двадцать",
    "тридцать",
    "сорок",
    "пятьдесят",
    "шестьдесят",
    "семьдесят",
    "восемьдесят",
    "девяносто",
)
_HUNDREDS = (
    "",
    "сто",
    "двести",
    "триста",
    "четыреста",
    "пятьсот",
    "шестьсот",
    "семьсот",
    "восемьсот",
    "девятьсот",
)

# (1, 2-4, 5+), род: True = женский для единиц тройки
_TRIPLETS: tuple[tuple[str, str, str, bool], ...] = (
    ("", "", "", False),  # единицы — род задаётся снаружи (рубль)
    ("тысяча", "тысячи", "тысяч", True),
    ("миллион", "миллиона", "миллионов", False),
    ("миллиард", "миллиарда", "миллиардов", False),
)

_RUBLE = ("рубль", "рубля", "рублей")
_KOPECK = ("копейка", "копейки", "копеек")

_UNIT_FORMS: dict[str, tuple[str, str, str]] = {
    "шт": ("штука", "штуки", "штук"),
    "шт.": ("штука", "штуки", "штук"),
    "кг": ("килограмм", "килограмма", "килограммов"),
    "г": ("грамм", "грамма", "граммов"),
    "м": ("метр", "метра", "метров"),
    "л": ("литр", "литра", "литров"),
    "компл": ("комплект", "комплекта", "комплектов"),
    "компл.": ("комплект", "комплекта", "комплектов"),
    "уп": ("упаковка", "упаковки", "упаковок"),
    "уп.": ("упаковка", "упаковки", "упаковок"),
}


def _as_decimal(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None:
        return Decimal("0")
    return Decimal(str(value))


def format_money(value: Any) -> str:
    """Деньги цифрами: всегда две знака после запятой, точка как в API."""
    amount = _as_decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{amount:.2f}"


def format_quantity(value: Any) -> str:
    qty = _as_decimal(value).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    text = f"{qty:.3f}".rstrip("0").rstrip(".")
    return text or "0"


def format_date(value: date | datetime | None) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.date()
    return value.strftime("%d.%m.%Y")


def format_datetime(value: datetime | None) -> str:
    if value is None:
        return ""
    return value.strftime("%d.%m.%Y %H:%M")


def plural_form(n: int, forms: tuple[str, str, str]) -> str:
    """Русское склонение: forms = (1, 2-4, 5+)."""
    n = abs(n) % 100
    if 11 <= n <= 19:
        return forms[2]
    rem = n % 10
    if rem == 1:
        return forms[0]
    if 2 <= rem <= 4:
        return forms[1]
    return forms[2]


def decline_unit(*, quantity: Any, unit: str) -> str:
    """«1 штука», «2 штуки», «5 шт» — для известных единиц; иначе qty + unit."""
    qty = _as_decimal(quantity)
    int_part = int(qty)
    unit_key = (unit or "").strip().lower()
    forms = _UNIT_FORMS.get(unit_key)
    qty_text = format_quantity(qty)
    if forms is None:
        return f"{qty_text} {unit}".strip()
    # Дробное количество — родительный мн. числа («1.5 штуки» → «штук»).
    if qty != qty.to_integral_value():
        return f"{qty_text} {forms[2]}"
    return f"{qty_text} {plural_form(int_part, forms)}"


def _triple_words(n: int, *, feminine: bool) -> str:
    """Число 0…999 прописью."""
    if n == 0:
        return ""
    hundreds, rem = divmod(n, 100)
    parts: list[str] = []
    if hundreds:
        parts.append(_HUNDREDS[hundreds])
    if rem >= 10 and rem <= 19:
        parts.append(_TEENS[rem - 10])
        return " ".join(parts)
    tens, ones = divmod(rem, 10)
    if tens:
        parts.append(_TENS[tens])
    if ones:
        parts.append(_ONES_FEM[ones] if feminine else _ONES[ones])
    return " ".join(parts)


def integer_to_words(n: int, *, feminine: bool = False) -> str:
    if n == 0:
        return "ноль"
    if n < 0:
        return "минус " + integer_to_words(-n, feminine=feminine)

    parts: list[str] = []
    triplet_index = 0
    while n > 0:
        n, rem = divmod(n, 1000)
        if rem:
            name1, name2, name5, fem = _TRIPLETS[triplet_index]
            # Для нулевой тройки (единицы) род задаёт вызывающий (рубль — м.р.).
            use_fem = fem if triplet_index > 0 else feminine
            words = _triple_words(rem, feminine=use_fem)
            if triplet_index == 0:
                parts.append(words)
            else:
                form = plural_form(rem, (name1, name2, name5))
                parts.append(f"{words} {form}".strip())
        triplet_index += 1
    return " ".join(reversed(parts)).strip()


def money_in_words(value: Any) -> str:
    """«одна тысяча двести рублей 50 копеек»."""
    amount = _as_decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    negative = amount < 0
    amount = abs(amount)
    rubles = int(amount)
    kopecks = int((amount - rubles) * 100)

    rub_words = integer_to_words(rubles, feminine=False)
    rub_unit = plural_form(rubles, _RUBLE)
    kop_unit = plural_form(kopecks, _KOPECK)
    text = f"{rub_words} {rub_unit} {kopecks:02d} {kop_unit}"
    if negative:
        text = "минус " + text
    return text
