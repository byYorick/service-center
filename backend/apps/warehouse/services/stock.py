from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal, DecimalException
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
    StockReservation,
    StorageLocation,
    StorageLocationKind,
)
from apps.warehouse.reservation_selectors import active_reservations, reserved_per_lot
from apps.warehouse.services.storage_locations import (
    ensure_regular_location,
    ensure_released_location,
    invalid_location,
    system_location,
    validate_location,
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


def positive_quantity(value: Decimal | str, *, field: str = "quantity") -> Decimal:
    try:
        qty = Decimal(str(value))
        if qty.is_finite() and 0 < qty < Decimal("1000000000"):
            if qty == qty.quantize(Decimal("0.001")):
                return qty
    except DecimalException:
        pass
    raise BusinessRuleViolation(
        "Укажите положительное количество с точностью до трёх знаков",
        code="non_positive_quantity",
        rule="",
        fields={field: ["Укажите корректное количество больше нуля"]},
    )


def allocate_locations(
    *,
    lot: StockLot,
    warehouse: Warehouse,
    owner: Client | None,
    quantity: Decimal,
    location: StorageLocation | None = None,
    available_only: bool = False,
    from_repair: bool = False,
) -> list[tuple[int, Decimal]]:
    rows = StockMovement.objects.filter(lot=lot, warehouse=warehouse, owner=owner)
    if not from_repair:
        rows = rows.exclude(location__kind=StorageLocationKind.REPAIR)
    if location is not None:
        if not from_repair:
            ensure_regular_location(location)
        validate_location(warehouse, location)
        if available_only:
            ensure_released_location(location)
        rows = rows.filter(location=location)
    if available_only:
        rows = rows.exclude(location__kind=StorageLocationKind.QUARANTINE)
    balances = (
        rows.values("location_id")
        .annotate(balance=Sum("quantity"))
        .filter(balance__gt=0)
        .order_by("location_id")
    )
    held = dict(
        active_reservations(warehouse=warehouse, owner=owner, location=location)
        .filter(lot=lot)
        .values("location_id")
        .annotate(total=Sum("reserved"))
        .values_list("location_id", "total")
    )
    allocations = []
    remaining = quantity
    for row in balances:
        free = row["balance"] - held.get(row["location_id"], Decimal("0"))
        if free <= 0:
            continue
        used = min(remaining, free)
        allocations.append((row["location_id"], used))
        remaining -= used
        if remaining == 0:
            return allocations
    available = quantity - remaining
    logger.info(
        "insufficient_stock lot=%s warehouse=%s balance=%s need=%s",
        lot.pk,
        warehouse.pk,
        available,
        quantity,
    )
    raise InsufficientStock(
        f"На складе «{warehouse.name}» доступно {available}, требуется {quantity}",
        fields={"quantity": [f"Доступно {available}"]},
    )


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
    location_id: int,
    quantity: Decimal,
    kind: str,
    document_ref: str,
    user: User | None,
    comment: str = "",
) -> StockMovement:
    return StockMovement.objects.create(
        lot=lot,
        warehouse=warehouse,
        location_id=location_id,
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
    location: StorageLocation | None = None,
) -> StockMovement:
    qty = positive_quantity(quantity)
    if kind not in MovementKind.values:
        raise BusinessRuleViolation(
            "Неизвестный вид движения",
            code="invalid_movement_kind",
            rule="",
            fields={"kind": ["Выберите допустимый вид"]},
        )
    lot = _lock_lot(lot)
    if kind == MovementKind.TEARDOWN_IN:
        quarantine = StorageLocationKind.QUARANTINE
        if location is not None and location.kind != quarantine:
            raise invalid_location("Результат разборки должен поступить в карантин.")
        location = location or system_location(warehouse, quarantine)
    location = location or system_location(warehouse)
    validate_location(warehouse, location)
    ensure_regular_location(location)
    return _create_movement(
        lot=lot,
        warehouse=warehouse,
        location_id=location.pk,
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
    location: StorageLocation | None = None,
    available_only: bool = False,
    require_single_location: bool = False,
) -> list[StockMovement]:
    qty = positive_quantity(quantity)
    if kind not in MovementKind.values:
        raise BusinessRuleViolation(
            "Неизвестный вид движения",
            code="invalid_movement_kind",
            rule="",
            fields={"kind": ["Выберите допустимый вид"]},
        )
    lot = _lock_lot(lot)
    eligible = available_only or kind in {MovementKind.SALE_OUT, MovementKind.ORDER_OUT}
    allocations = allocate_locations(
        lot=lot,
        warehouse=warehouse,
        owner=owner,
        quantity=qty,
        location=location,
        available_only=eligible,
    )
    if require_single_location and len(allocations) > 1:
        raise invalid_location("Партия находится в нескольких ячейках. Выберите адрес списания.")
    return [
        _create_movement(
            lot=lot,
            warehouse=warehouse,
            owner=owner,
            location_id=location_id,
            quantity=-take,
            kind=kind,
            document_ref=document_ref,
            user=user,
            comment=comment,
        )
        for location_id, take in allocations
    ]


