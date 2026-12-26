from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db.models import Sum

from apps.clients.selectors import service_main_warehouse
from apps.common.exceptions import BusinessRuleViolation
from apps.common.services.amounts import non_negative_money, positive_quantity
from apps.warehouse.models import MovementKind, StockMovement, StorageLocation, StorageLocationKind
from apps.warehouse.services.storage_locations import (
    ensure_regular_location,
    system_location,
    validate_location,
)

if TYPE_CHECKING:
    from apps.clients.models import Warehouse
    from apps.trade.models import Purchase, PurchaseItem
    from apps.warehouse.models import Part

ALLOWED_KINDS = {StorageLocationKind.CELL, StorageLocationKind.UNPLACED}


@dataclass(frozen=True, slots=True)
class PlacementInput:
    location: StorageLocation
    quantity: Decimal | str


def placement_error(detail: str, *, field: str = "placements") -> BusinessRuleViolation:
    return BusinessRuleViolation(
        detail,
        code="invalid_purchase_placement",
        rule="D01",
        fields={field: [detail]},
    )


def suggested_locations(part: Part, warehouse: Warehouse | None = None) -> list[StorageLocation]:
    warehouse = warehouse or service_main_warehouse()
    return list(
        part.storage_locations.filter(
            warehouse=warehouse,
            kind=StorageLocationKind.CELL,
        ).order_by("code", "id")
    )


def normalize_placements(
    *,
    quantity: Decimal,
    placements: Sequence[PlacementInput] | None,
    warehouse: Warehouse | None = None,
) -> list[tuple[StorageLocation, Decimal]]:
    if not placements:
        return []
    warehouse = warehouse or service_main_warehouse()
    seen: set[int] = set()
    normalized: list[tuple[StorageLocation, Decimal]] = []
    placed = Decimal("0")
    for row in placements:
        location = row.location
        qty = positive_quantity(row.quantity)
        if location.pk in seen:
            raise placement_error("Адрес в размещении указан повторно.")
        seen.add(location.pk)
        validate_location(warehouse, location)
        ensure_regular_location(location)
        if location.kind == StorageLocationKind.QUARANTINE:
            raise placement_error("Карантин нельзя использовать как обычную ячейку приёмки.")
        if location.kind not in ALLOWED_KINDS:
            raise placement_error("Для размещения укажите ячейку или адрес «Без размещения».")
        placed += qty
        normalized.append((location, qty))
    if placed > quantity:
        raise placement_error("Сумма размещения превышает количество позиции.")
    return normalized


def save_placements(*, item: PurchaseItem, placements: Sequence[PlacementInput] | None) -> None:
    item.placements.all().delete()
    rows = normalize_placements(quantity=item.quantity, placements=placements)
    if not rows:
        return
    from apps.trade.models import PurchaseItemPlacement

    PurchaseItemPlacement.objects.bulk_create(
        [
            PurchaseItemPlacement(purchase_item=item, location=location, quantity=quantity)
            for location, quantity in rows
        ]
    )


def receipt_slices(
    *,
    item: PurchaseItem,
    warehouse: Warehouse | None = None,
) -> list[tuple[StorageLocation, Decimal]]:
    warehouse = warehouse or service_main_warehouse()
    placements = list(item.placements.select_related("location").order_by("id"))
    slices = normalize_placements(
        quantity=item.quantity,
        placements=[
            PlacementInput(location=row.location, quantity=row.quantity) for row in placements
        ],
        warehouse=warehouse,
    )
    placed = sum((quantity for _, quantity in slices), Decimal("0"))
    remainder = item.quantity - placed
    if remainder > 0:
        slices.append((system_location(warehouse), remainder))
    if not slices:
        slices.append((system_location(warehouse), item.quantity))
    return slices


def posted_slices(*, purchase: Purchase, item: PurchaseItem) -> list[tuple[int, Decimal]]:
    if item.lot_id is None:
        raise BusinessRuleViolation(
            "У позиции нет созданной партии",
            code="purchase_item_without_lot",
            rule="",
        )
    rows = (
        StockMovement.objects.filter(
            document_ref=f"purchase:{purchase.pk}",
            lot_id=item.lot_id,
            kind=MovementKind.PURCHASE_IN,
            quantity__gt=0,
        )
        .values("location_id")
        .annotate(quantity=Sum("quantity"))
        .order_by("location_id")
    )
    return [(row["location_id"], row["quantity"]) for row in rows]


def lock_purchase_items(purchase: Purchase) -> list[PurchaseItem]:
    # PostgreSQL запрещает FOR UPDATE на nullable outer join, поэтому связи читаем отдельно.
    return list(purchase.items.select_for_update().order_by("id"))


def replace_locked_placements(
    *,
    purchase: Purchase,
    items: Iterable,
) -> None:
    current = list(purchase.items.order_by("id"))
    incoming = list(items)
    if len(current) != len(incoming):
        raise BusinessRuleViolation(
            "Состав прихода по заявке фиксирован. Оформите новый черновик при необходимости.",
            code="receipt_lines_locked",
            rule="D03",
            status_code=409,
        )
    for item, source in zip(current, incoming, strict=True):
        sale = (
            None
            if source.sale_price is None
            else non_negative_money(source.sale_price, field="sale_price")
        )
        pack = (
            positive_quantity(source.pack_size, field="pack_size")
            if source.pack_size is not None
            else None
        )
        same = (
            item.part_id == source.part.pk
            and item.condition == source.condition
            and item.quantity == positive_quantity(source.quantity)
            and item.unit_cost == non_negative_money(source.unit_cost, field="unit_cost")
            and (item.sale_price or None) == sale
            and item.reserved_for_order_id
            == (source.reserved_for_order.pk if source.reserved_for_order else None)
            and (item.pack_size or None) == pack
        )
        if not same:
            raise BusinessRuleViolation(
                "Состав прихода по заявке фиксирован. Оформите новый черновик при необходимости.",
                code="receipt_lines_locked",
                rule="D03",
                status_code=409,
            )
        save_placements(item=item, placements=source.placements)
