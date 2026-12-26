from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db.models import Exists, F, OuterRef, Q, QuerySet, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from apps.clients.models import Warehouse, WarehouseKind
from apps.warehouse.component_selectors import search_components
from apps.warehouse.models import (
    LotSource,
    MovementKind,
    Part,
    StockLot,
    StockMovement,
    StorageLocation,
    StorageLocationKind,
)
from apps.warehouse.reservation_selectors import (
    QUANTITY,
    UNAVAILABLE_KINDS,
    active_reservations,
    reservation_total,
    reserved_per_lot,
)

if TYPE_CHECKING:
    from apps.clients.models import Client

_REPAIR_ORDER_REF = re.compile(r"^repairorder:\d+$")
_CLIENT_RETURN_REF = re.compile(r"^client_return:")

# owner=None в фильтрах означает «собственность сервиса» только если передан
# явно через match_service_owner / owner с флагом. Для «любой владелец» — omit.
OWNER_ANY: object = object()
_OWNER_ANY = OWNER_ANY


@dataclass(frozen=True, slots=True)
class PartStockRow:
    part: Part
    quantity: Decimal
    min_stock: Decimal
    available_quantity: Decimal
    reserved_quantity: Decimal
    issued_quantity: Decimal
    quarantine_quantity: Decimal
    consignment_quantity: Decimal
    unit_cost_avg: Decimal | None = None

    @property
    def available_shortage(self) -> Decimal:
        return max(Decimal("0"), self.min_stock - self.available_quantity)


@dataclass(frozen=True, slots=True)
class LotPlacement:
    warehouse_id: int
    warehouse_name: str
    owner_id: int | None
    owner_name: str | None
    quantity: Decimal


def search_parts(
    *,
    query: str = "",
    include_inactive: bool = False,
    category_id: int | None = None,
) -> QuerySet[Part]:
    """Поиск номенклатуры по артикулу и наименованию."""
    qs = Part.objects.select_related("category")
    if not include_inactive:
        qs = qs.filter(is_active=True)
    if category_id is not None:
        qs = qs.filter(category_id=category_id)

    term = (query or "").strip()
    if term:
        qs = search_components(qs, term)
    return qs.order_by("article")


def lot_balance(
    lot: StockLot,
    *,
    warehouse: Warehouse | None = None,
    owner: Client | None | object = _OWNER_ANY,
    location: StorageLocation | None = None,
    available_only: bool = False,
) -> Decimal:
    """
    Сумма движений по партии.

    Без warehouse/owner — полный остаток партии.
    owner=None (явно) — только собственность сервиса (owner IS NULL).
    """
    qs = StockMovement.objects.filter(lot=lot)
    if warehouse is not None:
        qs = qs.filter(warehouse=warehouse)
    if owner is not _OWNER_ANY:
        if owner is None:
            qs = qs.filter(owner__isnull=True)
        else:
            qs = qs.filter(owner=owner)
    if location is not None:
        qs = qs.filter(location=location)
    if available_only:
        qs = qs.exclude(location__kind__in=UNAVAILABLE_KINDS)
    total = qs.aggregate(total=Sum("quantity"))["total"]
    physical = total if total is not None else Decimal("0")
    if not available_only:
        return physical
    held = active_reservations(
        warehouse=warehouse,
        location=location,
        all_owners=owner is _OWNER_ANY,
        owner=None if owner is _OWNER_ANY else owner,
    ).filter(lot=lot)
    return physical - reservation_total(held)


