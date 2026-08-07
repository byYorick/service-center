"""Нормализация телефонных номеров к единому виду +7XXXXXXXXXX."""

from __future__ import annotations

import re

_DIGITS_RE = re.compile(r"\D+")


def normalize_phone(value: str) -> str:
    """
    Приводит телефон к виду +7XXXXXXXXXX.

    Пустая строка остаётся пустой. Российские номера из 10 цифр и с ведущей 8
    приводятся к +7. Уже нормализованные значения не меняются по смыслу.
    """
    raw = (value or "").strip()
    if not raw:
        return ""

    digits = _DIGITS_RE.sub("", raw)
    if not digits:
        return ""

    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits

    if len(digits) == 11 and digits.startswith("7"):
        return f"+{digits}"

    # Иностранный / нестандартный номер: сохраняем цифры с ведущим +.
    if raw.startswith("+"):
        return f"+{digits}"
    return digits
