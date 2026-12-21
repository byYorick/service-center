from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import transaction
from django.db.models import CharField, F, Q, Sum, Value
from django.db.models.functions import Cast, Concat
from django.utils import timezone

from apps.clients.models import WarehouseKind
from apps.clients.selectors import consignment_zone, service_main_warehouse
from apps.common.exceptions import BusinessRuleViolation
from apps.orders.models import OrderStatus, RepairPartRequirement
from apps.orders.services.orders import lock_editable_order
from apps.orders.services.parts import (
    order_part_ref,
    record_part,
)
from apps.warehouse.models import LotSource, StockReservation
from apps.warehouse.services import reservations, stock
from apps.warehouse.services.storage_locations import repair_location

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.clients.models import Warehouse
    from apps.orders.models import RepairOrder
    from apps.warehouse.models import Part, StockLot, StorageLocation


ACTIVE_STATUSES = {
    OrderStatus.ACCEPTED,
    OrderStatus.DIAGNOSTICS,
    OrderStatus.APPROVAL,
    OrderStatus.AWAITING_PARTS,
    OrderStatus.IN_REPAIR,
}
CANCEL_STATUSES = {OrderStatus.DECLINED, OrderStatus.IRREPARABLE}


def requirement_ref(requirement: RepairPartRequirement) -> str:
    return f"repairpartrequirement:{requirement.pk}"


def order_reservations(order: RepairOrder):
    references = order.part_requirements.annotate(
        reference=Concat(Value("repairpartrequirement:"), Cast(F("pk"), output_field=CharField())),
    ).values("reference")
    return StockReservation.objects.filter(document_ref__in=references)


def _active_order(order: RepairOrder, user: User) -> RepairOrder:
    order = lock_editable_order(order=order, user=user)
    if order.status not in ACTIVE_STATUSES:
        raise reservations.reservation_conflict("Заказ завершил этап работы с запчастями.")
    return order


def _active_requirement(requirement: RepairPartRequirement, user: User) -> RepairPartRequirement:
    _active_order(requirement.order, user)
    requirement.refresh_from_db()
    if requirement.cancelled_at is not None:
        raise reservations.reservation_conflict("Потребность уже отменена.")
    return requirement


@transaction.atomic
def create_requirement(
    *,
    order: RepairOrder,
    part: Part,
    quantity: Decimal | str,
    comment: str,
    user: User,
) -> RepairPartRequirement:
    order = _active_order(order, user)
    if not part.is_active:
        raise BusinessRuleViolation(
            "Номенклатура деактивирована.",
            code="inactive_part",
            rule="D02",
            fields={"part": ["Выберите активную позицию"]},
        )
    return RepairPartRequirement.objects.create(
        order=order,
        part=part,
        quantity=stock.positive_quantity(quantity),
        comment=comment.strip(),
        created_by=user,
    )


@transaction.atomic
def create_from_kit(*, order, kit, user):
    order = _active_order(order, user)
    if kit.board_id is not None and kit.board_id != order.board_revision_id:
        raise BusinessRuleViolation(
            "Комплект предназначен для другой ревизии платы.",
            code="kit_board_mismatch",
            rule="D05",
            status_code=409,
        )
    return [
        create_requirement(
            order=order,
            part=item.part,
            quantity=item.quantity,
            comment=f"Комплект {kit.code} · версия {kit.version}",
            user=user,
        )
        for item in kit.items.select_related("part")
    ]


def _warehouse_for_reservation(warehouse, location, lot):
    if warehouse is not None:
        return warehouse
    if location is not None:
        return location.warehouse
    if lot is not None and lot.source == LotSource.CLIENT:
        return consignment_zone()
    return service_main_warehouse()


@transaction.atomic
def reserve_for_requirement(
    *,
    requirement: RepairPartRequirement,
    quantity: Decimal | str,
    user: User,
    lot: StockLot | None = None,
    warehouse: Warehouse | None = None,
    location: StorageLocation | None = None,
    condition: str | None = None,
) -> list[StockReservation]:
    requirement = _active_requirement(requirement, user)
    qty = stock.positive_quantity(quantity)
    ref = requirement_ref(requirement)
    covered = StockReservation.objects.filter(document_ref=ref).aggregate(
        total=Sum(F("reserved") + F("issued") + F("used"), default=Decimal("0")),
    )["total"]
    if covered + qty > requirement.quantity:
        raise reservations.reservation_conflict("Количество превышает незакрытую потребность.")

    warehouse = _warehouse_for_reservation(warehouse, location, lot)
    if not warehouse.is_active:
        raise reservations.reservation_conflict("Склад деактивирован.")
    order = requirement.order
    if warehouse.kind == WarehouseKind.CLIENT and warehouse.client_id != order.client_id:
        raise BusinessRuleViolation(
            "Склад принадлежит другому клиенту.",
            code="foreign_part_in_order",
            rule="BR-10",
        )
    consignment = warehouse.kind in {WarehouseKind.CLIENT, WarehouseKind.CONSIGNMENT_ZONE} or (
        lot is not None and lot.source == LotSource.CLIENT
    )
    owner = order.client if consignment else None
    if lot is not None:
        if lot.part_id != requirement.part_id or (condition and lot.condition != condition):
            raise reservations.reservation_conflict("Партия не соответствует потребности.")
        if (lot.source == LotSource.CLIENT) != bool(owner):
            raise reservations.reservation_conflict("Владелец партии не соответствует заказу.")
        allocations = [stock.LotAllocation(lot, qty)]
    else:
        allocations = stock.pick_lots_fifo(
            part=requirement.part,
            warehouse=warehouse,
            owner=owner,
            location=location,
            quantity=qty,
            condition=condition,
            for_update=True,
            consignment=consignment,
        )
    result = []
    for allocation in allocations:
        result.extend(
            reservations.reserve(
                lot=allocation.lot,
                warehouse=warehouse,
                location=location,
                owner=owner,
                quantity=allocation.quantity,
                document_ref=ref,
                user=user,
            )
        )
    return result