def lot_placements(
    lot: StockLot,
    *,
    warehouse: Warehouse | None = None,
    owner: Client | None | object = _OWNER_ANY,
    only_positive: bool = True,
    location: StorageLocation | None = None,
    available_only: bool = False,
) -> list[LotPlacement]:
    """Размещение партии по складам и владельцам (агрегация движений)."""
    qs = StockMovement.objects.filter(lot=lot).select_related("warehouse", "owner")
    if warehouse is not None:
        qs = qs.filter(warehouse=warehouse)
    if owner is not _OWNER_ANY:
        if owner is None:
            qs = qs.filter(owner__isnull=True)
        else:
            qs = qs.filter(owner=owner)

    if location is not None:
        qs = qs.filter(location=location)

    if available_only:
        qs = qs.exclude(location__kind__in=UNAVAILABLE_KINDS)

    rows = (
        qs.values("warehouse_id", "warehouse__name", "owner_id", "owner__name")
        .annotate(quantity=Coalesce(Sum("quantity"), Value(Decimal("0"))))
        .order_by("warehouse__name", "owner_id")
    )
    held_by_placement = {}
    if available_only:
        held = active_reservations(
            warehouse=warehouse,
            location=location,
            all_owners=owner is _OWNER_ANY,
            owner=None if owner is _OWNER_ANY else owner,
        ).filter(lot=lot)
        held_by_placement = {
            (row["location__warehouse_id"], row["owner_id"]): row["total"]
            for row in held.values("location__warehouse_id", "owner_id").annotate(
                total=Sum("reserved")
            )
        }
    result: list[LotPlacement] = []
    for row in rows:
        qty = row["quantity"] - held_by_placement.get((row["warehouse_id"], row["owner_id"]), 0)
        if only_positive and qty <= Decimal("0"):
            continue
        if qty == Decimal("0"):
            continue
        result.append(
            LotPlacement(
                warehouse_id=row["warehouse_id"],
                warehouse_name=row["warehouse__name"],
                owner_id=row["owner_id"],
                owner_name=row["owner__name"],
                quantity=qty,
            )
        )
    return result


def filter_lots(
    *,
    part: Part | None = None,
    warehouse: Warehouse | None = None,
    owner: Client | None | object = _OWNER_ANY,
    condition: str | None = None,
    source: str | None = None,
    search: str = "",
    only_positive: bool = False,
    location: StorageLocation | None = None,
    available_only: bool = False,
) -> QuerySet[StockLot]:
    """Queryset партий с фильтрами для API списков."""
    qs = StockLot.objects.select_related("part").all()
    if part is not None:
        qs = qs.filter(part=part)
    if condition is not None:
        qs = qs.filter(condition=condition)
    if source is not None:
        qs = qs.filter(source=source)

    term = (search or "").strip()
    if term:
        qs = qs.filter(
            Q(barcode__icontains=term)
            | Q(part__article__icontains=term)
            | Q(part__name__icontains=term)
        )

    if (
        warehouse is not None
        or owner is not _OWNER_ANY
        or only_positive
        or location
        or available_only
    ):
        movement_qs = StockMovement.objects.all()
        if warehouse is not None:
            movement_qs = movement_qs.filter(warehouse=warehouse)
        if owner is not _OWNER_ANY:
            if owner is None:
                movement_qs = movement_qs.filter(owner__isnull=True)
            else:
                movement_qs = movement_qs.filter(owner=owner)

        if location is not None:
            movement_qs = movement_qs.filter(location=location)
        if available_only:
            movement_qs = movement_qs.exclude(location__kind__in=UNAVAILABLE_KINDS)

        if only_positive and available_only:
            sums = (
                movement_qs.filter(lot_id=OuterRef("pk"))
                .order_by()
                .values("lot_id")
                .annotate(balance=Sum("quantity"))
                .values("balance")
            )
            held = active_reservations(
                warehouse=warehouse,
                location=location,
                all_owners=owner is _OWNER_ANY,
                owner=None if owner is _OWNER_ANY else owner,
            )
            return qs.annotate(
                scoped_free=Subquery(sums, output_field=QUANTITY) - reserved_per_lot(held),
            ).filter(scoped_free__gt=0)
        if only_positive:
            lot_ids = (
                movement_qs.values("lot_id")
                .annotate(balance=Coalesce(Sum("quantity"), Value(Decimal("0"))))
                .filter(balance__gt=0)
                .values_list("lot_id", flat=True)
            )
        else:
            # Есть движения в срезе (партия с нулевым остатком сохраняется, BR-07).
            lot_ids = movement_qs.values_list("lot_id", flat=True).distinct()
        qs = qs.filter(pk__in=lot_ids)

    return qs


def replenishment_warehouse() -> Warehouse | None:
    return Warehouse.objects.filter(kind=WarehouseKind.SERVICE_MAIN, is_active=True).first()


