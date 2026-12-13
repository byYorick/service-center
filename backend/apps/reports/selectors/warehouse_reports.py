"""Складские отчёты: остатки, минимумы, залежь, расход."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db.models import (
    DecimalField,
    ExpressionWrapper,
    F,
    Max,
    Q,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.reports.selectors.common import (
    ZERO_MONEY,
    ZERO_QTY,
    ReportPeriod,
    filter_created_at,
    money,
    qty,
)
from apps.warehouse.models import MovementKind, StockLot, StockMovement
from apps.warehouse.selectors import replenishment_warehouse, stock_by_part

if TYPE_CHECKING:
    from apps.clients.models import Warehouse

_MONEY = DecimalField(max_digits=12, decimal_places=2)
_QTY = DecimalField(max_digits=12, decimal_places=3)
_ZERO_M = Value(Decimal("0.00"), output_field=_MONEY)
_ZERO_Q = Value(Decimal("0.000"), output_field=_QTY)


@dataclass(frozen=True, slots=True)
class StockBalanceRow:
    warehouse_id: int
    warehouse_name: str
    warehouse_kind: str
    quantity: Decimal
    service_value: Decimal
    consignment_quantity: Decimal


@dataclass(frozen=True, slots=True)
class StockBalancesReport:
    rows: list[StockBalanceRow]
    service_value_total: Decimal
    consignment_quantity_total: Decimal


@dataclass(frozen=True, slots=True)
class BelowMinStockRow:
    part_id: int
    article: str
    name: str
    quantity: Decimal
    available_quantity: Decimal
    reserved_quantity: Decimal
    available_deficit: Decimal
    min_stock: Decimal
    deficit: Decimal


@dataclass(frozen=True, slots=True)
class StaleLotRow:
    lot_id: int
    part_id: int
    part_article: str
    part_name: str
    quantity: Decimal
    unit_cost: Decimal
    value: Decimal
    last_movement_at: datetime
    days_idle: int


@dataclass(frozen=True, slots=True)
class PartsConsumptionRow:
    part_id: int
    article: str
    name: str
    repair_qty: Decimal
    sale_qty: Decimal
    total_qty: Decimal


def stock_balances(*, warehouse: Warehouse | None = None) -> StockBalancesReport:
    """Остатки и стоимость по складам; давальческие отдельно, не в стоимости сервиса."""
    qs = StockMovement.objects.all()
    if warehouse is not None:
        qs = qs.filter(warehouse=warehouse)

    # Остаток сервиса (owner IS NULL) × unit_cost — агрегация в БД (AR-11).
    service_lots = (
        qs.filter(owner__isnull=True)
        .values("lot_id", "warehouse_id", "warehouse__name", "warehouse__kind", "lot__unit_cost")
        .annotate(balance=Coalesce(Sum("quantity"), _ZERO_Q))
        .filter(balance__gt=0)
    )
    service_by_wh: dict[int, dict] = {}
    for row in service_lots:
        wh_id = row["warehouse_id"]
        bucket = service_by_wh.setdefault(
            wh_id,
            {
                "name": row["warehouse__name"],
                "kind": row["warehouse__kind"],
                "quantity": ZERO_QTY,
                "value": ZERO_MONEY,
            },
        )
        bal = qty(row["balance"])
        bucket["quantity"] = qty(bucket["quantity"] + bal)
        bucket["value"] = money(bucket["value"] + bal * row["lot__unit_cost"])

    consignment_lots = (
        qs.filter(owner__isnull=False)
        .values("warehouse_id", "warehouse__name", "warehouse__kind")
        .annotate(balance=Coalesce(Sum("quantity"), _ZERO_Q))
        .filter(balance__gt=0)
    )
    consignment_by_wh: dict[int, dict] = {}
    for row in consignment_lots:
        wh_id = row["warehouse_id"]
        consignment_by_wh[wh_id] = {
            "name": row["warehouse__name"],
            "kind": row["warehouse__kind"],
            "quantity": qty(row["balance"]),
        }

    wh_ids = sorted(set(service_by_wh) | set(consignment_by_wh))
    rows: list[StockBalanceRow] = []
    service_value_total = ZERO_MONEY
    consignment_quantity_total = ZERO_QTY
    for wh_id in wh_ids:
        svc = service_by_wh.get(wh_id)
        cons = consignment_by_wh.get(wh_id)
        name = (svc or cons)["name"]
        kind = (svc or cons)["kind"]
        service_qty = svc["quantity"] if svc else ZERO_QTY
        service_val = svc["value"] if svc else ZERO_MONEY
        cons_qty = cons["quantity"] if cons else ZERO_QTY
        service_value_total = money(service_value_total + service_val)
        consignment_quantity_total = qty(consignment_quantity_total + cons_qty)
        rows.append(
            StockBalanceRow(
                warehouse_id=wh_id,
                warehouse_name=name,
                warehouse_kind=kind,
                quantity=service_qty,
                service_value=service_val,
                consignment_quantity=cons_qty,
            )
        )

    # Итоговая стоимость сервиса одним запросом (без давальческих, AR-11).
    movement_q = Q(movements__owner__isnull=True)
    if warehouse is not None:
        movement_q &= Q(movements__warehouse=warehouse)
    lot_ids = StockMovement.objects.filter(owner__isnull=True)
    if warehouse is not None:
        lot_ids = lot_ids.filter(warehouse=warehouse)
    per_lot = (
        StockLot.objects.filter(pk__in=lot_ids.values("lot_id").distinct())
        .annotate(balance=Coalesce(Sum("movements__quantity", filter=movement_q), _ZERO_Q))
        .filter(balance__gt=0)
        .annotate(
            line_value=ExpressionWrapper(
                F("balance") * F("unit_cost"),
                output_field=_MONEY,
            )
        )
        .aggregate(total=Coalesce(Sum("line_value"), _ZERO_M))
    )
    service_value_total = money(per_lot["total"])

    return StockBalancesReport(
        rows=rows,
        service_value_total=service_value_total,
        consignment_quantity_total=consignment_quantity_total,
    )


def below_min_stock(*, warehouse: Warehouse | None = None) -> list[BelowMinStockRow]:
    """Активная номенклатура со свободным собственным остатком ниже минимума."""
    warehouse = warehouse if warehouse is not None else replenishment_warehouse()
    if warehouse is None:
        return []
    return [
        BelowMinStockRow(
            part_id=row.part.pk,
            article=row.part.article,
            name=row.part.name,
            quantity=qty(row.quantity),
            min_stock=qty(row.min_stock),
            deficit=qty(max(ZERO_QTY, row.min_stock - row.quantity)),
            available_quantity=qty(row.available_quantity),
            reserved_quantity=qty(row.reserved_quantity),
            available_deficit=qty(row.available_shortage),
        )
        for row in sorted(
            stock_by_part(warehouse=warehouse, owner=None, only_below_available_min=True),
            key=lambda row: row.part.article,
        )
    ]


def count_below_min_stock(*, warehouse: Warehouse | None = None) -> int:
    return len(below_min_stock(warehouse=warehouse))


def stale_lots(
    *,
    days: int = 90,
    warehouse: Warehouse | None = None,
    now=None,
) -> list[StaleLotRow]:
    """Залежавшиеся партии сервиса: положительный остаток без движений дольше `days`."""
    moment = now if now is not None else timezone.now()
    cutoff = moment - timedelta(days=days)

    movement_filter = Q(movements__owner__isnull=True)
    if warehouse is not None:
        movement_filter &= Q(movements__warehouse=warehouse)

    qs = (
        StockLot.objects.annotate(
            balance=Coalesce(Sum("movements__quantity", filter=movement_filter), _ZERO_Q),
            last_movement_at=Max("movements__created_at", filter=movement_filter),
        )
        .filter(balance__gt=0, last_movement_at__lt=cutoff)
        .select_related("part")
        .order_by("last_movement_at", "id")
    )
    result: list[StaleLotRow] = []
    for lot in qs:
        bal = qty(lot.balance)
        result.append(
            StaleLotRow(
                lot_id=lot.pk,
                part_id=lot.part_id,
                part_article=lot.part.article,
                part_name=lot.part.name,
                quantity=bal,
                unit_cost=money(lot.unit_cost),
                value=money(bal * lot.unit_cost),
                last_movement_at=lot.last_movement_at,
                days_idle=(moment.date() - timezone.localtime(lot.last_movement_at).date()).days,
            )
        )
    return result


def parts_consumption(*, period: ReportPeriod | None = None) -> list[PartsConsumptionRow]:
    """Расход запчастей за период: ремонт (order_out) vs продажа (sale_out)."""
    qs = StockMovement.objects.filter(
        kind__in=(MovementKind.ORDER_OUT, MovementKind.SALE_OUT),
        owner__isnull=True,
    )
    qs = filter_created_at(qs, period=period)

    # quantity у расхода отрицательный — берём −Sum.
    rows = (
        qs.values("lot__part_id", "lot__part__article", "lot__part__name", "kind")
        .annotate(consumed=Coalesce(-Sum("quantity"), _ZERO_Q))
        .order_by("lot__part__article")
    )
    by_part: dict[int, dict] = {}
    for row in rows:
        part_id = row["lot__part_id"]
        bucket = by_part.setdefault(
            part_id,
            {
                "article": row["lot__part__article"],
                "name": row["lot__part__name"],
                "repair": ZERO_QTY,
                "sale": ZERO_QTY,
            },
        )
        amount = qty(row["consumed"])
        if row["kind"] == MovementKind.ORDER_OUT:
            bucket["repair"] = qty(bucket["repair"] + amount)
        else:
            bucket["sale"] = qty(bucket["sale"] + amount)

    return [
        PartsConsumptionRow(
            part_id=part_id,
            article=data["article"],
            name=data["name"],
            repair_qty=data["repair"],
            sale_qty=data["sale"],
            total_qty=qty(data["repair"] + data["sale"]),
        )
        for part_id, data in sorted(by_part.items(), key=lambda item: item[1]["article"])
    ]
