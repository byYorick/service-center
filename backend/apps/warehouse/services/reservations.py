from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.warehouse.models import (
    MovementKind,
    StockReservation,
    StorageLocation,
    StorageLocationKind,
)
from apps.warehouse.services import stock
from apps.warehouse.services.storage_locations import invalid_location, system_location

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.clients.models import Client, Warehouse
    from apps.warehouse.models import StockLot


def reservation_conflict(detail: str) -> BusinessRuleViolation:
    return BusinessRuleViolation(
        detail,
        code="reservation_conflict",
        rule="D02",
        fields={"quantity": [detail]},
        status_code=409,
    )


@transaction.atomic
def reserve(
    *,
    lot: StockLot,
    warehouse: Warehouse,
    owner: Client | None,
    quantity: Decimal | str,
    user: User,
    document_ref: str,
    location: StorageLocation | None = None,
) -> list[StockReservation]:
    qty = stock.positive_quantity(quantity)
    stock.lock_lots([lot.pk])
    allocations = stock.allocate_locations(
        lot=lot,
        warehouse=warehouse,
        owner=owner,
        quantity=qty,
        location=location,
        available_only=True,
    )
    return StockReservation.objects.bulk_create(
        [
            StockReservation(
                document_ref=document_ref,
                lot=lot,
                owner=owner,
                created_by=user,
                location_id=location_id,
                quantity=amount,
                reserved=amount,
            )
            for location_id, amount in allocations
        ]
    )


def _locked(reservation: StockReservation) -> StockReservation:
    stock.lock_lots([reservation.lot_id])
    return StockReservation.objects.select_for_update().get(pk=reservation.pk)


def _transition(
    reservation: StockReservation,
    source: str,
    target: str,
    quantity: Decimal | str,
) -> Decimal:
    qty = stock.positive_quantity(quantity)
    remaining = getattr(reservation, source)
    if remaining < qty:
        raise reservation_conflict(f"Операция доступна на количество до {remaining}.")
    setattr(reservation, source, remaining - qty)
    setattr(reservation, target, getattr(reservation, target) + qty)
    reservation.save(update_fields=[source, target, "repair_location", "updated_at"])
    return qty


@transaction.atomic
def give_out(
    *,
    reservation: StockReservation,
    target: StorageLocation,
    quantity: Decimal | str,
    user: User,
) -> StockReservation:
    reservation = _locked(reservation)
    if (
        target.kind != StorageLocationKind.REPAIR
        or target.warehouse_id != reservation.location.warehouse_id
        or reservation.repair_location_id not in (None, target.pk)
    ):
        raise invalid_location("Выберите зону ремонта этого резерва на исходном складе.")
    reservation.repair_location = target
    qty = _transition(reservation, "reserved", "issued", quantity)
    stock.move_reserved(
        reservation=reservation,
        from_location=reservation.location,
        to_location=target,
        quantity=qty,
        user=user,
        comment="Выдача запчасти в зону ремонта",
    )
    return reservation


@transaction.atomic
def release(*, reservation: StockReservation, quantity: Decimal | str) -> StockReservation:
    reservation = _locked(reservation)
    _transition(reservation, "reserved", "released", quantity)
    return reservation


@transaction.atomic
def consume(
    *,
    reservation: StockReservation,
    quantity: Decimal | str,
    user: User,
    document_ref: str,
) -> StockReservation:
    reservation = _locked(reservation)
    qty = _transition(reservation, "issued", "used", quantity)
    stock.spend_issued(
        reservation=reservation,
        quantity=qty,
        kind=MovementKind.ORDER_OUT,
        document_ref=document_ref,
        user=user,
    )
    return reservation


@transaction.atomic
def undo_consume(
    *,
    reservation: StockReservation,
    quantity: Decimal,
    user: User,
    document_ref: str,
) -> None:
    reservation = _locked(reservation)
    _transition(reservation, "used", "issued", quantity)
    stock.restore_issued(
        lot=reservation.lot,
        warehouse=reservation.location.warehouse,
        owner=reservation.owner,
        original_ref=document_ref,
        original_kind=MovementKind.ORDER_OUT,
        kind=MovementKind.ORDER_RETURN,
        document_ref=document_ref,
        user=user,
    )


@transaction.atomic
def return_to_stock(
    *,
    reservation: StockReservation,
    quantity: Decimal | str,
    user: User,
) -> StockReservation:
    reservation = _locked(reservation)
    qty = _transition(reservation, "issued", "returned", quantity)
    stock.move_reserved(
        reservation=reservation,
        from_location=reservation.repair_location,
        to_location=reservation.location,
        quantity=qty,
        user=user,
        comment="Возврат неиспользованной запчасти",
    )
    return reservation


@transaction.atomic
def dispose(
    *,
    reservation: StockReservation,
    quantity: Decimal | str,
    user: User,
    reason: str,
    quarantine: bool,
) -> StockReservation:
    comment = reason.strip()
    if not comment:
        raise BusinessRuleViolation(
            "Укажите причину брака.",
            code="defect_reason_required",
            rule="D02",
            fields={"reason": ["Укажите причину"]},
        )
    reservation = _locked(reservation)
    qty = _transition(reservation, "issued", "scrapped", quantity)
    if quarantine:
        target = system_location(reservation.location.warehouse, StorageLocationKind.QUARANTINE)
        stock.move_reserved(
            reservation=reservation,
            from_location=reservation.repair_location,
            to_location=target,
            quantity=qty,
            user=user,
            comment=comment,
        )
    else:
        stock.spend_issued(
            reservation=reservation,
            quantity=qty,
            kind=MovementKind.WRITE_OFF,
            document_ref=f"stockreservation:{reservation.pk}",
            user=user,
            comment=comment,
        )
    return reservation