def _stock_scope(
    *,
    warehouse: Warehouse | None = None,
    owner: Client | None | object = _OWNER_ANY,
    condition: str | None = None,
    category_id: int | None = None,
    search: str = "",
    location: StorageLocation | None = None,
    part_ids: list[int] | None = None,
) -> tuple[QuerySet[Part], QuerySet[StockMovement]]:
    catalog = Part.objects.all()
    term = search.strip()
    if term:
        catalog = search_components(catalog, term)
    if category_id is not None:
        catalog = catalog.filter(category_id=category_id)
    if part_ids is not None:
        catalog = catalog.filter(pk__in=part_ids)
    qs = StockMovement.objects.all()
    if warehouse is not None:
        qs = qs.filter(warehouse=warehouse)
    if owner is not _OWNER_ANY:
        if owner is None:
            qs = qs.filter(owner__isnull=True)
        else:
            qs = qs.filter(owner=owner)
    if location is not None:
        qs = qs.filter(location=location)
    if condition is not None:
        qs = qs.filter(lot__condition=condition)
    return catalog, qs


def stock_part_ids(**scope) -> QuerySet:
    catalog, movements = _stock_scope(**scope)
    # Для пагинации достаточно одного подходящего движения по каждой партии.
    lots = StockLot.objects.filter(
        Exists(movements.filter(lot_id=OuterRef("pk"))), part_id__in=catalog.values("pk")
    )
    return lots.values_list("part_id", flat=True).order_by("part_id").distinct()


def stock_by_part(
    *,
    warehouse: Warehouse | None = None,
    owner: Client | None | object = _OWNER_ANY,
    only_below_min: bool = False,
    only_below_available_min: bool = False,
    include_unstocked_min: bool = False,
    condition: str | None = None,
    category_id: int | None = None,
    search: str = "",
    with_cost_avg: bool = False,
    location: StorageLocation | None = None,
    part_ids: list[int] | None = None,
) -> list[PartStockRow]:
    """Остатки, свёрнутые по номенклатуре."""
    catalog, qs = _stock_scope(
        warehouse=warehouse,
        owner=owner,
        condition=condition,
        category_id=category_id,
        search=search,
        location=location,
        part_ids=part_ids,
    )
    qs = qs.filter(lot__part_id__in=catalog.values("pk"))
    rows = (
        qs.values("lot__part_id")
        .annotate(
            physical=Coalesce(Sum("quantity"), Value(Decimal("0"))),
            consignment=Sum("quantity", filter=Q(owner__isnull=False), default=Decimal("0")),
            issued=Sum("quantity", filter=Q(location__kind=StorageLocationKind.REPAIR), default=0),
            quarantine=Sum(
                "quantity", filter=Q(location__kind=StorageLocationKind.QUARANTINE), default=0
            ),
            available=Coalesce(
                Sum(
                    "quantity",
                    filter=(
                        Q(owner__isnull=True)
                        if owner is _OWNER_ANY or owner is None
                        else Q(owner=owner)
                    )
                    & ~Q(
                        location__kind__in=UNAVAILABLE_KINDS,
                    ),
                ),
                Value(Decimal("0")),
            ),
        )
        .order_by("lot__part_id")
    )
    movements = {row["lot__part_id"]: row for row in rows}
    scoped_parts = Q(pk__in=movements)
    if (
        (include_unstocked_min or only_below_available_min)
        and location is None
        and condition is None
    ):
        scoped_parts |= Q(is_active=True, min_stock__gt=0)
    parts = catalog.filter(scoped_parts).order_by("pk")
    holds = active_reservations(
        warehouse=warehouse,
        location=location,
        all_owners=owner is _OWNER_ANY,
        owner=None if owner is _OWNER_ANY else owner,
    ).filter(lot__part_id__in=movements)
    if condition is not None:
        holds = holds.filter(lot__condition=condition)
    holds_by_part = {
        row["lot__part_id"]: (row["held_quantity"], row["owned"])
        for row in holds.values("lot__part_id").annotate(
            held_quantity=Sum("reserved"),
            owned=Sum("reserved", filter=Q(owner__isnull=True), default=0),
        )
    }

    cost_avg_by_part: dict[int, Decimal] = {}
    if with_cost_avg:
        per_lot = (
            qs.values("lot_id", "lot__part_id", "lot__unit_cost")
            .annotate(balance=Coalesce(Sum("quantity"), Value(Decimal("0"))))
            .filter(balance__gt=0)
        )
        totals: dict[int, tuple[Decimal, Decimal]] = {}
        for row in per_lot:
            part_id = row["lot__part_id"]
            bal = row["balance"]
            cost = row["lot__unit_cost"]
            qty_sum, cost_sum = totals.get(part_id, (Decimal("0"), Decimal("0")))
            totals[part_id] = (qty_sum + bal, cost_sum + bal * cost)
        for part_id, (qty_sum, cost_sum) in totals.items():
            if qty_sum > 0:
                cost_avg_by_part[part_id] = (cost_sum / qty_sum).quantize(Decimal("0.01"))

    result: list[PartStockRow] = []
    zero = Decimal("0")
    for part in parts:
        row = movements.get(part.pk, {})
        qty = row.get("physical", zero)
        reserved, own_reserved = holds_by_part.get(part.pk, (zero, zero))
        held = reserved if owner is not _OWNER_ANY and owner is not None else own_reserved
        item = PartStockRow(
            part=part,
            quantity=qty,
            min_stock=part.min_stock,
            available_quantity=row.get("available", zero) - held,
            reserved_quantity=reserved,
            issued_quantity=row.get("issued", zero),
            quarantine_quantity=row.get("quarantine", zero),
            consignment_quantity=row.get("consignment", zero),
            unit_cost_avg=cost_avg_by_part.get(part.pk) if with_cost_avg else None,
        )
        if only_below_available_min and (not part.is_active or not item.available_shortage):
            continue
        if only_below_min and qty >= part.min_stock:
            continue
        result.append(item)
    return result