@transaction.atomic
def restore_issued(
    *,
    lot: StockLot,
    warehouse: Warehouse,
    owner: Client | None,
    original_ref: str,
    original_kind: str,
    kind: str,
    document_ref: str,
    user: User | None,
    comment: str = "",
) -> None:
    lot = _lock_lot(lot)
    originals = (
        StockMovement.objects.filter(
            lot=lot,
            warehouse=warehouse,
            owner=owner,
            document_ref=original_ref,
            kind=original_kind,
            quantity__lt=0,
        )
        .values("location_id")
        .annotate(quantity=Sum("quantity"))
        .order_by("location_id")
    )
    for row in originals:
        _create_movement(
            lot=lot,
            warehouse=warehouse,
            owner=owner,
            location_id=row["location_id"],
            quantity=-row["quantity"],
            kind=kind,
            document_ref=document_ref,
            user=user,
            comment=comment,
        )


def _move(
    *,
    lot: StockLot,
    from_warehouse: Warehouse,
    to_warehouse: Warehouse,
    quantity: Decimal | str,
    owner: Client | None,
    document_ref: str,
    user: User | None,
    comment: str,
    from_location: StorageLocation | None,
    to_location: StorageLocation | None,
    release: bool,
    for_repair: bool = False,
) -> list[StockMovement]:
    qty = positive_quantity(quantity)
    if from_warehouse.pk == to_warehouse.pk and from_location is None and to_location is None:
        raise BusinessRuleViolation(
            "Укажите разные склады или адреса перемещения",
            code="same_warehouse",
            rule="BR-05",
            fields={"to_warehouse": ["Выберите другой склад или адрес"]},
        )
    lot = _lock_lot(lot)
    source = from_location
    if source is None and from_warehouse.pk == to_warehouse.pk:
        source = system_location(from_warehouse)
    if source is not None:
        if not for_repair:
            ensure_regular_location(source)
        validate_location(from_warehouse, source, field="from_location")
    target = to_location or system_location(to_warehouse)
    validate_location(to_warehouse, target, field="to_location")
    if not for_repair:
        ensure_regular_location(target)
    if source and source.pk == target.pk:
        raise invalid_location("Адрес назначения совпадает с адресом отправления.", "to_location")
    if source and target.kind != StorageLocationKind.QUARANTINE and not release:
        ensure_released_location(source)
    if (target.kind == StorageLocationKind.QUARANTINE or release) and not comment.strip():
        raise invalid_location("Укажите причину помещения в карантин или допуска.", "comment")
    allocations = allocate_locations(
        lot=lot,
        warehouse=from_warehouse,
        owner=owner,
        quantity=qty,
        location=source,
        available_only=source is None,
        from_repair=bool(source and source.kind == StorageLocationKind.REPAIR and for_repair),
    )
    movements = []
    for source_id, take in allocations:
        movements.extend(
            (
                _create_movement(
                    lot=lot,
                    warehouse=from_warehouse,
                    owner=owner,
                    location_id=source_id,
                    quantity=-take,
                    kind=MovementKind.TRANSFER_OUT,
                    document_ref=document_ref,
                    user=user,
                    comment=comment,
                ),
                _create_movement(
                    lot=lot,
                    warehouse=to_warehouse,
                    owner=owner,
                    location_id=target.pk,
                    quantity=take,
                    kind=MovementKind.TRANSFER_IN,
                    document_ref=document_ref,
                    user=user,
                    comment=comment,
                ),
            )
        )
    return movements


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
    from_location: StorageLocation | None = None,
    to_location: StorageLocation | None = None,
) -> list[StockMovement]:
    """Перемещение хранит парные движения по адресам с общим document_ref (BR-05)."""
    return _move(
        lot=lot,
        from_warehouse=from_warehouse,
        to_warehouse=to_warehouse,
        quantity=quantity,
        owner=owner,
        document_ref=document_ref,
        user=user,
        comment=comment,
        from_location=from_location,
        to_location=to_location,
        release=False,
    )


