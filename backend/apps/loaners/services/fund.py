"""Постановка единиц в фонд и списание. Ремонт — apps.loaners.services.repairs (BR-27)."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import transaction

from apps.clients.models import Warehouse
from apps.clients.selectors import service_main_warehouse
from apps.common.exceptions import BusinessRuleViolation
from apps.common.services.amounts import non_negative_money
from apps.finance.models import ZERO_MONEY
from apps.loaners.models import LoanerItem, LoanerItemState, LoanerOrigin
from apps.printing.services import barcode as barcode_service
from apps.warehouse.models import LotCondition, LotSource, StockLot
from apps.warehouse.services import stock as stock_service

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.orders.models import RepairOrder
    from apps.warehouse.models import Part

logger = logging.getLogger(__name__)


def _assign_barcode(item: LoanerItem) -> None:
    barcode_service.assign_if_empty(item)


@transaction.atomic
def create_item(
    *,
    part: Part,
    inventory_no: str,
    exchange_price: Decimal | str,
    acquired_cost: Decimal | str,
    origin: str,
    user: User,
    serial_number: str = "",
    condition: str = LotCondition.USED,
    origin_order: RepairOrder | None = None,
    source_lot: StockLot | None = None,
    source_warehouse: Warehouse | None = None,
) -> LoanerItem:
    """Постановка единицы в фонд: закупка, обменный фонд или списание со склада."""
    inv = inventory_no.strip()
    if not inv:
        raise BusinessRuleViolation(
            "Укажите инвентарный номер",
            code="inventory_no_required",
            rule="",
            fields={"inventory_no": ["Обязательное поле"]},
        )
    if origin not in LoanerOrigin.values:
        raise BusinessRuleViolation(
            "Неизвестный источник поступления",
            code="invalid_loaner_origin",
            rule="",
            fields={"origin": ["Выберите purchase, exchange или own_stock"]},
        )
    if condition not in LotCondition.values:
        raise BusinessRuleViolation(
            "Неизвестное состояние",
            code="invalid_lot_condition",
            rule="",
            fields={"condition": ["Выберите допустимое состояние"]},
        )

    price = non_negative_money(exchange_price, field="exchange_price")
    cost = non_negative_money(acquired_cost, field="acquired_cost")

    if origin == LoanerOrigin.OWN_STOCK:
        if source_lot is None:
            raise BusinessRuleViolation(
                "Для постановки из остатков укажите партию",
                code="source_lot_required",
                rule="",
                fields={"source_lot": ["Обязательное поле для own_stock"]},
            )
        source_lot = StockLot.objects.select_for_update().get(pk=source_lot.pk)
        if source_lot.part_id != part.pk or source_lot.source == LotSource.CLIENT:
            raise BusinessRuleViolation(
                "Выберите собственную партию указанной номенклатуры.",
                code="loaner_source_lot_invalid",
                rule="BR-21",
                fields={"source_lot_id": ["Проверьте номенклатуру и владельца партии"]},
            )
        cost = source_lot.unit_cost

    item = LoanerItem.objects.create(
        part=part,
        inventory_no=inv,
        serial_number=serial_number.strip(),
        condition=condition,
        state=LoanerItemState.IN_FUND,
        exchange_price=price,
        acquired_cost=cost,
        invested_cost=ZERO_MONEY,
        origin=origin,
        origin_order=origin_order,
    )
    _assign_barcode(item)

    if origin == LoanerOrigin.OWN_STOCK and source_lot is not None:
        warehouse = source_warehouse or service_main_warehouse()
        # Списание со склада сервиса в пользу поэкземплярного фонда (AR-02).
        stock_service.write_off(
            lot=source_lot,
            warehouse=warehouse,
            quantity=Decimal("1"),
            reason="Постановка в подменный фонд",
            document_ref=f"loaneritem:{item.pk}",
            user=user,
        )

    logger.info(
        "loaner.create_item id=%s origin=%s inventory=%s user=%s",
        item.pk,
        origin,
        inv,
        getattr(user, "pk", None),
    )
    return item


@transaction.atomic
def write_off(*, item: LoanerItem, reason: str, user: User) -> LoanerItem:
    """Списание единицы фонда (без движений склада — учёт поэкземплярный)."""
    reason_clean = reason.strip()
    if not reason_clean:
        raise BusinessRuleViolation(
            "Для списания обязательна причина",
            code="write_off_reason_required",
            rule="",
            fields={"reason": ["Укажите причину списания"]},
        )
    locked = LoanerItem.objects.select_for_update().get(pk=item.pk)
    blocked = (
        LoanerItemState.AT_CLIENT,
        LoanerItemState.SOLD,
        LoanerItemState.WRITTEN_OFF,
    )
    if locked.state in blocked:
        raise BusinessRuleViolation(
            "Нельзя списать единицу в текущем состоянии",
            code="loaner_cannot_write_off",
            rule="",
            fields={"item": [f"Текущее состояние: {locked.get_state_display()}"]},
        )
    locked.state = LoanerItemState.WRITTEN_OFF
    locked.save(update_fields=["state", "updated_at"])
    logger.info(
        "loaner.write_off item=%s reason=%s user=%s",
        locked.pk,
        reason_clean,
        getattr(user, "pk", None),
    )
    return locked
