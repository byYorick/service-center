"""Операционные отчёты: заказы, сроки, мастера, подмены."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db.models import (
    Avg,
    Count,
    DecimalField,
    DurationField,
    ExpressionWrapper,
    F,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.loaners.models import LoanerIssue, LoanerResolution
from apps.orders.models import OrderPart, OrderStatus, OrderWork, RepairOrder
from apps.orders.selectors import IN_PROGRESS_EXCLUDED_STATUSES, orders_visible_to
from apps.reports.selectors.common import ZERO_MONEY, ReportPeriod, filter_created_at, money

if TYPE_CHECKING:
    from apps.accounts.models import User

_MONEY = DecimalField(max_digits=12, decimal_places=2)
_ZERO = Value(Decimal("0.00"), output_field=_MONEY)

# Статусы, после которых заказ считается закрытым для «в работе» / просрочки.
_CLOSED_STATUSES = IN_PROGRESS_EXCLUDED_STATUSES


@dataclass(frozen=True, slots=True)
class OrdersByStatusRow:
    status: str
    orders_count: int
    works_total: Decimal
    parts_total: Decimal
    amount_total: Decimal


@dataclass(frozen=True, slots=True)
class OverdueOrderRow:
    order_id: int
    number: str
    status: str
    client_id: int
    client_name: str
    technician_id: int | None
    promised_at: datetime
    days_overdue: int


@dataclass(frozen=True, slots=True)
class AvgRepairTimeRow:
    device_kind: str
    orders_count: int
    avg_days: Decimal


@dataclass(frozen=True, slots=True)
class TechnicianOutputRow:
    technician_id: int
    technician_name: str
    orders_count: int
    works_total: Decimal
    revenue_share: Decimal


@dataclass(frozen=True, slots=True)
class LoanerOnHandRow:
    issue_id: int
    item_id: int
    inventory_no: str
    client_id: int
    client_name: str
    order_id: int
    order_number: str
    issued_at: datetime
    due_date: date
    deposit_amount: Decimal
    overdue: bool


@dataclass(frozen=True, slots=True)
class LoanersOnHandReport:
    deposits_total: Decimal
    rows: list[LoanerOnHandRow]


def orders_by_status(*, period: ReportPeriod | None = None) -> list[OrdersByStatusRow]:
    """Заказы по статусам: количество и суммы работ/запчастей (агрегация в БД, AR-11)."""
    orders = RepairOrder.objects.all()
    if period is not None:
        orders = filter_created_at(orders, period=period, field="accepted_at")

    counts = {
        row["status"]: row["orders_count"]
        for row in orders.values("status").annotate(orders_count=Count("id"))
    }

    works_qs = OrderWork.objects.filter(order_id__in=orders.values("pk"))
    works_by_status = {
        row["order__status"]: money(row["works_total"])
        for row in works_qs.values("order__status").annotate(
            works_total=Coalesce(
                Sum(
                    ExpressionWrapper(
                        F("quantity") * F("price") - F("discount"),
                        output_field=_MONEY,
                    )
                ),
                _ZERO,
            )
        )
    }

    parts_qs = OrderPart.objects.filter(
        order_id__in=orders.values("pk"),
        is_consignment=False,
    )
    parts_by_status = {
        row["order__status"]: money(row["parts_total"])
        for row in parts_qs.values("order__status").annotate(
            parts_total=Coalesce(
                Sum(ExpressionWrapper(F("quantity") * F("price"), output_field=_MONEY)),
                _ZERO,
            )
        )
    }

    statuses = sorted(set(counts) | set(works_by_status) | set(parts_by_status))
    result: list[OrdersByStatusRow] = []
    for status in statuses:
        w = works_by_status.get(status, ZERO_MONEY)
        p = parts_by_status.get(status, ZERO_MONEY)
        result.append(
            OrdersByStatusRow(
                status=status,
                orders_count=int(counts.get(status, 0)),
                works_total=w,
                parts_total=p,
                amount_total=money(w + p),
            )
        )
    return result


def overdue_orders(
    *, now: datetime | None = None, user: User | None = None
) -> list[OverdueOrderRow]:
    """Просроченные: promised_at < сейчас, статус не закрыт."""
    moment = now if now is not None else timezone.now()
    orders = RepairOrder.objects.all() if user is None else orders_visible_to(user=user)
    qs = (
        orders.filter(promised_at__lt=moment)
        .exclude(status__in=_CLOSED_STATUSES)
        .select_related("client", "technician")
        .order_by("promised_at", "id")
    )
    rows: list[OverdueOrderRow] = []
    # Список идентификаторов уже отфильтрован в БД; дни просрочки — производное поле строки.
    for order in qs:
        delta = moment.date() - timezone.localtime(order.promised_at).date()
        rows.append(
            OverdueOrderRow(
                order_id=order.pk,
                number=order.number,
                status=order.status,
                client_id=order.client_id,
                client_name=order.client.name,
                technician_id=order.technician_id,
                promised_at=order.promised_at,
                days_overdue=max(delta.days, 0),
            )
        )
    return rows


def avg_repair_time(*, period: ReportPeriod | None = None) -> list[AvgRepairTimeRow]:
    """Средний срок ремонта (closed_at − accepted_at) по типам оборудования."""
    qs = RepairOrder.objects.filter(
        status=OrderStatus.ISSUED,
        closed_at__isnull=False,
    )
    if period is not None:
        qs = filter_created_at(qs, period=period, field="closed_at")

    duration = ExpressionWrapper(
        F("closed_at") - F("accepted_at"),
        output_field=DurationField(),
    )
    rows = (
        qs.annotate(duration=duration)
        .values("device__kind")
        .annotate(
            orders_count=Count("id"),
            avg_duration=Avg("duration"),
        )
        .order_by("device__kind")
    )
    result: list[AvgRepairTimeRow] = []
    day = timedelta(days=1)
    for row in rows:
        avg = row["avg_duration"]
        if avg is None:
            avg_days = ZERO_MONEY
        else:
            avg_days = money(Decimal(str(avg.total_seconds())) / Decimal(str(day.total_seconds())))
        result.append(
            AvgRepairTimeRow(
                device_kind=row["device__kind"] or "",
                orders_count=int(row["orders_count"]),
                avg_days=avg_days,
            )
        )
    return result


def technician_output(*, period: ReportPeriod | None = None) -> list[TechnicianOutputRow]:
    """Выработка мастеров: заказы, сумма работ, доля в выручке по работам."""
    # Период — по closed_at заказа (как финансовые отчёты по ремонтам, контракт 14).
    works = OrderWork.objects.filter(performer__isnull=False)
    if period is not None:
        works = works.filter(order__closed_at__isnull=False)
        works = filter_created_at(works, period=period, field="order__closed_at")

    line = ExpressionWrapper(
        F("quantity") * F("price") - F("discount"),
        output_field=_MONEY,
    )
    annotated = works.annotate(line_total=line)
    grand = annotated.aggregate(total=Coalesce(Sum("line_total"), _ZERO))["total"]
    grand_total = money(grand)

    rows = (
        annotated.values("performer_id", "performer__full_name", "performer__username")
        .annotate(
            orders_count=Count("order_id", distinct=True),
            works_total=Coalesce(Sum("line_total"), _ZERO),
        )
        .order_by("-works_total", "performer_id")
    )
    result: list[TechnicianOutputRow] = []
    for row in rows:
        works_total = money(row["works_total"])
        share = money(works_total / grand_total) if grand_total > ZERO_MONEY else ZERO_MONEY
        name = (row["performer__full_name"] or "").strip() or row["performer__username"]
        result.append(
            TechnicianOutputRow(
                technician_id=row["performer_id"],
                technician_name=name,
                orders_count=int(row["orders_count"]),
                works_total=works_total,
                revenue_share=share,
            )
        )
    return result


def loaners_on_hand(
    *,
    client_id: int | None = None,
    overdue_only: bool | None = None,
    today: date | None = None,
    user: User | None = None,
) -> LoanersOnHandReport:
    """Подмены на руках: единицы, клиенты, сроки, сумма залогов."""
    day = today if today is not None else timezone.localdate()
    qs = LoanerIssue.objects.filter(
        resolution=LoanerResolution.PENDING,
    ).select_related("item", "order__client")

    if user is not None:
        qs = qs.filter(order_id__in=orders_visible_to(user=user).values("pk"))
    if client_id is not None:
        qs = qs.filter(order__client_id=client_id)
    if overdue_only is True:
        qs = qs.filter(due_date__lt=day)
    elif overdue_only is False:
        qs = qs.filter(due_date__gte=day)

    deposits = qs.aggregate(
        total=Coalesce(Sum("deposit_amount"), _ZERO),
    )["total"]

    rows = [
        LoanerOnHandRow(
            issue_id=issue.pk,
            item_id=issue.item_id,
            inventory_no=issue.item.inventory_no,
            client_id=issue.order.client_id,
            client_name=issue.order.client.name,
            order_id=issue.order_id,
            order_number=issue.order.number,
            issued_at=issue.issued_at,
            due_date=issue.due_date,
            deposit_amount=money(issue.deposit_amount),
            overdue=issue.due_date < day,
        )
        for issue in qs.order_by("due_date", "id")
    ]
    return LoanersOnHandReport(deposits_total=money(deposits), rows=rows)


def count_orders_in_progress() -> int:
    return RepairOrder.objects.exclude(status__in=_CLOSED_STATUSES).count()


def count_orders_ready() -> int:
    return RepairOrder.objects.filter(status=OrderStatus.READY).count()


def count_orders_overdue(*, now=None) -> int:
    moment = now if now is not None else timezone.now()
    return (
        RepairOrder.objects.filter(promised_at__lt=moment)
        .exclude(status__in=_CLOSED_STATUSES)
        .count()
    )


def count_loaners_on_hand() -> int:
    return LoanerIssue.objects.filter(resolution=LoanerResolution.PENDING).count()
