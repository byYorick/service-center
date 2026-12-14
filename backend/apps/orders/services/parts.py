from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, TypedDict

from django.db import transaction

from apps.clients.models import Warehouse, WarehouseKind
from apps.common.exceptions import BusinessRuleViolation
from apps.orders.models import OrderPart
from apps.orders.services.orders import check_reduced_total, lock_editable_order
from apps.warehouse.models import LotSource, MovementKind, StockLot
from apps.warehouse.repair_catalog_models import AlternativeStatus, PartAlternative
from apps.warehouse.services import reservations
from apps.warehouse.services import stock as stock_service
from apps.warehouse.services.consignment import ForeignPartInOrder, lot_owner_client

if TYPE_CHECKING:
    from collections.abc import Sequence

    from apps.accounts.models import User
    from apps.orders.models import RepairOrder
    from apps.warehouse.models import Part, StockReservation


class PartItemInput(TypedDict, total=False):
    quantity: Decimal | str
    lot: StockLot | None
    part: Part | None
    warehouse: Warehouse | None
    price: Decimal | str | None


def _as_money(value: Decimal | str, *, field: str) -> Decimal:
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    if amount < Decimal("0"):
        raise BusinessRuleViolation(
            "Сумма не может быть отрицательной",
            code="negative_amount",
            rule="",
            fields={field: ["Значение должно быть ≥ 0"]},
        )
    return amount


def default_warehouse() -> Warehouse:
    return Warehouse.objects.get(kind=WarehouseKind.SERVICE_MAIN)


def default_consignment_warehouse() -> Warehouse:
    return Warehouse.objects.get(kind=WarehouseKind.CONSIGNMENT_ZONE)


def _resolve_price(*, lot: StockLot, price: Decimal | str | None) -> Decimal:
    if price is not None:
        return _as_money(price, field="price")
    if lot.sale_price is not None:
        return lot.sale_price
    return lot.part.sale_price


def order_part_ref(order_part: OrderPart) -> str:
    return f"orderpart:{order_part.pk}"


def _is_consignment_lot(lot: StockLot) -> bool:
    return lot.source == LotSource.CLIENT


def _ensure_consignment_owner(*, lot: StockLot, order: RepairOrder) -> None:
    """BR-10: давальческая партия только в заказ своего клиента."""
    owner = lot_owner_client(lot=lot)
    if owner is None or owner.pk != order.client_id:
        raise ForeignPartInOrder()


def record_part(
    *,
    order: RepairOrder,
    lot: StockLot,
    quantity: Decimal,
    warehouse: Warehouse,
    price: Decimal | str | None,
    reservation: StockReservation | None = None,
) -> OrderPart:
    is_consignment = _is_consignment_lot(lot)
    if is_consignment:
        # BR-10 / BR-11: чужой клиент — отказ; цена и себестоимость принудительно 0.
        if reservation is None:
            _ensure_consignment_owner(lot=lot, order=order)
        line_price = Decimal("0.00")
        unit_cost = Decimal("0.00")
    else:
        line_price = _resolve_price(lot=lot, price=price)
        unit_cost = lot.unit_cost

    return OrderPart.objects.create(
        order=order,
        reservation=reservation,
        lot=lot,
        quantity=quantity,
        price=line_price,
        unit_cost=unit_cost,
        is_consignment=is_consignment,
        warehouse=warehouse,
    )


def _issue_one(
    *,
    order: RepairOrder,
    lot: StockLot,
    quantity: Decimal,
    warehouse: Warehouse,
    price: Decimal | str | None,
    user: User,
) -> OrderPart:
    order_part = record_part(
        order=order,
        lot=lot,
        quantity=quantity,
        warehouse=warehouse,
        price=price,
    )
    stock_service.issue(
        lot=lot,
        warehouse=warehouse,
        quantity=quantity,
        kind=MovementKind.ORDER_OUT,
        document_ref=order_part_ref(order_part),
        user=user,
        owner=order.client if order_part.is_consignment else None,
    )
    return order_part