def stock_value(
    *,
    warehouse: Warehouse | None = None,
    location: StorageLocation | None = None,
) -> Decimal:
    """
    Стоимость запаса сервиса: сумма (остаток × unit_cost).
    Давальческие (owner IS NOT NULL) исключены (BR-12).
    """
    qs = StockMovement.objects.filter(owner__isnull=True)
    if warehouse is not None:
        qs = qs.filter(warehouse=warehouse)

    if location is not None:
        qs = qs.filter(location=location)

    # Сначала сворачиваем движения. Себестоимость читаем один раз на партию
    # с положительным остатком, без соединения всех движений с каталогом партий.
    unit_cost = StockLot.objects.filter(pk=OuterRef("lot_id")).order_by().values("unit_cost")
    per_lot = (
        qs.values("lot_id")
        .annotate(balance=Sum("quantity"))
        .filter(balance__gt=0)
        .annotate(cost=F("balance") * Subquery(unit_cost))
    )
    return per_lot.aggregate(total=Sum("cost", default=Decimal("0.00")))["total"]


def movement_history(
    *,
    lot: StockLot | None = None,
    part: Part | None = None,
    period: tuple[datetime, datetime] | None = None,
) -> QuerySet[StockMovement]:
    qs = StockMovement.objects.select_related(
        "lot",
        "lot__part",
        "warehouse",
        "location",
        "owner",
        "created_by",
    )
    if lot is not None:
        qs = qs.filter(lot=lot)
    if part is not None:
        qs = qs.filter(lot__part=part)
    if period is not None:
        start, end = period
        qs = qs.filter(created_at__gte=start, created_at__lte=end)
    return qs.order_by("created_at", "id")


@dataclass(frozen=True, slots=True)
class ClientStockRow:
    lot: StockLot
    warehouse_id: int
    warehouse_name: str
    warehouse_kind: str
    quantity: Decimal
    part_id: int
    part_article: str
    part_name: str


def client_stock(
    *,
    client: Client,
    warehouse: Warehouse | None = None,
) -> list[ClientStockRow]:
    """Остатки давальческих партий клиента по его складам и/или зоне сервиса."""
    qs = StockMovement.objects.filter(owner=client).select_related(
        "lot",
        "lot__part",
        "warehouse",
    )
    if warehouse is not None:
        qs = qs.filter(warehouse=warehouse)

    rows = (
        qs.values(
            "lot_id",
            "warehouse_id",
            "warehouse__name",
            "warehouse__kind",
            "lot__part_id",
            "lot__part__article",
            "lot__part__name",
        )
        .annotate(quantity=Coalesce(Sum("quantity"), Value(Decimal("0"))))
        .filter(quantity__gt=0)
        .order_by("warehouse__name", "lot__part__article", "lot_id")
    )
    lot_ids = [row["lot_id"] for row in rows]
    lots = {lot.pk: lot for lot in StockLot.objects.filter(pk__in=lot_ids).select_related("part")}
    result: list[ClientStockRow] = []
    for row in rows:
        lot = lots[row["lot_id"]]
        result.append(
            ClientStockRow(
                lot=lot,
                warehouse_id=row["warehouse_id"],
                warehouse_name=row["warehouse__name"],
                warehouse_kind=row["warehouse__kind"],
                quantity=row["quantity"],
                part_id=row["lot__part_id"],
                part_article=row["lot__part__article"],
                part_name=row["lot__part__name"],
            )
        )
    return result


