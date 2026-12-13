from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Avg, Count, F, Max, Q, Sum
from django.utils import timezone

from apps.clients.models import Warehouse, WarehouseKind
from apps.orders.models import ClosureType, OrderPart, OrderStatus, RepairOrder
from apps.quality.models import ProtocolOutcome, TestProtocol
from apps.reports.selectors.common import ZERO_QTY, as_aware_bounds, filter_created_at, money
from apps.reports.selectors.financial import cash_report, gross_margin
from apps.reports.selectors.repair_activity import repair_activity
from apps.warehouse.models import MovementKind, StockMovement
from apps.warehouse.selectors import stock_by_part


def _repair_metrics(period):
    issued = filter_created_at(
        RepairOrder.objects.filter(status=OrderStatus.ISSUED, closure_type=ClosureType.REPAIR),
        period=period,
        field="closed_at",
    )
    summary = issued.aggregate(
        issued=Count("pk"),
        warranty=Count("pk", filter=Q(warranty_of__isnull=False)),
        duration=Avg(F("closed_at") - F("accepted_at")),
    )
    warranty_parts = OrderPart.objects.filter(
        order__in=issued.filter(warranty_of__isnull=False), is_consignment=False
    ).aggregate(cost=Sum(F("quantity") * F("unit_cost")))["cost"]
    protocols = filter_created_at(TestProtocol.objects.all(), period=period).aggregate(
        passed=Count("pk", filter=Q(outcome=ProtocolOutcome.PASS)),
        failed=Count("pk", filter=Q(outcome=ProtocolOutcome.FAIL)),
    )
    return {
        "issued": summary["issued"],
        "warranty": summary["warranty"],
        "average_seconds": round(summary["duration"].total_seconds()) if summary["duration"] else 0,
        "warranty_part_cost": money(warranty_parts),
        **protocols,
    }


CONSUMPTION = (
    MovementKind.ORDER_OUT,
    MovementKind.ORDER_RETURN,
    MovementKind.SALE_OUT,
    MovementKind.SALE_RETURN,
)


def _cost(queryset):
    return money(queryset.aggregate(total=Sum(F("quantity") * F("lot__unit_cost")))["total"])


def _turnover(movements, consumption, period):
    start, end = as_aware_bounds(period)
    average = (
        _cost(movements.filter(created_at__lt=start)) + _cost(movements.filter(created_at__lte=end))
    ) / 2
    consumed_cost = -_cost(consumption)
    return {
        "average_stock_cost": money(average),
        "consumed_stock_cost": consumed_cost,
        "stock_turnover": (consumed_cost / average).quantize(
            Decimal("0.001"), rounding=ROUND_HALF_UP
        )
        if average > 0
        else None,
    }


def _warehouse_metrics(period, *, start, stop):
    main = Warehouse.objects.filter(kind=WarehouseKind.SERVICE_MAIN, is_active=True).first()
    if main is None:
        return {
            "stock": [],
            "stock_rows": 0,
            "stale_parts": 0,
            "stock_turnover": None,
            "average_stock_cost": money(None),
            "consumed_stock_cost": money(None),
        }
    movements = StockMovement.objects.filter(warehouse=main, owner__isnull=True)
    in_period = filter_created_at(movements, period=period)
    consumption = in_period.filter(kind__in=CONSUMPTION)
    consumed = {
        row["lot__part_id"]: -row["quantity"]
        for row in consumption.values("lot__part_id").annotate(quantity=Sum("quantity"))
    }
    written_off = {
        row["lot__part_id"]: -row["quantity"]
        for row in in_period.filter(kind=MovementKind.WRITE_OFF)
        .values("lot__part_id")
        .annotate(quantity=Sum("quantity"))
    }
    last = {
        row["lot__part_id"]: row["last_movement"]
        for row in movements.values("lot__part_id").annotate(last_movement=Max("created_at"))
    }
    stock = [
        row
        for row in stock_by_part(warehouse=main, owner=None, include_unstocked_min=True)
        if row.quantity > 0
        or row.available_shortage
        or row.part.pk in consumed
        or row.part.pk in written_off
    ]
    stock.sort(key=lambda row: (not row.available_shortage, row.part.article))
    cutoff = timezone.now() - timedelta(days=90)
    return {
        "stock_rows": len(stock),
        "stale_parts": sum(row.quantity > 0 and last[row.part.pk] < cutoff for row in stock),
        **_turnover(movements, consumption, period),
        "stock": [
            {
                "article": row.part.article,
                "name": row.part.name,
                "unit": row.part.unit,
                "physical": row.quantity,
                "reserved": row.reserved_quantity,
                "available": row.available_quantity,
                "quarantine": row.quarantine_quantity,
                "issued": row.issued_quantity,
                "min_stock": row.min_stock,
                "net_consumption": consumed.get(row.part.pk, ZERO_QTY),
                "written_off": written_off.get(row.part.pk, ZERO_QTY),
                "last_movement": last.get(row.part.pk),
            }
            for row in stock[start:stop]
        ],
    }


def electronics_dashboard(*, period, start=0, stop=100):
    cash = cash_report(period=period)
    margin = gross_margin(period=period)
    return {
        "date_from": period.date_from,
        "date_to": period.date_to,
        "cash_revenue": cash.revenue,
        "cash_period_net": cash.balance,
        "document_revenue": margin.total_revenue,
        "document_cost": margin.total_cost,
        "gross_margin": margin.total_margin,
        "repairs": _repair_metrics(period),
        "activity": repair_activity(period),
        **_warehouse_metrics(period, start=start, stop=stop),
    }
