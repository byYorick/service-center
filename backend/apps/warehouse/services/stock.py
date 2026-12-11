from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.common.exceptions import BusinessRuleViolation
from apps.printing.services import barcode as barcode_service
from apps.warehouse.models import (
    LotCondition,
    LotSource,
    MovementKind,
    StockLot,
    StockMovement,
)

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.clients.models import Client, Warehouse
    from apps.warehouse.models import Part

logger = logging.getLogger(__name__)


class InsufficientStock(BusinessRuleViolation):
    """Остаток в срезе партия-склад-владелец недостаточен (BR-02)."""

    def __init__(self, detail: str, *, fields: dict[str, list[str]] | None = None) -> None:
        super().__init__(
            detail,
            code="insufficient_stock",
            rule="BR-02",
            fields=fields,
        )


@dataclass(frozen=True, slots=True)
class LotAllocation:
    lot: StockLot
    quantity: Decimal


def _as_money(value: Decimal | str) -> Decimal:
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    if amount < Decimal("0"):
        raise BusinessRuleViolation(
            "Себестоимость не может быть отрицательной",
            code="negative_unit_cost",
            rule="BR-03",
            fields={"unit_cost": ["Значение должно быть ≥ 0"]},
        )
    return amount


def _as_positive_quantity(value: Decimal | str, *, field: str = "quantity") -> Decimal:
    qty = value if isinstance(value, Decimal) else Decimal(str(value))
    if qty <= Decimal("0"):
        raise BusinessRuleViolation(
            "Количество должно быть больше нуля",
            code="non_positive_quantity",
            rule="",
            fields={field: ["Укажите количество больше нуля"]},
        )
    return qty


def _slice_balance(
    *,
    lot_id: int,
    warehouse_id: int,
    owner_id: int | None,
) -> Decimal:
    qs = StockMovement.objects.filter(lot_id=lot_id, warehouse_id=warehouse_id)
    if owner_id is None:
        qs = qs.filter(owner__isnull=True)
    else:
        qs = qs.filter(owner_id=owner_id)
    total = qs.aggregate(total=Sum("quantity"))["total"]
    return total if total is not None else Decimal("0")


def _lock_lot(lot: StockLot) -> StockLot:
    return StockLot.objects.select_for_update().get(pk=lot.pk)


def lock_lots(lot_ids: Iterable[int]) -> list[int]:
    """Блокирует партии в одном порядке до чтения остатков или записи движений (AR-05)."""
    return list(
        StockLot.objects.filter(pk__in=lot_ids)
        .order_by("pk")
        .select_for_update()
        .values_list("pk", flat=True)
    )


def _create_movement(
    *,
    lot: StockLot,
    warehouse: Warehouse,
    owner: Client | None,
    quantity: Decimal,
    kind: str,
    document_ref: str,
    user: User | None,
    comment: str = "",
) -> StockMovement:
    return StockMovement.objects.create(
        lot=lot,
        warehouse=warehouse,
        owner=owner,
        quantity=quantity,
        kind=kind,
        document_ref=document_ref,
        comment=comment,
        created_by=user,
    )


def _assign_barcode(lot: StockLot) -> None:
    barcode_service.assign_if_empty(lot)


@transaction.atomic
def create_lot(
    *,
    part: Part,
    condition: str,
    unit_cost: Decimal | str,
    source: str,
    source_ref: str = "",
    sale_price: Decimal | str | None = None,
    note: str = "",
    received_at=None,
) -> StockLot:
    """Создаёт партию без движений. Приход — через receive (AR-02)."""
    if condition not in LotCondition.values:
        raise BusinessRuleViolation(
            "Неизвестное состояние партии",
            code="invalid_lot_condition",
            rule="",
            fields={"condition": ["Выберите допустимое состояние"]},
        )
    if source not in LotSource.values:
        raise BusinessRuleViolation(
            "Неизвестный источник партии",
            code="invalid_lot_source",
            rule="",
            fields={"source": ["Выберите допустимый источник"]},
        )

    cost = _as_money(unit_cost)
    price: Decimal | None
    if sale_price is None:
        price = None
    else:
        price = _as_money(sale_price)

    lot = StockLot.objects.create(
        part=part,
        condition=condition,
        unit_cost=cost,
        sale_price=price,
        source=source,
        source_ref=source_ref,
        note=note.strip(),
        received_at=received_at or timezone.now(),
    )
    _assign_barcode(lot)
    return lot