def client_movements(
    *,
    client: Client,
    period: tuple[datetime, datetime] | None = None,
    warehouse: Warehouse | None = None,
) -> QuerySet[StockMovement]:
    """Движения по владельцу-клиенту за период (для сверки и отчёта)."""
    qs = movement_history(period=period).filter(owner=client)
    if warehouse is not None:
        qs = qs.filter(warehouse=warehouse)
    return qs


def lot_is_sellable(*, lot: StockLot) -> bool:
    return lot.source != LotSource.CLIENT and lot_balance(lot, owner=None, available_only=True) > 0


@dataclass(frozen=True, slots=True)
class ReconciliationRow:
    lot: StockLot
    owner_id: int | None
    expected_quantity: Decimal
    part_article: str
    part_name: str


def client_reconciliation_rows(*, warehouse: Warehouse) -> list[ReconciliationRow]:
    """
    Данные для акта сверки по складу клиента: учётные остатки по партиям.
    Инвентаризация заполняет actual отдельно (inventory.set_item).
    """
    from apps.clients.models import WarehouseKind
    from apps.common.exceptions import BusinessRuleViolation

    if warehouse.kind != WarehouseKind.CLIENT:
        raise BusinessRuleViolation(
            "Сверка доступна только для склада клиента",
            code="not_client_warehouse",
            rule="",
            fields={"warehouse": ["Выберите склад клиента"]},
        )

    qs = StockMovement.objects.filter(warehouse=warehouse, owner=warehouse.client)
    rows = (
        qs.values("lot_id", "owner_id", "lot__part__article", "lot__part__name")
        .annotate(quantity=Coalesce(Sum("quantity"), Value(Decimal("0"))))
        .filter(quantity__gt=0)
        .order_by("lot__part__article", "lot_id")
    )
    lot_ids = [row["lot_id"] for row in rows]
    lots = StockLot.objects.filter(pk__in=lot_ids).select_related("part")
    lots_map = {lot.pk: lot for lot in lots}
    return [
        ReconciliationRow(
            lot=lots_map[row["lot_id"]],
            owner_id=row["owner_id"],
            expected_quantity=row["quantity"],
            part_article=row["lot__part__article"],
            part_name=row["lot__part__name"],
        )
        for row in rows
    ]


@dataclass(frozen=True, slots=True)
class ClientConsignmentLine:
    lot: int
    part: int
    part_article: str
    part_name: str
    opening: Decimal
    receipts: Decimal
    taken_for_repair: Decimal
    issued_to_orders: Decimal
    returned: Decimal
    closing: Decimal


@dataclass(frozen=True, slots=True)
class ClientConsignmentReport:
    client: int
    period_from: datetime | None
    period_to: datetime | None
    opening_balance: Decimal
    receipts: Decimal
    taken_for_repair: Decimal
    issued_to_orders: Decimal
    returned: Decimal
    closing_balance: Decimal
    movements_sum: Decimal
    lines: list[ClientConsignmentLine]


