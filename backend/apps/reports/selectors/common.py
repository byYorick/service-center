"""Общие типы и утилиты отчётов."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

_MONEY_QUANT = Decimal("0.01")
_QTY_QUANT = Decimal("0.001")
ZERO_MONEY = Decimal("0.00")
ZERO_QTY = Decimal("0.000")

# Отчёты с себестоимостью / маржой — только warehouse.view_cost (BR-39).
REPORTS_REQUIRING_VIEW_COST: frozenset[str] = frozenset(
    {
        "gross-margin",
        "stock-balances",
        "stale-lots",
        "purchase-expenses",
    }
)


@dataclass(frozen=True, slots=True)
class ReportPeriod:
    """Период отбора; границы включительно (date или datetime)."""

    date_from: date | datetime | None = None
    date_to: date | datetime | None = None


def money(value: Decimal | int | str | None) -> Decimal:
    if value is None:
        return ZERO_MONEY
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    return amount.quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)


def qty(value: Decimal | int | str | None) -> Decimal:
    if value is None:
        return ZERO_QTY
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    return amount.quantize(_QTY_QUANT, rounding=ROUND_HALF_UP)


def as_aware_bounds(period: ReportPeriod | None) -> tuple[datetime | None, datetime | None]:
    """Нормализует период к aware datetime (начало/конец календарного дня для date)."""
    if period is None:
        return None, None
    start = period.date_from
    end = period.date_to
    tz = timezone.get_current_timezone()

    if isinstance(start, date) and not isinstance(start, datetime):
        start = timezone.make_aware(datetime.combine(start, datetime.min.time()), tz)
    if isinstance(end, date) and not isinstance(end, datetime):
        end = timezone.make_aware(datetime.combine(end, datetime.max.time()), tz)
    return start, end


def filter_created_at(qs, *, period: ReportPeriod | None, field: str = "created_at"):
    start, end = as_aware_bounds(period)
    if start is not None:
        qs = qs.filter(**{f"{field}__gte": start})
    if end is not None:
        qs = qs.filter(**{f"{field}__lte": end})
    return qs


def date_bounds(period: ReportPeriod | None) -> tuple[date | None, date | None]:
    """Границы календарных дней в часовом поясе мастерской."""
    if period is None:
        return None, None
    start = period.date_from
    end = period.date_to
    if isinstance(start, datetime):
        start = timezone.localtime(start).date() if timezone.is_aware(start) else start.date()
    if isinstance(end, datetime):
        end = timezone.localtime(end).date() if timezone.is_aware(end) else end.date()
    return start, end


def filter_date_field(qs, *, period: ReportPeriod | None, field: str):
    """Фильтр по DateField: сравниваем с date-частью периода."""
    start, end = date_bounds(period)
    if start is not None:
        qs = qs.filter(**{f"{field}__gte": start})
    if end is not None:
        qs = qs.filter(**{f"{field}__lte": end})
    return qs


def report_requires_view_cost(name: str) -> bool:
    """BR-39: True, если отчёт отдаёт себестоимость / маржу / стоимость запаса."""
    return name in REPORTS_REQUIRING_VIEW_COST