@transaction.atomic
def receive(
    *,
    lot: StockLot,
    warehouse: Warehouse,
    quantity: Decimal | str,
    kind: str,
    document_ref: str,
    user: User | None,
    owner: Client | None = None,
    comment: str = "",
) -> StockMovement:
    qty = _as_positive_quantity(quantity)
    if kind not in MovementKind.values:
        raise BusinessRuleViolation(
            "Неизвестный вид движения",
            code="invalid_movement_kind",
            rule="",
            fields={"kind": ["Выберите допустимый вид"]},
        )
    lot = _lock_lot(lot)
    return _create_movement(
        lot=lot,
        warehouse=warehouse,
        owner=owner,
        quantity=qty,
        kind=kind,
        document_ref=document_ref,
        user=user,
        comment=comment,
    )


@transaction.atomic
def issue(
    *,
    lot: StockLot,
    warehouse: Warehouse,
    quantity: Decimal | str,
    kind: str,
    document_ref: str,
    user: User | None,
    owner: Client | None = None,
    comment: str = "",
) -> StockMovement:
    qty = _as_positive_quantity(quantity)
    if kind not in MovementKind.values:
        raise BusinessRuleViolation(
            "Неизвестный вид движения",
            code="invalid_movement_kind",
            rule="",
            fields={"kind": ["Выберите допустимый вид"]},
        )
    lot = _lock_lot(lot)
    balance = _slice_balance(
        lot_id=lot.pk,
        warehouse_id=warehouse.pk,
        owner_id=owner.pk if owner is not None else None,
    )
    # BR-02: остаток в срезе не может стать отрицательным.
    if balance < qty:
        logger.info(
            "insufficient_stock lot=%s warehouse=%s balance=%s need=%s",
            lot.pk,
            warehouse.pk,
            balance,
            qty,
        )
        raise InsufficientStock(
            f"На складе «{warehouse.name}» доступно {balance}, требуется {qty}",
            fields={"quantity": [f"Доступно {balance}"]},
        )
    return _create_movement(
        lot=lot,
        warehouse=warehouse,
        owner=owner,
        quantity=-qty,
        kind=kind,
        document_ref=document_ref,
        user=user,
        comment=comment,
    )


@transaction.atomic
def move(
    *,
    lot: StockLot,
    from_warehouse: Warehouse,
    to_warehouse: Warehouse,
    quantity: Decimal | str,
    owner: Client | None,
    document_ref: str,
    user: User | None,
    comment: str = "",
) -> list[StockMovement]:
    """Перемещение — пара движений с одним document_ref (BR-05)."""
    qty = _as_positive_quantity(quantity)
    if from_warehouse.pk == to_warehouse.pk:
        raise BusinessRuleViolation(
            "Склад назначения должен отличаться от склада отправления",
            code="same_warehouse",
            rule="BR-05",
            fields={"to_warehouse": ["Выберите другой склад"]},
        )
    lot = _lock_lot(lot)
    balance = _slice_balance(
        lot_id=lot.pk,
        warehouse_id=from_warehouse.pk,
        owner_id=owner.pk if owner is not None else None,
    )
    if balance < qty:
        raise InsufficientStock(
            f"На складе «{from_warehouse.name}» доступно {balance}, требуется {qty}",
            fields={"quantity": [f"Доступно {balance}"]},
        )
    outgoing = _create_movement(
        lot=lot,
        warehouse=from_warehouse,
        owner=owner,
        quantity=-qty,
        kind=MovementKind.TRANSFER_OUT,
        document_ref=document_ref,
        user=user,
        comment=comment,
    )
    incoming = _create_movement(
        lot=lot,
        warehouse=to_warehouse,
        owner=owner,
        quantity=qty,
        kind=MovementKind.TRANSFER_IN,
        document_ref=document_ref,
        user=user,
        comment=comment,
    )
    return [outgoing, incoming]


@transaction.atomic
def change_owner(
    *,
    lot: StockLot,
    warehouse: Warehouse,
    quantity: Decimal | str,
    owner: Client | None,
    new_owner: Client | None,
    document_ref: str,
    user: User | None,
    comment: str = "",
) -> list[StockMovement]:
    """Смена владельца на одном складе парой движений (BR-06, BR-08)."""
    qty = _as_positive_quantity(quantity)
    old_id = owner.pk if owner is not None else None
    new_id = new_owner.pk if new_owner is not None else None
    if old_id == new_id:
        raise BusinessRuleViolation(
            "Новый владелец должен отличаться от текущего",
            code="same_owner",
            rule="BR-06",
            fields={"new_owner": ["Выберите другого владельца"]},
        )
    lot = _lock_lot(lot)
    balance = _slice_balance(lot_id=lot.pk, warehouse_id=warehouse.pk, owner_id=old_id)
    if balance < qty:
        raise InsufficientStock(
            f"На складе «{warehouse.name}» доступно {balance}, требуется {qty}",
            fields={"quantity": [f"Доступно {balance}"]},
        )
    outgoing = _create_movement(
        lot=lot,
        warehouse=warehouse,
        owner=owner,
        quantity=-qty,
        kind=MovementKind.CLIENT_OUT,
        document_ref=document_ref,
        user=user,
        comment=comment,
    )
    incoming = _create_movement(
        lot=lot,
        warehouse=warehouse,
        owner=new_owner,
        quantity=qty,
        kind=MovementKind.CLIENT_IN,
        document_ref=document_ref,
        user=user,
        comment=comment,
    )
    return [outgoing, incoming]