@transaction.atomic
def release_quarantine(
    *,
    lot: StockLot,
    location: StorageLocation,
    target: StorageLocation,
    quantity: Decimal | str,
    owner: Client | None,
    document_ref: str,
    user: User,
    comment: str,
) -> list[StockMovement]:
    if location.kind != StorageLocationKind.QUARANTINE:
        raise invalid_location("Источник должен быть адресом карантина.", "from_location")
    if target.kind == StorageLocationKind.QUARANTINE:
        raise invalid_location("Выберите адрес, допущенный к использованию.", "to_location")
    return _move(
        lot=lot,
        from_warehouse=location.warehouse,
        to_warehouse=location.warehouse,
        quantity=quantity,
        owner=owner,
        document_ref=document_ref,
        user=user,
        comment=comment.strip(),
        from_location=location,
        to_location=target,
        release=True,
    )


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
    qty = positive_quantity(quantity)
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
    movements = []
    # Карантин не считается допущенным остатком: смена владельца не заменяет допуск (D11).
    for location_id, take in allocate_locations(
        lot=lot,
        warehouse=warehouse,
        owner=owner,
        quantity=qty,
        available_only=True,
    ):
        for holder, amount, kind in (
            (owner, -take, MovementKind.CLIENT_OUT),
            (new_owner, take, MovementKind.CLIENT_IN),
        ):
            movements.append(
                _create_movement(
                    lot=lot,
                    warehouse=warehouse,
                    owner=holder,
                    location_id=location_id,
                    quantity=amount,
                    kind=kind,
                    document_ref=document_ref,
                    user=user,
                    comment=comment,
                )
            )
    return movements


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
    location: StorageLocation | None = None,
    require_single_location: bool = False,
    available_only: bool = False,
) -> StockMovement:
    reason_clean = reason.strip()
    if not reason_clean:
        raise BusinessRuleViolation(
            "Для списания обязательна причина",
            code="write_off_reason_required",
            rule="",
            fields={"reason": ["Укажите причину списания"]},
        )
    movements = issue(
        lot=lot,
        warehouse=warehouse,
        quantity=quantity,
        kind=MovementKind.WRITE_OFF,
        document_ref=document_ref,
        user=user,
        owner=owner,
        comment=reason_clean,
        location=location,
        available_only=available_only or location is None,
        require_single_location=require_single_location,
    )
    return movements[0]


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
    location: StorageLocation | None = None,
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

    if location and location.kind == StorageLocationKind.QUARANTINE and not comment.strip():
        raise invalid_location("Укажите причину помещения в карантин.", "comment")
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
        location=location,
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
    location: StorageLocation | None = None,
    available_only: bool = True,
    consignment: bool | None = None,
    planned: Mapping[int, Decimal] | None = None,
) -> list[LotAllocation]:
    """Подбор партий по FIFO среди нужного состояния (BR-04). Без записи."""
    qty_needed = positive_quantity(quantity)
    if condition is not None and condition not in LotCondition.values:
        raise BusinessRuleViolation(
            "Неизвестное состояние партии",
            code="invalid_lot_condition",
            rule="",
            fields={"condition": ["Выберите допустимое состояние"]},
        )

    lots = StockLot.objects.select_related("part").filter(part=part).order_by("received_at", "id")
    if condition is not None:
        lots = lots.filter(condition=condition)

    if consignment is not None:
        lots = (
            lots.filter(source=LotSource.CLIENT)
            if consignment
            else lots.exclude(source=LotSource.CLIENT)
        )
    if for_update:
        locked_ids = lock_lots(lots.order_by().values_list("pk", flat=True))
        lots = lots.filter(pk__in=locked_ids)
    stock_slice = Q(movements__warehouse=warehouse, movements__owner=owner)
    stock_slice &= ~Q(movements__location__kind=StorageLocationKind.REPAIR)
    if location is not None:
        validate_location(warehouse, location)
        stock_slice &= Q(movements__location=location)
    if available_only:
        stock_slice &= ~Q(movements__location__kind=StorageLocationKind.QUARANTINE)
    held = active_reservations(warehouse=warehouse, owner=owner, location=location)
    available_lots = lots.annotate(
        slice_balance=Sum("movements__quantity", filter=stock_slice) - reserved_per_lot(held),
    ).filter(slice_balance__gt=0)
    remaining = qty_needed
    allocations: list[LotAllocation] = []

    for lot in available_lots:
        if remaining <= Decimal("0"):
            break
        # AR-07. Строки этого черновика учитываем только внутри подбора.
        balance = lot.slice_balance
        if planned:
            balance -= planned.get(lot.pk, Decimal("0"))
            if balance <= 0:
                continue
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


