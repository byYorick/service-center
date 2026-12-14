"""Ремонт подменной единицы: черновик, позиции, проведение (BR-27, BR-46)."""

from __future__ import annotations

import logging
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from django.db import transaction
from django.utils import timezone

from apps.clients.models import Warehouse, WarehouseKind
from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import ZERO_MONEY
from apps.loaners.models import (
    LoanerItem,
    LoanerItemState,
    LoanerRepair,
    LoanerRepairPart,
    LoanerRepairStatus,
    LoanerRepairWork,
)
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import LotSource, MovementKind, StockLot
from apps.warehouse.services import stock as stock_service

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.orders.models import WorkType

logger = logging.getLogger(__name__)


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


def _document_ref(repair: LoanerRepair) -> str:
    return f"loanerrepair:{repair.pk}"


def _service_main() -> Warehouse:
    return Warehouse.objects.get(kind=WarehouseKind.SERVICE_MAIN)


def _ensure_draft(repair: LoanerRepair) -> None:
    if repair.status != LoanerRepairStatus.DRAFT:
        raise BusinessRuleViolation(
            "Операция допустима только для черновика",
            code="repair_not_draft",
            rule="AR-08",
            fields={"status": ["Документ уже проведён или отменён"]},
        )


def _ensure_posted(repair: LoanerRepair) -> None:
    if repair.status != LoanerRepairStatus.POSTED:
        raise BusinessRuleViolation(
            "Операция допустима только для проведённого ремонта",
            code="repair_not_posted",
            rule="",
            fields={"status": ["Документ не в статусе «проведён»"]},
        )


def _lock_repair(repair: LoanerRepair) -> LoanerRepair:
    return LoanerRepair.objects.select_for_update().select_related("item").get(pk=repair.pk)


def parts_cost(*, repair: LoanerRepair) -> Decimal:
    """Σ(quantity × unit_cost): после post — снимок; до — unit_cost партии."""
    total = ZERO_MONEY
    for part in repair.parts.all():
        unit = part.unit_cost if part.unit_cost is not None else part.lot.unit_cost
        total += part.quantity * unit
    return total


def works_cost(*, repair: LoanerRepair) -> Decimal:
    total = ZERO_MONEY
    for work in repair.works.all():
        total += work.quantity * work.price
    return total


def cost_total(*, repair: LoanerRepair) -> Decimal:
    return _repair_total(parts_cost(repair=repair), works_cost(repair=repair))


def _repair_total(parts: Decimal, works: Decimal) -> Decimal:
    # BR-46, CS-14. Проведение и отмена должны менять вложения на одинаковое число копеек.
    return (parts + works).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@transaction.atomic
def create_draft(
    *,
    item: LoanerItem,
    user: User,
    note: str = "",
) -> LoanerRepair:
    """Создать черновик ремонта: единица in_fund → repairing (BR-46)."""
    locked = LoanerItem.objects.select_for_update().get(pk=item.pk)
    if locked.state != LoanerItemState.IN_FUND:
        raise BusinessRuleViolation(
            "Ремонт можно начать только для единицы из фонда",
            code="loaner_item_not_in_fund",
            rule="BR-21",
            fields={"item": [f"Текущее состояние: {locked.get_state_display()}"]},
        )
    if LoanerRepair.objects.filter(item=locked, status=LoanerRepairStatus.DRAFT).exists():
        raise BusinessRuleViolation(
            "По этой единице уже есть открытый черновик ремонта",
            code="repair_already_open",
            rule="BR-46",
            fields={"item": ["Закройте или удалите текущий черновик"]},
        )

    repair = LoanerRepair.objects.create(
        item=locked,
        status=LoanerRepairStatus.DRAFT,
        note=note.strip(),
        created_by=user,
    )
    locked.state = LoanerItemState.REPAIRING
    locked.save(update_fields=["state", "updated_at"])
    logger.info(
        "loaner_repair.create_draft id=%s item=%s user=%s",
        repair.pk,
        locked.pk,
        getattr(user, "pk", None),
    )
    return repair