@transaction.atomic
def write_off(
    *,
    lot: StockLot,
    warehouse: Warehouse,
    quantity: Decimal | str,
    reason: str,
    document_ref: str,
    user: User | None,
    owner: Client | None = None,
) -> StockMovement:
    reason_clean = reason.strip()
    if not reason_clean:
        raise BusinessRuleViolation(
            "Для списания обязательна причина",
            code="write_off_reason_required",
            rule="",
            fields={"reason": ["Укажите причину списания"]},
        )
    return issue(
        lot=lot,
        warehouse=warehouse,
        quantity=quantity,
        kind=MovementKind.WRITE_OFF,
        document_ref=document_ref,
        user=user,
        owner=owner,
        comment=reason_clean,
    )


@transaction.atomic
def receive_opening(
    *,
    part: Part,
    warehouse: Warehouse,
    quantity: Decimal | str,
    unit_cost: Decimal | str,
    document_ref: str,
    user: User | None,
    condition: str = LotCondition.NEW,
    sale_price: Decimal | str | None = None,
    note: str = "",
    comment: str = "",
) -> tuple[StockLot, StockMovement]:
    """
    Ввод уже имеющихся остатков на склад сервиса.

    Создаёт партию source=opening и движение opening_in без кассы и без закупки.
    """
    from apps.clients.models import WarehouseKind

    if warehouse.kind == WarehouseKind.CLIENT:
        raise BusinessRuleViolation(
            "Ввод остатков сервиса нельзя оформлять на склад клиента",
            code="opening_client_warehouse",
            rule="",
            fields={"warehouse": ["Выберите склад сервиса"]},
        )

    ref = document_ref.strip()
    if not ref:
        raise BusinessRuleViolation(
            "Нужна ссылка на документ-основание",
            code="document_ref_required",
            rule="AR-26",
            fields={"document_ref": ["Обязательно"]},
        )

    lot = create_lot(
        part=part,
        condition=condition,
        unit_cost=unit_cost,
        source=LotSource.OPENING,
        source_ref=ref,
        sale_price=sale_price,
        note=note,
    )
    movement = receive(
        lot=lot,
        warehouse=warehouse,
        quantity=quantity,
        kind=MovementKind.OPENING_IN,
        document_ref=ref,
        user=user,
        owner=None,
        comment=(comment.strip() or "Ввод остатков"),
    )
    return lot, movement


def pick_lots_fifo(
    *,
    part: Part,
    warehouse: Warehouse,
    quantity: Decimal | str,
    condition: str | None = None,
    owner: Client | None = None,
    for_update: bool = False,
) -> list[LotAllocation]:
    """Подбор партий по FIFO среди нужного состояния (BR-04). Без записи."""
    qty_needed = _as_positive_quantity(quantity)
    if condition is not None and condition not in LotCondition.values:
        raise BusinessRuleViolation(
            "Неизвестное состояние партии",
            code="invalid_lot_condition",
            rule="",
            fields={"condition": ["Выберите допустимое состояние"]},
        )

    lots = StockLot.objects.filter(part=part).order_by("received_at", "id")
    if condition is not None:
        lots = lots.filter(condition=condition)

    if for_update:
        locked_ids = lock_lots(lots.order_by().values_list("pk", flat=True))
        lots = lots.filter(pk__in=locked_ids)
    stock_slice = Q(movements__warehouse=warehouse, movements__owner=owner)
    available_lots = lots.annotate(
        slice_balance=Sum("movements__quantity", filter=stock_slice)
    ).filter(slice_balance__gt=0)
    remaining = qty_needed
    allocations: list[LotAllocation] = []

    for lot in available_lots:
        if remaining <= Decimal("0"):
            break
        balance = lot.slice_balance
        take = min(balance, remaining)
        allocations.append(LotAllocation(lot=lot, quantity=take))
        remaining -= take

    if remaining > Decimal("0"):
        available = qty_needed - remaining
        raise InsufficientStock(
            f"Недостаточно остатка по FIFO: доступно {available}, требуется {qty_needed}",
            fields={"quantity": [f"Доступно {available}"]},
        )
    return allocations
