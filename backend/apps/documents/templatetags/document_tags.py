from __future__ import annotations

from datetime import date, datetime
from typing import Any

from django import template

from apps.documents.services.formatting import (
    decline_unit,
    format_date,
    format_datetime,
    format_money,
    format_quantity,
    money_in_words,
)

register = template.Library()


@register.filter(name="money")
def money_filter(value: Any) -> str:
    return format_money(value)


@register.filter(name="money_words")
def money_words_filter(value: Any) -> str:
    return money_in_words(value)


@register.filter(name="qty")
def qty_filter(value: Any) -> str:
    return format_quantity(value)


@register.filter(name="doc_date")
def doc_date_filter(value: date | datetime | None) -> str:
    return format_date(value)


@register.filter(name="doc_datetime")
def doc_datetime_filter(value: datetime | None) -> str:
    return format_datetime(value)


@register.simple_tag
def unit_label(quantity: Any, unit: str) -> str:
    return decline_unit(quantity=quantity, unit=unit)
