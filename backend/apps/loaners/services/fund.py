"""Постановка единиц в фонд, восстановление и списание (BR-27)."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import transaction

from apps.clients.models import Warehouse, WarehouseKind
from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import ZERO_MONEY
from apps.loaners.models import LoanerItem, LoanerItemState, LoanerOrigin
from apps.warehouse.models import LotCondition
from apps.warehouse.services import stock as stock_service

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.orders.models import RepairOrder
    from apps.warehouse.models import Part, StockLot

logger = logging.getLogger(__name__)

_LOANER_BARCODE_PREFIX = "3"


def _as_money(value: Decimal | str, *, field: str) -> Decimal:
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    if amount < ZERO_MONEY:
        raise BusinessRuleViolation(
            "Сумма не может быть отрицательной",
            code="negative_amount",
            rule="",
            fields={field: ["Значение должно быть ≥ 0"]},
        )
    return amount


def _assign_barcode(item: LoanerItem) -> None:
    # BR-43: тип объекта «подменная единица» — префикс 3. TODO(слой 12): единый сервис.
    if item.barcode:
        return
    item.barcode = f"{_LOANER_BARCODE_PREFIX}{item.pk:011d}"
    item.save(update_fields=["barcode", "updated_at"])


def _service_main() -> Warehouse:
    return Warehouse.objects.get(kind=WarehouseKind.SERVICE_MAIN)


def _ensure_state(item: LoanerItem, *, expected: str, code: str, detail: str) -> LoanerItem:
    locked = LoanerItem.objects.select_for_update().get(pk=item.pk)
    if locked.state != expected:
        logger.info(
            "loaner_state_blocked item=%s state=%s expected=%s",
            locked.pk,
            locked.state,
            expected,
        )
        raise BusinessRuleViolation(
            detail,
            code=code,
            rule="",
            fields={"item": [f"Текущее состояние: {locked.get_state_display()}"]},
        )
    return locked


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

    price = _as_money(exchange_price, field="exchange_price")
    cost = _as_money(acquired_cost, field="acquired_cost")

    if origin == LoanerOrigin.OWN_STOCK:
        if source_lot is None:
            raise BusinessRuleViolation(
                "Для постановки из остатков укажите партию",
                code="source_lot_required",
                rule="",
                fields={"source_lot": ["Обязательное поле для own_stock"]},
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
        warehouse = source_warehouse or _service_main()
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
def send_to_repair(*, item: LoanerItem, user: User) -> LoanerItem:
    """Перевод единицы на восстановление."""
    locked = _ensure_state(
        item,
        expected=LoanerItemState.IN_FUND,
        code="loaner_not_in_fund",
        detail="На восстановление можно отправить только единицу из фонда",
    )
    locked.state = LoanerItemState.REPAIRING
    locked.save(update_fields=["state", "updated_at"])
    logger.info(
        "loaner.send_to_repair item=%s user=%s",
        locked.pk,
        getattr(user, "pk", None),
    )
    return locked


@transaction.atomic
def return_from_repair(
    *,
    item: LoanerItem,
    invested_cost: Decimal | str,
    user: User,
) -> LoanerItem:
    """Возврат из восстановления с накоплением invested_cost (BR-27)."""
    locked = _ensure_state(
        item,
        expected=LoanerItemState.REPAIRING,
        code="loaner_not_repairing",
        detail="Единица не находится на восстановлении",
    )
    add = _as_money(invested_cost, field="invested_cost")
    # BR-27: накопление вложений из списанных партий и работ.
    locked.invested_cost = locked.invested_cost + add
    locked.state = LoanerItemState.IN_FUND
    locked.save(update_fields=["invested_cost", "state", "updated_at"])
    logger.info(
        "loaner.return_from_repair item=%s add=%s total=%s user=%s",
        locked.pk,
        add,
        locked.invested_cost,
        getattr(user, "pk", None),
    )
    return locked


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
