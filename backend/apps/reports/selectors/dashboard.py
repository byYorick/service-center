"""Агрегат дашборда: одна структура для плиток главной."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from django.utils import timezone

from apps.finance.services import cash as cash_service
from apps.reports.selectors import operational, warehouse_reports
from apps.reports.selectors.common import ReportPeriod, as_aware_bounds, money


@dataclass(frozen=True, slots=True)
class DashboardTile:
    """Плитка главной: значение + путь фильтра для перехода (фронтенд)."""

    key: str
    title: str
    value: str
    href: str


@dataclass(frozen=True, slots=True)
class DashboardReport:
    tiles: tuple[DashboardTile, ...]
    orders_in_progress: int
    orders_ready: int
    orders_overdue: int
    revenue_today: Decimal
    loaners_on_hand: int
    below_min_stock: int


def dashboard(*, now=None) -> DashboardReport:
    """Один снимок для главной страницы (вместо десяти запросов)."""
    moment = now if now is not None else timezone.now()
    today = timezone.localdate(moment)
    period = ReportPeriod(date_from=today, date_to=today)
    start, end = as_aware_bounds(period)
    revenue_today = money(
        cash_service.revenue(period=cash_service.CashPeriod(start=start, end=end))
    )

    orders_in_progress = operational.count_orders_in_progress()
    orders_ready = operational.count_orders_ready()
    orders_overdue = operational.count_orders_overdue(now=moment)
    loaners = operational.count_loaners_on_hand()
    below_min = warehouse_reports.count_below_min_stock()

    tiles = (
        DashboardTile(
            key="orders_in_progress",
            title="Заказов в работе",
            value=str(orders_in_progress),
            href="/orders?status_group=open",
        ),
        DashboardTile(
            key="orders_ready",
            title="Готовы к выдаче",
            value=str(orders_ready),
            href="/orders?status=ready",
        ),
        DashboardTile(
            key="orders_overdue",
            title="Просрочено",
            value=str(orders_overdue),
            href="/orders?overdue=true",
        ),
        DashboardTile(
            key="revenue_today",
            title="Кассовая выручка сегодня",
            value=f"{revenue_today:.2f}",
            href=f"/reports/revenue?date_from={today}&date_to={today}",
        ),
        DashboardTile(
            key="loaners_on_hand",
            title="Подмен на руках",
            value=str(loaners),
            href="/loaners/on-hand",
        ),
        DashboardTile(
            key="below_min_stock",
            title="Ниже минимума",
            value=str(below_min),
            href="/reports/below-min-stock",
        ),
    )
    return DashboardReport(
        tiles=tiles,
        orders_in_progress=orders_in_progress,
        orders_ready=orders_ready,
        orders_overdue=orders_overdue,
        revenue_today=revenue_today,
        loaners_on_hand=loaners,
        below_min_stock=below_min,
    )