@transaction.atomic
def update_draft(*, repair: LoanerRepair, note: str) -> LoanerRepair:
    locked = _lock_repair(repair)
    _ensure_draft(locked)
    locked.note = note.strip()
    locked.save(update_fields=["note", "updated_at"])
    return locked


@transaction.atomic
def delete_draft(*, repair: LoanerRepair) -> None:
    """Удалить черновик; единица → in_fund без движений (BR-46, BR-41)."""
    locked = _lock_repair(repair)
    _ensure_draft(locked)
    item = LoanerItem.objects.select_for_update().get(pk=locked.item_id)
    repair_id = locked.pk
    locked.delete()
    if item.state == LoanerItemState.REPAIRING:
        item.state = LoanerItemState.IN_FUND
        item.save(update_fields=["state", "updated_at"])
    logger.info("loaner_repair.delete_draft id=%s item=%s", repair_id, item.pk)


@transaction.atomic
def add_part(
    *,
    repair: LoanerRepair,
    lot: StockLot,
    quantity: Decimal | str,
) -> LoanerRepairPart:
    locked = _lock_repair(repair)
    _ensure_draft(locked)
    qty = _as_positive_quantity(quantity)
    lot = StockLot.objects.select_for_update().get(pk=lot.pk)
    if lot.source == LotSource.CLIENT:
        raise BusinessRuleViolation(
            "Давальческие партии нельзя списывать в ремонт фонда",
            code="consignment_not_allowed",
            rule="BR-02",
            fields={"lot": ["Выберите партию собственности сервиса"]},
        )
    # Предпроверка остатка на основном складе (фактическое списание — при post).
    warehouse = _service_main()
    balance = stock_selectors.lot_balance(lot, warehouse=warehouse, owner=None, available_only=True)
    if balance < qty:
        raise stock_service.InsufficientStock(
            f"На складе «{warehouse.name}» доступно {balance}, требуется {qty}",
            fields={"quantity": [f"Доступно {balance}"]},
        )
    part = LoanerRepairPart.objects.create(
        repair=locked,
        lot=lot,
        quantity=qty,
        unit_cost=None,
    )
    return part


@transaction.atomic
def remove_part(*, repair: LoanerRepair, part: LoanerRepairPart) -> None:
    locked = _lock_repair(repair)
    _ensure_draft(locked)
    if part.repair_id != locked.pk:
        raise BusinessRuleViolation(
            "Позиция не принадлежит этому документу",
            code="repair_part_mismatch",
            rule="",
            fields={"part": ["Неверная позиция"]},
        )
    part.delete()


@transaction.atomic
def add_work(
    *,
    repair: LoanerRepair,
    work_type: WorkType,
    quantity: Decimal | str = Decimal("1"),
    price: Decimal | str | None = None,
) -> LoanerRepairWork:
    locked = _lock_repair(repair)
    _ensure_draft(locked)
    qty = _as_positive_quantity(quantity)
    if price is None:
        amount = _as_money(work_type.price, field="price")
    else:
        amount = _as_money(price, field="price")
    return LoanerRepairWork.objects.create(
        repair=locked,
        work_type=work_type,
        quantity=qty,
        price=amount,
    )


@transaction.atomic
def remove_work(*, repair: LoanerRepair, work: LoanerRepairWork) -> None:
    locked = _lock_repair(repair)
    _ensure_draft(locked)
    if work.repair_id != locked.pk:
        raise BusinessRuleViolation(
            "Работа не принадлежит этому документу",
            code="repair_work_mismatch",
            rule="",
            fields={"work": ["Неверная работа"]},
        )
    work.delete()


def _write_off_parts(*, repair: LoanerRepair, user: User) -> Decimal:
    """Списание позиций; возвращает parts_cost по зафиксированным unit_cost."""
    warehouse = _service_main()
    ref = _document_ref(repair)
    total = ZERO_MONEY
    parts = list(repair.parts.select_related("lot"))
    stock_service.lock_lots(part.lot_id for part in parts)
    for part in parts:
        stock_service.write_off(
            lot=part.lot,
            warehouse=warehouse,
            quantity=part.quantity,
            reason=f"Ремонт подмены #{repair.pk}",
            available_only=True,
            document_ref=ref,
            user=user,
            owner=None,
        )
        part.unit_cost = part.lot.unit_cost
        part.save(update_fields=["unit_cost", "updated_at"])
        total += part.quantity * part.unit_cost
    return total


