from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import transaction
from django.utils import timezone

from apps.clients.models import WarehouseKind
from apps.common.exceptions import BusinessRuleViolation
from apps.warehouse import location_selectors
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import (
    Inventory,
    InventoryItem,
    InventoryStatus,
    MovementKind,
    StorageLocation,
)
from apps.warehouse.reservation_selectors import active_reservations, reservation_total
from apps.warehouse.services import stock as stock_service
from apps.warehouse.services.storage_locations import (
    ensure_regular_location,
    system_location,
    validate_location,
)

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.clients.models import Client, Warehouse
    from apps.warehouse.models import StockLot


def _as_non_negative_quantity(value: Decimal | str) -> Decimal:
    qty = value if isinstance(value, Decimal) else Decimal(str(value))
    if qty < Decimal("0"):
        raise BusinessRuleViolation(
            "Фактическое количество не может быть отрицательным",
            code="negative_quantity",
            rule="",
            fields={"actual_quantity": ["Значение должно быть ≥ 0"]},
        )
    return qty


def _ensure_draft(inventory: Inventory) -> None:
    if inventory.status != InventoryStatus.DRAFT:
        raise BusinessRuleViolation(
            "Проведённая инвентаризация неизменяема",
            code="inventory_not_draft",
            rule="AR-08",
            fields={"status": ["Документ уже проведён"]},
        )


@transaction.atomic
def create_draft(
    *,
    warehouse: Warehouse,
    user: User,
    date_value: date | None = None,
    comment: str = "",
) -> Inventory:
    return Inventory.objects.create(
        warehouse=warehouse,
        created_by=user,
        date=date_value or timezone.localdate(),
        comment=comment.strip(),
        status=InventoryStatus.DRAFT,
    )


def lock_draft(inventory: Inventory, revision: datetime | None) -> Inventory:
    current = Inventory.objects.select_for_update().get(pk=inventory.pk)
    _ensure_draft(current)
    if revision is not None and revision != current.updated_at:
        raise BusinessRuleViolation(
            "Опись изменена в другом окне. Сверьте записи и обновите документ.",
            code="inventory_revision",
            rule="AR-08",
            status_code=409,
        )
    return current


@transaction.atomic
def set_item(
    *,
    inventory: Inventory,
    lot: StockLot,
    actual_quantity: Decimal | str,
    owner: Client | None = None,
    location: StorageLocation | None = None,
    recount: bool = False,
) -> InventoryItem:
    """Заполняет фактическое количество; учётное берётся из текущего остатка."""
    inventory = Inventory.objects.select_for_update().get(pk=inventory.pk)
    _ensure_draft(inventory)

    location = location or system_location(inventory.warehouse)
    validate_location(inventory.warehouse, location)
    ensure_regular_location(location)
    stock_service.lock_lots([lot.pk])
    actual = _as_non_negative_quantity(actual_quantity)
    expected = stock_selectors.lot_balance(
        lot,
        warehouse=inventory.warehouse,
        owner=owner,
        location=location,
    )

    counted = {"expected_quantity": expected, "actual_quantity": actual}
    item, _created = InventoryItem.objects.update_or_create(
        inventory=inventory,
        lot=lot,
        owner=owner,
        location=location,
        defaults=counted if recount else {"actual_quantity": actual},
        create_defaults=counted,
    )
    inventory.save(update_fields=["updated_at"])
    return item


@transaction.atomic
def apply(*, inventory: Inventory, user: User, revision: datetime | None = None) -> Inventory:
    """Проводит черновик: расхождения → движения inventory_adjust (AR-07)."""
    inventory = lock_draft(inventory, revision)

    items = list(inventory.items.select_related("lot", "owner", "location"))
    if not items:
        raise BusinessRuleViolation(
            "Нельзя провести инвентаризацию без строк",
            code="inventory_empty",
            rule="",
            fields={"items": ["Добавьте хотя бы одну строку"]},
        )

    stock_service.lock_lots(item.lot_id for item in items)
    document_ref = f"inventory:{inventory.pk}"
    for item in items:
        book = stock_selectors.lot_balance(
            item.lot,
            warehouse=inventory.warehouse,
            owner=item.owner,
            location=item.location,
        )
        if book != item.expected_quantity:
            raise BusinessRuleViolation(
                "Остаток изменился после подсчёта. Пересчитайте строку инвентаризации.",
                code="inventory_stock_changed",
                rule="BR-02",
                status_code=409,
                fields={"items": [f"Строка {item.pk}, адрес {item.location.code}"]},
            )
        delta = item.actual_quantity - book
        if delta == Decimal("0"):
            continue
        if delta < Decimal("0"):
            held = reservation_total(
                active_reservations(
                    warehouse=inventory.warehouse,
                    owner=item.owner,
                    location=item.location,
                ).filter(lot=item.lot)
            )
            if item.actual_quantity < held:
                raise BusinessRuleViolation(
                    "Фактический остаток меньше активного резерва. "
                    "Снимите или уменьшите резерв перед проведением.",
                    code="inventory_below_reserved",
                    rule="D02",
                    status_code=409,
                    fields={"items": [f"Строка {item.pk}, адрес {item.location.code}"]},
                )
        if delta > Decimal("0"):
            stock_service.receive(
                lot=item.lot,
                warehouse=inventory.warehouse,
                quantity=delta,
                kind=MovementKind.INVENTORY_ADJUST,
                document_ref=document_ref,
                user=user,
                owner=item.owner,
                location=item.location,
                comment=f"Инвентаризация #{inventory.pk}",
            )
        else:
            stock_service.issue(
                lot=item.lot,
                warehouse=inventory.warehouse,
                quantity=-delta,
                kind=MovementKind.INVENTORY_ADJUST,
                document_ref=document_ref,
                user=user,
                owner=item.owner,
                location=item.location,
                comment=f"Инвентаризация #{inventory.pk}",
            )

    inventory.status = InventoryStatus.POSTED
    inventory.posted_at = timezone.now()
    inventory.save(update_fields=["status", "posted_at", "updated_at"])
    return inventory


@transaction.atomic
def seed_client_reconciliation(*, inventory: Inventory) -> list[InventoryItem]:
    """
    Заполняет черновик инвентаризации склада клиента учётными остатками
    для акта сверки (слой 07). actual_quantity = expected до ручной правки.
    """
    inventory = Inventory.objects.select_for_update().get(pk=inventory.pk)
    _ensure_draft(inventory)

    warehouse = inventory.warehouse
    if warehouse.kind != WarehouseKind.CLIENT:
        raise BusinessRuleViolation(
            "Сверка давальческих только для склада клиента",
            code="not_client_warehouse",
            rule="",
            fields={"warehouse": ["Выберите склад клиента"]},
        )

    rows = stock_selectors.client_reconciliation_rows(warehouse=warehouse)
    items: list[InventoryItem] = []
    stock_service.lock_lots(row.lot.pk for row in rows)
    for row in rows:
        balances = location_selectors.lot_locations(row.lot).filter(
            warehouse_id=warehouse.pk,
            owner_id=warehouse.client_id,
        )
        balances = balances.exclude(location__kind="repair")
        locations = StorageLocation.objects.in_bulk(balance["location_id"] for balance in balances)
        for balance in balances:
            items.append(
                set_item(
                    inventory=inventory,
                    lot=row.lot,
                    actual_quantity=balance["quantity"],
                    owner=warehouse.client,
                    location=locations[balance["location_id"]],
                )
            )
    return items