def _check_member(
    requirement: RepairPartRequirement,
    reservation: StockReservation,
    user: User,
) -> RepairPartRequirement:
    requirement = _active_requirement(requirement, user)
    if reservation.document_ref != requirement_ref(requirement):
        raise BusinessRuleViolation(
            "Резерв не найден в потребности.",
            code="reservation_not_found",
            rule="D02",
            status_code=404,
        )
    return requirement


def _issue_target(requirement, reservation):
    order = requirement.order
    return repair_location(
        reservation.location.warehouse,
        reference=str(order.pk),
        label=f"Зона ремонта заказа {order.number}",
    )


@transaction.atomic
def give_out(
    *,
    requirement: RepairPartRequirement,
    reservation: StockReservation,
    quantity: Decimal | str,
    user: User,
) -> StockReservation:
    requirement = _check_member(requirement, reservation, user)
    return reservations.give_out(
        reservation=reservation,
        target=_issue_target(requirement, reservation),
        quantity=quantity,
        user=user,
    )


@transaction.atomic
def use(
    *,
    requirement: RepairPartRequirement,
    reservation: StockReservation,
    quantity: Decimal | str,
    user: User,
    price: Decimal | str | None = None,
):
    requirement = _check_member(requirement, reservation, user)
    order = requirement.order
    qty = stock.positive_quantity(quantity)
    row = record_part(
        order=order,
        lot=reservation.lot,
        quantity=qty,
        warehouse=reservation.location.warehouse,
        price=price,
        reservation=reservation,
    )
    updated = reservations.consume(
        reservation=reservation,
        quantity=qty,
        user=user,
        document_ref=order_part_ref(row),
    )
    return updated, row


@transaction.atomic
def resolve(
    *,
    requirement: RepairPartRequirement,
    reservation: StockReservation,
    operation: str,
    quantity: Decimal | str,
    user: User,
    reason: str = "",
) -> StockReservation:
    _check_member(requirement, reservation, user)
    if operation == "release":
        return reservations.release(reservation=reservation, quantity=quantity)
    if operation == "return":
        return reservations.return_to_stock(reservation=reservation, quantity=quantity, user=user)
    if operation not in {"scrap", "quarantine"}:
        raise reservations.reservation_conflict("Неизвестная операция с резервом.")
    return reservations.dispose(
        reservation=reservation,
        quantity=quantity,
        user=user,
        reason=reason,
        quarantine=operation == "quarantine",
    )


@transaction.atomic
def reserve_and_use(
    *,
    requirement: RepairPartRequirement,
    user: User,
    price: Decimal | str | None,
    quantity: Decimal | str,
    lot: StockLot | None = None,
    warehouse: Warehouse | None = None,
    location: StorageLocation | None = None,
    condition: str | None = None,
):
    result = reserve_for_requirement(
        requirement=requirement,
        user=user,
        quantity=quantity,
        lot=lot,
        warehouse=warehouse,
        location=location,
        condition=condition,
    )
    rows = []
    for reservation in result:
        issued = give_out(
            requirement=requirement,
            reservation=reservation,
            quantity=reservation.quantity,
            user=user,
        )
        _, row = use(
            requirement=requirement,
            reservation=issued,
            quantity=reservation.quantity,
            user=user,
            price=price,
        )
        rows.append(row)
    return rows


def check_no_unresolved_parts(order: RepairOrder, user: User, **_context: object) -> None:
    if order_reservations(order).filter(Q(reserved__gt=0) | Q(issued__gt=0)).exists():
        raise reservations.reservation_conflict(
            "Завершите работу с запчастями: снимите резерв и оформите расход, возврат или брак.",
        )


def check_no_issued_parts(order: RepairOrder, user: User, **_context: object) -> None:
    if order_reservations(order).filter(issued__gt=0).exists():
        raise reservations.reservation_conflict(
            "Перед отменой верните выданные детали или оформите брак."
        )


def _cancel(requirements, rows, user):
    active = list(rows.filter(reserved__gt=0).order_by("lot_id", "pk"))
    stock.lock_lots(row.lot_id for row in active)
    for row in active:
        reservations.release(reservation=row, quantity=row.reserved)
    requirements.filter(cancelled_at__isnull=True).update(
        cancelled_at=timezone.now(),
        cancelled_by=user,
        updated_at=timezone.now(),
    )


@transaction.atomic
def cancel_requirement(*, requirement: RepairPartRequirement, user: User) -> RepairPartRequirement:
    _active_requirement(requirement, user)
    rows = StockReservation.objects.filter(document_ref=requirement_ref(requirement))
    if rows.filter(issued__gt=0).exists():
        raise reservations.reservation_conflict("Сначала обработайте выданные детали.")
    _cancel(RepairPartRequirement.objects.filter(pk=requirement.pk), rows, user)
    requirement.refresh_from_db()
    return requirement


def cancel_for_failed_order(*, order: RepairOrder, user: User) -> None:
    """Вызывается после блокировки заказа и проверки отсутствия выданных деталей."""
    _cancel(order.part_requirements.all(), order_reservations(order), user)
