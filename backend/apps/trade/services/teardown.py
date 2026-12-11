"""Разборка доноров: черновик, распределение себестоимости, проведение (BR-03, 37, 38)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.clients.models import Warehouse, WarehouseKind
from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import ZERO_MONEY
from apps.loaners.models import LoanerItem, LoanerItemState
from apps.loaners.services import fund as loaner_fund
from apps.trade.models import Teardown, TeardownItem, TeardownStatus
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import LotCondition, LotSource, MovementKind, StockLot, StockMovement
from apps.warehouse.services import stock as stock_service

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.warehouse.models import Part

logger = logging.getLogger(__name__)

_MONEY_QUANT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class AllocationLine:
    item_id: int
    part_id: int
    quantity: Decimal
    estimated_value: Decimal
    allocated_cost: Decimal
    unit_cost: Decimal
    is_scrap: bool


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


def _as_positive_quantity(value: Decimal | str) -> Decimal:
    qty = value if isinstance(value, Decimal) else Decimal(str(value))
    if qty <= Decimal("0"):
        raise BusinessRuleViolation(
            "Количество должно быть больше нуля",
            code="non_positive_quantity",
            rule="",
            fields={"quantity": ["Укажите количество больше нуля"]},
        )
    return qty


def _document_ref(teardown: Teardown) -> str:
    return f"teardown:{teardown.pk}"


def _service_main() -> Warehouse:
    return Warehouse.objects.get(kind=WarehouseKind.SERVICE_MAIN)


def _ensure_draft(teardown: Teardown) -> None:
    if teardown.status != TeardownStatus.DRAFT:
        raise BusinessRuleViolation(
            "Проведённый документ неизменяем",
            code="teardown_not_draft",
            rule="AR-08",
            fields={"status": ["Документ уже проведён или отменён"]},
        )


def _ensure_posted(teardown: Teardown) -> None:
    if teardown.status != TeardownStatus.POSTED:
        raise BusinessRuleViolation(
            "Операция допустима только для проведённой разборки",
            code="teardown_not_posted",
            rule="",
            fields={"status": ["Документ не в статусе «проведена»"]},
        )


def _unit_cost_from_allocated(*, allocated_cost: Decimal, quantity: Decimal) -> Decimal:
    # allocated_cost — доля строки; в партии хранится себестоимость единицы (BR-03).
    return (allocated_cost / quantity).quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)


def compute_allocation(
    *,
    source_cost: Decimal,
    items: list[TeardownItem],
) -> list[AllocationLine]:
    """Пропорциональное распределение с доводкой копеек (BR-37, CS-15)."""
    if not items:
        return []

    total_estimate = sum((item.estimated_value for item in items), ZERO_MONEY)
    if total_estimate == ZERO_MONEY:
        if source_cost != ZERO_MONEY:
            raise BusinessRuleViolation(
                "Нельзя распределить положительную себестоимость донора "
                "при нулевых оценках всех позиций",
                code="teardown_no_positive_estimate",
                rule="BR-37",
                fields={"items": ["Укажите ненулевую оценку хотя бы одной позиции"]},
            )
        return [
            AllocationLine(
                item_id=item.pk,
                part_id=item.part_id,
                quantity=item.quantity,
                estimated_value=item.estimated_value,
                allocated_cost=ZERO_MONEY,
                unit_cost=ZERO_MONEY,
                is_scrap=True,
            )
            for item in items
        ]

    # Сначала округление по позициям; остаток — на строку с наибольшей оценкой (BR-37).
    provisional: dict[int, Decimal] = {}
    for item in items:
        if item.estimated_value == ZERO_MONEY:
            provisional[item.pk] = ZERO_MONEY
            continue
        share = (source_cost * item.estimated_value / total_estimate).quantize(
            _MONEY_QUANT,
            rounding=ROUND_HALF_UP,
        )
        provisional[item.pk] = share

    allocated_sum = sum(provisional.values(), ZERO_MONEY)
    remainder = source_cost - allocated_sum
    if remainder != ZERO_MONEY:
        target = max(
            (item for item in items if item.estimated_value > ZERO_MONEY),
            key=lambda item: (item.estimated_value, item.pk),
        )
        provisional[target.pk] = provisional[target.pk] + remainder

    lines: list[AllocationLine] = []
    for item in items:
        allocated = provisional[item.pk]
        is_scrap = item.estimated_value == ZERO_MONEY
        unit_cost = (
            ZERO_MONEY
            if is_scrap
            else _unit_cost_from_allocated(allocated_cost=allocated, quantity=item.quantity)
        )
        lines.append(
            AllocationLine(
                item_id=item.pk,
                part_id=item.part_id,
                quantity=item.quantity,
                estimated_value=item.estimated_value,
                allocated_cost=allocated,
                unit_cost=unit_cost,
                is_scrap=is_scrap,
            )
        )

    # Контроль сходимости до копейки (CS-15).
    total_allocated = sum((line.allocated_cost for line in lines), ZERO_MONEY)
    if total_allocated != source_cost:
        raise BusinessRuleViolation(
            "Сумма распределённой себестоимости не равна себестоимости донора",
            code="teardown_allocation_mismatch",
            rule="BR-37",
        )
    return lines


def preview_allocation(*, teardown: Teardown) -> list[AllocationLine]:
    """Расчёт распределения до проведения (для allocation-preview)."""
    items = list(teardown.items.select_related("part").order_by("id"))
    return compute_allocation(source_cost=teardown.source_cost, items=items)


def _resolve_source_cost(
    *,
    source_lot: StockLot | None,
    source_loaner_item: LoanerItem | None,
) -> Decimal:
    if source_lot is not None and source_loaner_item is not None:
        raise BusinessRuleViolation(
            "Укажите ровно один источник: партию или подменную единицу",
            code="teardown_source_xor",
            rule="",
            fields={
                "source_lot": ["Заполните только одно поле"],
                "source_loaner_item": ["Заполните только одно поле"],
            },
        )
    if source_lot is None and source_loaner_item is None:
        raise BusinessRuleViolation(
            "Укажите источник разборки: партию или подменную единицу",
            code="teardown_source_required",
            rule="",
            fields={
                "source_lot": ["Обязательно одно из полей"],
                "source_loaner_item": ["Обязательно одно из полей"],
            },
        )

    if source_lot is not None:
        # План слоя 11: для партии source_cost = unit_cost (донор обычно qty=1).
        return _as_money(source_lot.unit_cost, field="source_cost")

    assert source_loaner_item is not None
    return _as_money(
        source_loaner_item.acquired_cost + source_loaner_item.invested_cost,
        field="source_cost",
    )


def _assert_source_available(
    *,
    source_lot: StockLot | None,
    source_loaner_item: LoanerItem | None,
) -> None:
    warehouse = _service_main()
    if source_lot is not None:
        lot = StockLot.objects.select_for_update().get(pk=source_lot.pk)
        balance = stock_selectors.lot_balance(lot, warehouse=warehouse, owner=None)
        if balance <= Decimal("0"):
            raise BusinessRuleViolation(
                "У партии-донора нет остатка на основном складе",
                code="teardown_source_empty",
                rule="BR-38",
                fields={"source_lot": ["Остаток должен быть больше нуля"]},
            )
        return

    assert source_loaner_item is not None
    item = LoanerItem.objects.select_for_update().get(pk=source_loaner_item.pk)
    if item.state not in (LoanerItemState.IN_FUND, LoanerItemState.REPAIRING):
        raise BusinessRuleViolation(
            "Подменную единицу можно разобрать только из фонда или с восстановления",
            code="teardown_loaner_unavailable",
            rule="BR-38",
            fields={"source_loaner_item": [f"Текущее состояние: {item.get_state_display()}"]},
        )


@transaction.atomic
def create_draft(
    *,
    user: User,
    source_lot: StockLot | None = None,
    source_loaner_item: LoanerItem | None = None,
    date_value: date | None = None,
    comment: str = "",
) -> Teardown:
    source_cost = _resolve_source_cost(
        source_lot=source_lot,
        source_loaner_item=source_loaner_item,
    )
    _assert_source_available(
        source_lot=source_lot,
        source_loaner_item=source_loaner_item,
    )
    teardown = Teardown.objects.create(
        created_by=user,
        date=date_value or timezone.localdate(),
        comment=comment.strip(),
        source_lot=source_lot,
        source_loaner_item=source_loaner_item,
        source_cost=source_cost,
        status=TeardownStatus.DRAFT,
    )
    logger.info(
        "teardown.create_draft id=%s lot=%s loaner=%s cost=%s user=%s",
        teardown.pk,
        getattr(source_lot, "pk", None),
        getattr(source_loaner_item, "pk", None),
        source_cost,
        getattr(user, "pk", None),
    )
    return teardown


@transaction.atomic
def update_draft(
    *,
    teardown: Teardown,
    date_value: date | None = None,
    comment: str | None = None,
) -> Teardown:
    """Обновление шапки черновика (дата, комментарий)."""
    teardown = Teardown.objects.select_for_update().get(pk=teardown.pk)
    _ensure_draft(teardown)
    fields: list[str] = ["updated_at"]
    if date_value is not None:
        teardown.date = date_value
        fields.append("date")
    if comment is not None:
        teardown.comment = comment.strip()
        fields.append("comment")
    teardown.save(update_fields=fields)
    return teardown


@transaction.atomic
def add_item(
    *,
    teardown: Teardown,
    part: Part,
    quantity: Decimal | str,
    estimated_value: Decimal | str,
) -> TeardownItem:
    teardown = Teardown.objects.select_for_update().get(pk=teardown.pk)
    _ensure_draft(teardown)
    qty = _as_positive_quantity(quantity)
    estimate = _as_money(estimated_value, field="estimated_value")
    item = TeardownItem.objects.create(
        teardown=teardown,
        part=part,
        quantity=qty,
        estimated_value=estimate,
    )
    return item


@transaction.atomic
def update_item(
    *,
    teardown: Teardown,
    item: TeardownItem,
    quantity: Decimal | str | None = None,
    estimated_value: Decimal | str | None = None,
) -> TeardownItem:
    teardown = Teardown.objects.select_for_update().get(pk=teardown.pk)
    _ensure_draft(teardown)
    if item.teardown_id != teardown.pk:
        raise BusinessRuleViolation(
            "Позиция не принадлежит этой разборке",
            code="teardown_item_mismatch",
            rule="",
            fields={"item": ["Неверная позиция"]},
        )
    locked = TeardownItem.objects.select_for_update().get(pk=item.pk)
    fields: list[str] = ["updated_at"]
    if quantity is not None:
        locked.quantity = _as_positive_quantity(quantity)
        fields.append("quantity")
    if estimated_value is not None:
        locked.estimated_value = _as_money(estimated_value, field="estimated_value")
        fields.append("estimated_value")
    locked.save(update_fields=fields)
    return locked


@transaction.atomic
def remove_item(*, teardown: Teardown, item: TeardownItem) -> None:
    teardown = Teardown.objects.select_for_update().get(pk=teardown.pk)
    _ensure_draft(teardown)
    if item.teardown_id != teardown.pk:
        raise BusinessRuleViolation(
            "Позиция не принадлежит этой разборке",
            code="teardown_item_mismatch",
            rule="",
            fields={"item": ["Неверная позиция"]},
        )
    item.delete()


@transaction.atomic
def delete_draft(*, teardown: Teardown) -> None:
    teardown = Teardown.objects.select_for_update().get(pk=teardown.pk)
    _ensure_draft(teardown)
    teardown.items.all().delete()
    teardown.delete()


def _create_result_lot(
    *,
    item: TeardownItem,
    unit_cost: Decimal,
    teardown: Teardown,
    user: User,
    warehouse: Warehouse,
    is_scrap: bool,
) -> None:
    ref = _document_ref(teardown)
    lot = stock_service.create_lot(
        part=item.part,
        condition=LotCondition.USED,
        unit_cost=unit_cost,
        source=LotSource.TEARDOWN,
        source_ref=ref,
        note=f"Разборка #{teardown.pk}",
    )
    stock_service.receive(
        lot=lot,
        warehouse=warehouse,
        quantity=item.quantity,
        kind=MovementKind.TEARDOWN_IN,
        document_ref=ref,
        user=user,
        owner=None,
    )
    if is_scrap:
        # Неликвид: приход с нулевой оценкой сразу списывается (план 11).
        stock_service.write_off(
            lot=lot,
            warehouse=warehouse,
            quantity=item.quantity,
            reason=f"Неликвид разборки #{teardown.pk}",
            document_ref=ref,
            user=user,
            owner=None,
        )
    item.lot = lot
    item.save(update_fields=["lot", "updated_at"])


def _write_off_donor(*, teardown: Teardown, user: User) -> None:
    """Списание донора полностью (BR-38)."""
    ref = _document_ref(teardown)
    warehouse = _service_main()

    if teardown.source_lot_id is not None:
        lot = StockLot.objects.select_for_update().get(pk=teardown.source_lot_id)
        balance = stock_selectors.lot_balance(lot, warehouse=warehouse, owner=None)
        if balance <= Decimal("0"):
            raise BusinessRuleViolation(
                "У партии-донора нет остатка для списания",
                code="teardown_source_empty",
                rule="BR-38",
                fields={"source_lot": ["Остаток должен быть больше нуля"]},
            )
        stock_service.issue(
            lot=lot,
            warehouse=warehouse,
            quantity=balance,
            kind=MovementKind.TEARDOWN_OUT,
            document_ref=ref,
            user=user,
            owner=None,
            comment=f"Списание донора разборки #{teardown.pk}",
        )
        return

    assert teardown.source_loaner_item_id is not None
    loaner_fund.write_off(
        item=teardown.source_loaner_item,
        reason=f"Разборка #{teardown.pk}",
        user=user,
    )


@transaction.atomic
def post(*, teardown: Teardown, user: User) -> Teardown:
    teardown = (
        Teardown.objects.select_for_update(of=("self",))
        .select_related(
            "source_lot",
            "source_loaner_item",
        )
        .get(pk=teardown.pk)
    )
    _ensure_draft(teardown)

    items = list(teardown.items.select_related("part").order_by("id"))
    if not items:
        raise BusinessRuleViolation(
            "Нельзя провести разборку без позиций",
            code="teardown_empty",
            rule="",
            fields={"items": ["Добавьте хотя бы одну позицию"]},
        )

    _assert_source_available(
        source_lot=teardown.source_lot,
        source_loaner_item=teardown.source_loaner_item,
    )

    lines = compute_allocation(source_cost=teardown.source_cost, items=items)
    by_id = {line.item_id: line for line in lines}
    warehouse = _service_main()

    for item in items:
        line = by_id[item.pk]
        item.allocated_cost = line.allocated_cost
        item.save(update_fields=["allocated_cost", "updated_at"])
        _create_result_lot(
            item=item,
            unit_cost=line.unit_cost,
            teardown=teardown,
            user=user,
            warehouse=warehouse,
            is_scrap=line.is_scrap,
        )

    _write_off_donor(teardown=teardown, user=user)

    teardown.status = TeardownStatus.POSTED
    teardown.posted_at = timezone.now()
    teardown.save(update_fields=["status", "posted_at", "updated_at"])
    logger.info(
        "teardown.post id=%s items=%s user=%s",
        teardown.pk,
        len(items),
        getattr(user, "pk", None),
    )
    return teardown


def _assert_lots_reversible(teardown: Teardown) -> None:
    """Отмена запрещена, если снятая деталь уже израсходована."""
    warehouse = _service_main()
    ref = _document_ref(teardown)
    for item in teardown.items.select_related("lot"):
        if item.lot_id is None:
            raise BusinessRuleViolation(
                "У позиции нет созданной партии",
                code="teardown_item_without_lot",
                rule="",
            )
        lot = item.lot
        balance = stock_selectors.lot_balance(lot, warehouse=warehouse, owner=None)
        if item.estimated_value == ZERO_MONEY:
            # Неликвид: ожидаем нулевой остаток после write_off; чужих движений быть не должно.
            foreign = StockMovement.objects.filter(lot=lot).exclude(document_ref=ref).exists()
            if foreign or balance != ZERO_MONEY:
                raise BusinessRuleViolation(
                    "Нельзя отменить разборку: партия неликвида уже изменена",
                    code="teardown_lot_consumed",
                    rule="",
                    fields={"items": [f"Партия {lot.pk}"]},
                )
            continue

        if balance != item.quantity:
            logger.info(
                "teardown_void_blocked teardown=%s lot=%s balance=%s qty=%s",
                teardown.pk,
                lot.pk,
                balance,
                item.quantity,
            )
            raise BusinessRuleViolation(
                "Нельзя отменить разборку: снятая деталь уже израсходована",
                code="teardown_lot_consumed",
                rule="",
                fields={
                    "items": [f"Партия {lot.pk}: остаток {balance} из {item.quantity}"],
                },
            )


def _reverse_result_lots(*, teardown: Teardown, user: User) -> None:
    warehouse = _service_main()
    ref = _document_ref(teardown)
    for item in teardown.items.select_related("lot"):
        if item.estimated_value == ZERO_MONEY:
            # Возврат неликвида: отмена write_off, затем снятие teardown_in.
            stock_service.receive(
                lot=item.lot,
                warehouse=warehouse,
                quantity=item.quantity,
                kind=MovementKind.WRITE_OFF,
                document_ref=ref,
                user=user,
                owner=None,
                comment=f"Отмена разборки #{teardown.pk}",
            )
        stock_service.issue(
            lot=item.lot,
            warehouse=warehouse,
            quantity=item.quantity,
            kind=MovementKind.TEARDOWN_IN,
            document_ref=ref,
            user=user,
            owner=None,
            comment=f"Отмена разборки #{teardown.pk}",
        )


def _restore_donor(*, teardown: Teardown, user: User) -> None:
    ref = _document_ref(teardown)
    warehouse = _service_main()
    if teardown.source_lot_id is not None:
        # Сколько списали teardown_out — столько возвращаем.
        out_qty = StockMovement.objects.filter(
            lot_id=teardown.source_lot_id,
            document_ref=ref,
            kind=MovementKind.TEARDOWN_OUT,
        ).aggregate(total=Sum("quantity"))["total"] or Decimal("0")
        # quantity в teardown_out отрицательное.
        restore_qty = abs(out_qty)
        if restore_qty > Decimal("0"):
            stock_service.receive(
                lot=teardown.source_lot,
                warehouse=warehouse,
                quantity=restore_qty,
                kind=MovementKind.TEARDOWN_OUT,
                document_ref=ref,
                user=user,
                owner=None,
                comment=f"Отмена разборки #{teardown.pk}",
            )
        return

    assert teardown.source_loaner_item_id is not None
    item = LoanerItem.objects.select_for_update().get(pk=teardown.source_loaner_item_id)
    if item.state == LoanerItemState.WRITTEN_OFF:
        item.state = LoanerItemState.IN_FUND
        item.save(update_fields=["state", "updated_at"])


@transaction.atomic
def void(*, teardown: Teardown, user: User, reason: str) -> Teardown:
    reason_clean = reason.strip()
    if not reason_clean:
        raise BusinessRuleViolation(
            "Для отмены обязательна причина",
            code="teardown_void_reason_required",
            rule="",
            fields={"reason": ["Укажите причину отмены"]},
        )

    teardown = (
        Teardown.objects.select_for_update(of=("self",))
        .select_related(
            "source_lot",
            "source_loaner_item",
        )
        .get(pk=teardown.pk)
    )
    _ensure_posted(teardown)
    lot_ids = list(teardown.items.values_list("lot_id", flat=True))
    if teardown.source_lot_id is not None:
        lot_ids.append(teardown.source_lot_id)
    stock_service.lock_lots(lot_ids)
    _assert_lots_reversible(teardown)

    _reverse_result_lots(teardown=teardown, user=user)
    _restore_donor(teardown=teardown, user=user)

    note = f"{teardown.comment}\nОтмена: {reason_clean}".strip()
    teardown.comment = note
    teardown.status = TeardownStatus.VOIDED
    teardown.voided_at = timezone.now()
    teardown.save(update_fields=["comment", "status", "voided_at", "updated_at"])
    logger.info(
        "teardown.void id=%s reason=%s user=%s",
        teardown.pk,
        reason_clean,
        getattr(user, "pk", None),
    )
    return teardown