def _reverse_parts(*, repair: LoanerRepair, user: User) -> None:
    warehouse = _service_main()
    ref = _document_ref(repair)
    parts = list(repair.parts.select_related("lot"))
    stock_service.lock_lots(part.lot_id for part in parts)
    for lot in {part.lot for part in parts}:
        stock_service.restore_issued(
            lot=lot,
            warehouse=warehouse,
            original_ref=ref,
            original_kind=MovementKind.WRITE_OFF,
            kind=MovementKind.WRITE_OFF,
            document_ref=ref,
            user=user,
            owner=None,
            comment=f"Отмена ремонта подмены #{repair.pk}",
        )


@transaction.atomic
def post(*, repair: LoanerRepair, user: User) -> LoanerRepair:
    """Провести: списание партий, invested_cost += cost_total, item → in_fund (BR-46)."""
    locked = _lock_repair(repair)
    _ensure_draft(locked)

    if not locked.parts.exists() and not locked.works.exists():
        raise BusinessRuleViolation(
            "Документ пуст: добавьте хотя бы одну позицию или работу",
            code="repair_empty",
            rule="BR-46",
            fields={"parts": ["Нужна хотя бы одна позиция или работа"]},
        )

    item = LoanerItem.objects.select_for_update().get(pk=locked.item_id)
    if item.state != LoanerItemState.REPAIRING:
        raise BusinessRuleViolation(
            "Единица должна быть на восстановлении",
            code="loaner_item_state_conflict",
            rule="BR-46",
            fields={"item": [f"Текущее состояние: {item.get_state_display()}"]},
        )

    parts_total = _write_off_parts(repair=locked, user=user)
    works_total = works_cost(repair=locked)
    total = _repair_total(parts_total, works_total)

    item.invested_cost = item.invested_cost + total
    item.state = LoanerItemState.IN_FUND
    item.save(update_fields=["invested_cost", "state", "updated_at"])

    locked.status = LoanerRepairStatus.POSTED
    locked.posted_at = timezone.now()
    locked.save(update_fields=["status", "posted_at", "updated_at"])
    logger.info(
        "loaner_repair.post id=%s item=%s cost=%s user=%s",
        locked.pk,
        item.pk,
        total,
        getattr(user, "pk", None),
    )
    return locked


@transaction.atomic
def void(*, repair: LoanerRepair, user: User) -> LoanerRepair:
    """Отменить проведение: обратные движения, invested_cost -= cost_total (BR-46)."""
    locked = _lock_repair(repair)
    _ensure_posted(locked)

    item = LoanerItem.objects.select_for_update().get(pk=locked.item_id)
    if item.state != LoanerItemState.IN_FUND:
        raise BusinessRuleViolation(
            "Отменить ремонт можно только для единицы, находящейся в фонде.",
            code="loaner_item_not_in_fund",
            rule="BR-46",
            status_code=409,
        )
    total = cost_total(repair=locked)
    if item.invested_cost < total:
        raise BusinessRuleViolation(
            "Нельзя отменить: вложения единицы меньше суммы документа",
            code="invested_cost_underflow",
            rule="BR-46",
            fields={
                "invested_cost": [
                    f"Текущие вложения {item.invested_cost}, документ {total}",
                ],
            },
        )

    _reverse_parts(repair=locked, user=user)
    item.invested_cost = item.invested_cost - total
    # Единица остаётся in_fund (BR-46).
    item.save(update_fields=["invested_cost", "updated_at"])

    locked.status = LoanerRepairStatus.VOIDED
    locked.voided_at = timezone.now()
    locked.save(update_fields=["status", "voided_at", "updated_at"])
    logger.info(
        "loaner_repair.void id=%s item=%s cost=%s user=%s",
        locked.pk,
        item.pk,
        total,
        getattr(user, "pk", None),
    )
    return locked