@transaction.atomic
def move_allocations(
    *,
    allocations: list[tuple[StockLot, Decimal]],
    from_warehouse: Warehouse,
    to_warehouse: Warehouse,
    from_location: StorageLocation | None,
    to_location: StorageLocation | None,
    owner: Client | None,
    document_ref: str,
    user: User,
    comment: str,
) -> list[StockMovement]:
    lock_lots(lot.pk for lot, _ in allocations)
    movements = []
    for lot, quantity in allocations:
        movements.extend(
            move(
                lot=lot,
                from_warehouse=from_warehouse,
                to_warehouse=to_warehouse,
                from_location=from_location,
                to_location=to_location,
                quantity=quantity,
                owner=owner,
                document_ref=document_ref,
                user=user,
                comment=comment,
            )
        )
    return movements


@transaction.atomic
def write_off_allocations(
    *,
    allocations: list[tuple[StockLot, Decimal]],
    warehouse: Warehouse,
    location: StorageLocation | None,
    owner: Client | None,
    reason: str,
    document_ref: str,
    user: User,
) -> list[StockMovement]:
    lock_lots(lot.pk for lot, _ in allocations)
    return [
        write_off(
            lot=lot,
            warehouse=warehouse,
            location=location,
            owner=owner,
            quantity=quantity,
            reason=reason,
            document_ref=document_ref,
            user=user,
            require_single_location=True,
        )
        for lot, quantity in allocations
    ]


@transaction.atomic
def move_reserved(
    *,
    reservation: StockReservation,
    from_location: StorageLocation,
    to_location: StorageLocation,
    quantity: Decimal,
    user: User,
    comment: str,
) -> list[StockMovement]:
    """Используется сервисом резерва после перевода количества в новом состоянии."""
    warehouse = reservation.location.warehouse
    return _move(
        lot=reservation.lot,
        from_warehouse=warehouse,
        to_warehouse=warehouse,
        owner=reservation.owner,
        from_location=from_location,
        to_location=to_location,
        quantity=quantity,
        document_ref=f"stockreservation:{reservation.pk}",
        user=user,
        comment=comment,
        release=False,
        for_repair=True,
    )


@transaction.atomic
def spend_issued(
    *,
    reservation: StockReservation,
    quantity: Decimal,
    kind: MovementKind,
    document_ref: str,
    user: User,
    comment: str = "",
) -> StockMovement:
    _lock_lot(reservation.lot)
    location = reservation.repair_location
    if location is None or location.kind != StorageLocationKind.REPAIR:
        raise invalid_location("Для расхода требуется адрес выданной детали.")
    warehouse = reservation.location.warehouse
    allocate_locations(
        lot=reservation.lot,
        warehouse=warehouse,
        owner=reservation.owner,
        quantity=quantity,
        location=location,
        from_repair=True,
    )
    return _create_movement(
        lot=reservation.lot,
        warehouse=warehouse,
        owner=reservation.owner,
        location_id=location.pk,
        quantity=-quantity,
        kind=kind,
        document_ref=document_ref,
        user=user,
        comment=comment,
    )
