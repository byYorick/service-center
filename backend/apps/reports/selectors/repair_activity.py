from collections import defaultdict
from datetime import timedelta
from itertools import groupby

from django.db.models import Count, Exists, OuterRef, Q, Sum
from django.utils import timezone

from apps.orders.models import (
    ClosureType,
    OrderPart,
    OrderStatus,
    OrderWork,
    RepairOrder,
    StatusChange,
)
from apps.orders.selectors import IN_PROGRESS_EXCLUDED_STATUSES
from apps.reports.selectors.common import as_aware_bounds, filter_created_at, qty
from apps.warehouse.models import MovementKind, StockMovement


def _stage_intervals(period):
    start, end = as_aware_bounds(period)
    end = min(end, timezone.now())
    orders = RepairOrder.objects.filter(
        Q(closed_at__isnull=True) | Q(closed_at__gte=start),
        accepted_at__lt=end,
    )
    changes = (
        StatusChange.objects.filter(order__in=orders, created_at__lt=end)
        .order_by("order_id", "created_at", "pk")
        .values_list(
            "order_id",
            "order__accepted_at",
            "order__closed_at",
            "from_status",
            "to_status",
            "created_at",
        )
    )
    totals = defaultdict(timedelta)
    counts = defaultdict(int)

    def account(state, begin, finish):
        duration = min(finish, end) - max(begin, start)
        if duration > timedelta() and state not in IN_PROGRESS_EXCLUDED_STATUSES:
            totals[state] += duration
            counts[state] += 1

    for _, history in groupby(changes.iterator(), key=lambda row: row[0]):
        rows = iter(history)
        _, accepted_at, closed_at, previous, state, cursor = next(rows)
        finish = min(closed_at or end, end)
        account(previous or OrderStatus.ACCEPTED, accepted_at, min(cursor, finish))
        for _, _, _, _, following, instant in rows:
            account(state, cursor, min(instant, finish))
            cursor, state = instant, following
        account(state, cursor, finish)
    return [
        {
            "status": state,
            "interval_count": counts[state],
            "seconds": round(totals[state].total_seconds()),
        }
        for state in OrderStatus.values
        if state in totals
    ]


def _workload(period):
    issued = filter_created_at(
        RepairOrder.objects.filter(status=OrderStatus.ISSUED, closure_type=ClosureType.REPAIR),
        period=period,
        field="closed_at",
    )
    active = RepairOrder.objects.exclude(status__in=IN_PROGRESS_EXCLUDED_STATUSES)
    result = {}
    for key, qs in (("issued", issued), ("active", active)):
        rows = qs.values("technician_id", "technician__full_name").annotate(total=Count("pk"))
        for row in rows:
            identity = row["technician_id"]
            result.setdefault(
                identity,
                {
                    "technician": identity,
                    "name": row["technician__full_name"] or "Без назначения",
                    "active": 0,
                    "issued": 0,
                },
            )[key] = row["total"]
    return sorted(result.values(), key=lambda row: (row["technician"] is None, row["name"]))


def _outcomes(period):
    issued = RepairOrder.objects.filter(status=OrderStatus.ISSUED, closure_type=ClosureType.REPAIR)
    closed = filter_created_at(
        RepairOrder.objects.filter(status=OrderStatus.ISSUED), period=period, field="closed_at"
    )
    previous = issued.filter(
        device_id=OuterRef("device_id"),
        closed_at__lt=OuterRef("accepted_at"),
        closed_at__gte=OuterRef("accepted_at") - timedelta(days=90),
    )
    closed_repairs = closed.filter(closure_type=ClosureType.REPAIR)
    return {
        **closed.aggregate(
            irreparable=Count("pk", filter=Q(closure_type=ClosureType.IRREPARABLE)),
            declined=Count("pk", filter=Q(closure_type=ClosureType.DECLINED)),
        ),
        "repeated_90d": closed_repairs.filter(Exists(previous)).count(),
    }


def _defect_reasons(period):
    defects = filter_created_at(
        StockMovement.objects.filter(
            kind=MovementKind.WRITE_OFF,
            document_ref__startswith="stockreservation:",
        ),
        period=period,
    )
    return [
        {"reason": row["comment"], "unit": row["lot__part__unit"], "quantity": qty(row["quantity"])}
        for row in defects.values("comment", "lot__part__unit")
        .annotate(
            quantity=-Sum("quantity"),
        )
        .order_by("comment", "lot__part__unit")
    ]


def _labor(period):
    works = filter_created_at(
        OrderWork.objects.filter(order__status=OrderStatus.ISSUED),
        period=period,
        field="order__closed_at",
    )
    return works.aggregate(
        labor_minutes=Sum("duration_minutes"),
        work_lines_with_duration=Count("duration_minutes"),
        work_lines_without_duration=Count("pk", filter=Q(duration_minutes__isnull=True)),
    )


def _alternatives(period):
    rows = filter_created_at(
        OrderPart.objects.filter(order__status=OrderStatus.ISSUED, alternative__isnull=False),
        period=period,
        field="order__closed_at",
    )
    return rows.aggregate(
        alternative_lines=Count("pk"), alternative_orders=Count("order", distinct=True)
    )


def repair_activity(period):
    return {
        **_outcomes(period),
        **_labor(period),
        **_alternatives(period),
        "stages": _stage_intervals(period),
        "workload": _workload(period),
        "defects": _defect_reasons(period),
    }
