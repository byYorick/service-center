from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import transaction
from django.utils import timezone

from apps.clients.models import WarehouseKind
from apps.common.exceptions import BusinessRuleViolation
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import (
    Inventory,
    InventoryItem,
    InventoryStatus,
    MovementKind,
)
from apps.warehouse.services import stock as stock_service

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


@transaction.atomic
def set_item(
    *,
    inventory: Inventory,
    lot: StockLot,
    actual_quantity: Decimal | str,
    owner: Client | None = None,
) -> InventoryItem:
    """Заполняет фактическое количество; учётное берётся из текущего остатка."""
    inventory = Inventory.objects.select_for_update().get(pk=inventory.pk)
    _ensure_draft(inventory)

    actual = _as_non_negative_quantity(actual_quantity)
    expected = stock_selectors.lot_balance(
        lot,
        warehouse=inventory.warehouse,
        owner=owner,
    )

    item, _created = InventoryItem.objects.update_or_create(
        inventory=inventory,
        lot=lot,
        owner=owner,
        defaults={
            "expected_quantity": expected,
            "actual_quantity": actual,
        },
    )
    return item


@transaction.atomic
def apply(*, inventory: Inventory, user: User) -> Inventory:
    """Проводит черновик: расхождения → движения inventory_adjust (AR-07)."""
    inventory = Inventory.objects.select_for_update().get(pk=inventory.pk)
    _ensure_draft(inventory)

    items = list(inventory.items.select_related("lot", "owner"))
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
        # Остаток на момент проведения — источник правды для корректировки.
        book = stock_selectors.lot_balance(
            item.lot,
            warehouse=inventory.warehouse,
            owner=item.owner,
        )
        item.expected_quantity = book
        delta = item.actual_quantity - book
        item.save(update_fields=["expected_quantity", "updated_at"])
        if delta == Decimal("0"):
            continue
        if delta > Decimal("0"):
            stock_service.receive(
                lot=item.lot,
                warehouse=inventory.warehouse,
                quantity=delta,
                kind=MovementKind.INVENTORY_ADJUST,
                document_ref=document_ref,
                user=user,
                owner=item.owner,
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
    for row in rows:
        items.append(
            set_item(
                inventory=inventory,
                lot=row.lot,
                actual_quantity=row.expected_quantity,
                owner=warehouse.client,
            )
        )
    return items