def _qty3(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.001"))


def client_consignment_report(
    *,
    client: Client,
    period: tuple[datetime | None, datetime | None] = (None, None),
    warehouse: Warehouse | None = None,
) -> ClientConsignmentReport:
    """
    Отчёт об использовании давальческих за период.
    movements_sum сходится с изменением остатка (opening + sum == closing).
    """
    date_from, date_to = period
    qs = StockMovement.objects.filter(owner=client).select_related("lot__part")
    if warehouse is not None:
        qs = qs.filter(warehouse=warehouse)

    opening = Decimal("0")
    if date_from is not None:
        opening = qs.filter(created_at__lt=date_from).aggregate(
            total=Coalesce(Sum("quantity"), Value(Decimal("0")))
        )["total"]

    period_qs = qs
    if date_from is not None:
        period_qs = period_qs.filter(created_at__gte=date_from)
    if date_to is not None:
        period_qs = period_qs.filter(created_at__lte=date_to)

    movements = list(period_qs.order_by("created_at", "id"))
    movements_sum = sum((m.quantity for m in movements), Decimal("0"))

    receipts = Decimal("0")
    taken = Decimal("0")
    issued = Decimal("0")
    returned = Decimal("0")
    per_lot: dict[int, dict[str, Decimal | int | str]] = {}

    def _bucket(lot_id: int, *, part_id: int, article: str, name: str) -> dict:
        if lot_id not in per_lot:
            per_lot[lot_id] = {
                "part": part_id,
                "part_article": article,
                "part_name": name,
                "opening": Decimal("0"),
                "receipts": Decimal("0"),
                "taken_for_repair": Decimal("0"),
                "issued_to_orders": Decimal("0"),
                "returned": Decimal("0"),
                "period_sum": Decimal("0"),
            }
        return per_lot[lot_id]

    if date_from is not None:
        opening_rows = (
            qs.filter(created_at__lt=date_from)
            .values(
                "lot_id",
                "lot__part_id",
                "lot__part__article",
                "lot__part__name",
            )
            .annotate(quantity=Coalesce(Sum("quantity"), Value(Decimal("0"))))
        )
        for row in opening_rows:
            b = _bucket(
                row["lot_id"],
                part_id=row["lot__part_id"],
                article=row["lot__part__article"],
                name=row["lot__part__name"],
            )
            b["opening"] = row["quantity"]

    for m in movements:
        b = _bucket(
            m.lot_id,
            part_id=m.lot.part_id,
            article=m.lot.part.article,
            name=m.lot.part.name,
        )
        b["period_sum"] = Decimal(str(b["period_sum"])) + m.quantity
        ref = m.document_ref or ""
        if m.kind == MovementKind.CLIENT_IN:
            receipts += m.quantity
            b["receipts"] = Decimal(str(b["receipts"])) + m.quantity
        elif m.kind == MovementKind.TRANSFER_OUT and _REPAIR_ORDER_REF.match(ref):
            taken += abs(m.quantity)
            b["taken_for_repair"] = Decimal(str(b["taken_for_repair"])) + abs(m.quantity)
        elif m.kind == MovementKind.ORDER_OUT:
            qty = abs(m.quantity)
            issued += qty
            b["issued_to_orders"] = Decimal(str(b["issued_to_orders"])) + qty
        elif m.kind == MovementKind.TRANSFER_IN and _CLIENT_RETURN_REF.match(ref):
            returned += m.quantity
            b["returned"] = Decimal(str(b["returned"])) + m.quantity
        elif m.kind == MovementKind.CLIENT_OUT and _CLIENT_RETURN_REF.match(ref):
            returned += abs(m.quantity)
            b["returned"] = Decimal(str(b["returned"])) + abs(m.quantity)

    closing = opening + movements_sum
    lines = [
        ClientConsignmentLine(
            lot=lot_id,
            part=int(data["part"]),
            part_article=str(data["part_article"]),
            part_name=str(data["part_name"]),
            opening=_qty3(Decimal(str(data["opening"]))),
            receipts=_qty3(Decimal(str(data["receipts"]))),
            taken_for_repair=_qty3(Decimal(str(data["taken_for_repair"]))),
            issued_to_orders=_qty3(Decimal(str(data["issued_to_orders"]))),
            returned=_qty3(Decimal(str(data["returned"]))),
            closing=_qty3(Decimal(str(data["opening"])) + Decimal(str(data["period_sum"]))),
        )
        for lot_id, data in sorted(per_lot.items())
    ]
    return ClientConsignmentReport(
        client=client.pk,
        period_from=date_from,
        period_to=date_to,
        opening_balance=_qty3(opening),
        receipts=_qty3(receipts),
        taken_for_repair=_qty3(taken),
        issued_to_orders=_qty3(issued),
        returned=_qty3(returned),
        closing_balance=_qty3(closing),
        movements_sum=_qty3(movements_sum),
        lines=lines,
    )


def with_catalog_availability(parts: QuerySet[Part], status: str | None) -> QuerySet[Part]:
    """Остаток мастерской для сортировки и фильтра до разбивки на страницы."""
    movements = StockMovement.objects.filter(owner=None, lot__part_id=OuterRef("pk")).exclude(
        location__kind__in=UNAVAILABLE_KINDS
    )
    held = active_reservations().filter(lot__part_id=OuterRef("pk"))

    def total(rows, field):
        amounts = rows.order_by().values("lot__part_id").annotate(total=Sum(field)).values("total")
        return Coalesce(
            Subquery(amounts, output_field=QUANTITY), Value(Decimal(0), output_field=QUANTITY)
        )

    parts = parts.annotate(available=total(movements, "quantity") - total(held, "reserved"))
    if status == "empty":
        return parts.filter(available__lte=0)
    if status == "below_min":
        return parts.filter(available__lt=F("min_stock"))
    return parts