@transaction.atomic
def add_part(
    *,
    order: RepairOrder,
    quantity: Decimal | str,
    user: User,
    lot: StockLot | None = None,
    part: Part | None = None,
    warehouse: Warehouse | None = None,
    price: Decimal | str | None = None,
) -> list[OrderPart]:
    """Списание запчасти в заказ через stock.issue (AR-02). Без lot — FIFO по номенклатуре."""
    order = lock_editable_order(order=order, user=user)
    qty = stock_service.positive_quantity(quantity)

    if lot is not None and _is_consignment_lot(lot):
        wh = warehouse or default_consignment_warehouse()
        return [
            _issue_one(
                order=order,
                lot=lot,
                quantity=qty,
                warehouse=wh,
                price=price,
                user=user,
            )
        ]

    wh = warehouse or default_warehouse()
    if lot is not None:
        return [
            _issue_one(
                order=order,
                lot=lot,
                quantity=qty,
                warehouse=wh,
                price=price,
                user=user,
            )
        ]

    if part is None:
        raise BusinessRuleViolation(
            "Укажите партию или номенклатуру для FIFO",
            code="lot_or_part_required",
            rule="",
            fields={"lot": ["Укажите партию или номенклатуру"]},
        )

    # Давальческие на consignment_zone — только партии владельца заказа (BR-10).
    owner = order.client if wh.kind == WarehouseKind.CONSIGNMENT_ZONE else None
    allocations = stock_service.pick_lots_fifo(
        part=part,
        warehouse=wh,
        quantity=qty,
        owner=owner,
        for_update=True,
    )
    created: list[OrderPart] = []
    for allocation in allocations:
        created.append(
            _issue_one(
                order=order,
                lot=allocation.lot,
                quantity=allocation.quantity,
                warehouse=wh,
                price=price,
                user=user,
            )
        )
    return created


@transaction.atomic
def add_parts(
    *,
    order: RepairOrder,
    items: Sequence[PartItemInput],
    user: User,
) -> list[OrderPart]:
    """Пакетное списание запчастей в одной транзакции (all-or-nothing)."""
    if not items:
        raise BusinessRuleViolation(
            "Добавьте хотя бы одну позицию",
            code="items_required",
            rule="",
            fields={"items": ["Добавьте хотя бы одну позицию"]},
        )
    order = lock_editable_order(order=order, user=user)
    candidates = {item["lot"].pk for item in items if item.get("lot") is not None}
    part_ids = {
        item["part"].pk
        for item in items
        if item.get("part") is not None and item.get("lot") is None
    }
    if part_ids:
        candidates.update(
            StockLot.objects.filter(part_id__in=part_ids).values_list("pk", flat=True)
        )
    stock_service.lock_lots(candidates)
    created: list[OrderPart] = []
    for item in items:
        created.extend(
            add_part(
                order=order,
                quantity=item["quantity"],
                user=user,
                lot=item.get("lot"),
                part=item.get("part"),
                warehouse=item.get("warehouse"),
                price=item.get("price"),
            )
        )
    return created


@transaction.atomic
def remove_part(*, order_part: OrderPart, user: User) -> None:
    order = lock_editable_order(order=order_part.order, user=user)
    current = OrderPart.objects.filter(pk=order_part.pk).first()
    if current is None:
        return
    order_part = current
    if order_part.reservation_id is not None:
        from apps.orders.services.requirements import ACTIVE_STATUSES

        if order.status not in ACTIVE_STATUSES:
            raise reservations.reservation_conflict("Заказ завершил этап работы с запчастями.")
        reservations.undo_consume(
            reservation=order_part.reservation,
            quantity=order_part.quantity,
            user=user,
            document_ref=order_part_ref(order_part),
        )
        order_part.delete()
        check_reduced_total(order=order)
        return
    owner = order_part.order.client if order_part.is_consignment else None
    stock_service.restore_issued(
        lot=order_part.lot,
        warehouse=order_part.warehouse,
        original_kind=MovementKind.ORDER_OUT,
        original_ref=order_part_ref(order_part),
        kind=MovementKind.ORDER_RETURN,
        document_ref=order_part_ref(order_part),
        user=user,
        owner=owner,
    )
    order_part.delete()
    check_reduced_total(order=order)


@transaction.atomic
def set_used_alternative(
    *, order_part: OrderPart, user: User, alternative_id: int | None
) -> OrderPart:
    order = lock_editable_order(order=order_part.order, user=user)
    if alternative_id is not None:
        alternative = (
            PartAlternative.objects.select_for_update()
            .filter(
                pk=alternative_id,
                status__in=(AlternativeStatus.VERIFIED, AlternativeStatus.CONDITIONAL),
                replacement_id=order_part.lot.part_id,
            )
            .first()
        )
        if alternative is None or alternative.board_id not in {None, order.board_revision_id}:
            raise BusinessRuleViolation(
                "Укажите проверенный аналог, применимый к детали и плате этого ремонта.",
                code="alternative_not_applicable",
                rule="D05",
                fields={"alternative": ["Аналог неприменим."]},
            )
    row = OrderPart.objects.filter(pk=order_part.pk, order=order).first()
    if row is None:
        raise BusinessRuleViolation(
            "Позиция запчасти уже удалена.", code="order_part_not_found", rule="", status_code=404
        )
    if row.alternative_id != alternative_id:
        row.alternative_id = alternative_id
        row.save(update_fields=("alternative", "updated_at"))
    return row
