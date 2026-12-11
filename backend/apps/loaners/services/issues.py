"""Выдача подмены и разрешение исходов (BR-21..BR-26)."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import transaction
from django.utils import timezone

from apps.clients.models import Warehouse, WarehouseKind
from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import ZERO_MONEY, CashDirection, CashKind, CashTransaction, PaymentMethod
from apps.finance.services import cash as cash_service
from apps.finance.services import payments as payments_service
from apps.loaners.models import (
    DepositAction,
    LoanerIssue,
    LoanerItem,
    LoanerItemState,
    LoanerResolution,
)
from apps.orders.models import ClosureType
from apps.orders.selectors import order_debt
from apps.orders.services.orders import lock_editable_order
from apps.warehouse.models import LotCondition, LotSource, MovementKind
from apps.warehouse.services import stock as stock_service

if TYPE_CHECKING:
    from datetime import date

    from apps.accounts.models import User
    from apps.orders.models import RepairOrder

logger = logging.getLogger(__name__)


def _as_deposit(amount: Decimal | str) -> Decimal:
    # BR-22: залог всегда указывается явно; ноль допустим.
    value = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    if value < ZERO_MONEY:
        raise BusinessRuleViolation(
            "Залог не может быть отрицательным",
            code="negative_deposit",
            rule="BR-22",
            fields={"deposit_amount": ["Значение должно быть ≥ 0"]},
        )
    return value


def _lock_pending_issue(*, issue: LoanerIssue, user: User) -> LoanerIssue:
    order = lock_editable_order(order=issue.order, user=user)
    locked = LoanerIssue.objects.select_for_update().get(pk=issue.pk)
    locked.order = order
    # BR-23: исход pending меняется ровно один раз.
    if locked.resolution != LoanerResolution.PENDING:
        logger.info(
            "issue_already_resolved issue=%s resolution=%s",
            locked.pk,
            locked.resolution,
        )
        raise BusinessRuleViolation(
            "Исход выдачи уже зафиксирован",
            code="issue_already_resolved",
            rule="BR-23",
            fields={"issue": ["Повторное разрешение запрещено"]},
        )
    return locked


def _mark_resolved(
    *,
    issue: LoanerIssue,
    resolution: str,
    user: User,
    condition_on_return: str = "",
    comment: str = "",
) -> None:
    issue.resolution = resolution
    issue.resolved_at = timezone.now()
    issue.resolved_by = user
    issue.condition_on_return = condition_on_return
    issue.comment = comment.strip()
    issue.save(
        update_fields=[
            "resolution",
            "resolved_at",
            "resolved_by",
            "condition_on_return",
            "comment",
            "updated_at",
        ]
    )


def _deposit_in(*, issue: LoanerIssue, user: User, method: str) -> None:
    if issue.deposit_amount <= ZERO_MONEY:
        return
    cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.DEPOSIT_IN,
        amount=issue.deposit_amount,
        method=method,
        document_ref=f"loanerissue:{issue.pk}",
        user=user,
        comment=f"Залог по подмене, заказ {issue.order.number}",
    )


def _deposit_out(*, issue: LoanerIssue, amount: Decimal, user: User) -> None:
    if amount <= ZERO_MONEY:
        return
    document_ref = f"loanerissue:{issue.pk}"
    original_method = (
        CashTransaction.objects.filter(
            document_ref=document_ref,
            kind=CashKind.DEPOSIT_IN,
            direction=CashDirection.IN,
        )
        .values_list("method", flat=True)
        .first()
    )
    cash_service.register(
        direction=CashDirection.OUT,
        kind=CashKind.DEPOSIT_OUT,
        amount=amount,
        method=original_method or PaymentMethod.CASH,
        document_ref=document_ref,
        user=user,
        comment=f"Возврат залога по подмене, заказ {issue.order.number}",
    )


def _apply_deposit_if_any(*, issue: LoanerIssue, user: User) -> None:
    if issue.deposit_amount <= ZERO_MONEY:
        return
    payments_service.apply_deposit(issue=issue, order=issue.order, user=user)


def _exchange_fund() -> Warehouse:
    return Warehouse.objects.get(kind=WarehouseKind.EXCHANGE_FUND)


def _receive_client_part(*, issue: LoanerIssue, user: User) -> None:
    # BR-25: неисправная деталь клиента → обменный фонд, unit_cost=0, used, source=exchange.
    lot = stock_service.create_lot(
        part=issue.item.part,
        condition=LotCondition.USED,
        unit_cost=ZERO_MONEY,
        source=LotSource.EXCHANGE,
        source_ref=f"order:{issue.order_id}",
        note=f"Обмен по выдаче подмены #{issue.pk}",
    )
    stock_service.receive(
        lot=lot,
        warehouse=_exchange_fund(),
        quantity=Decimal("1"),
        kind=MovementKind.CLIENT_IN,
        document_ref=f"loanerissue:{issue.pk}",
        user=user,
        comment="Приход неисправной детали клиента при обмене",
    )


@transaction.atomic
def issue(
    *,
    order: RepairOrder,
    item: LoanerItem,
    deposit_amount: Decimal | str,
    due_date: date,
    user: User,
    method: str = PaymentMethod.CASH,
) -> LoanerIssue:
    """Выдача единицы из фонда под залог (BR-21, BR-22)."""
    order = lock_editable_order(order=order, user=user)
    deposit = _as_deposit(deposit_amount)
    locked_item = LoanerItem.objects.select_for_update().get(pk=item.pk)
    # BR-21: выдать можно только единицу in_fund.
    if locked_item.state != LoanerItemState.IN_FUND:
        raise BusinessRuleViolation(
            "Выдать можно только единицу из фонда",
            code="loaner_not_in_fund",
            rule="BR-21",
            fields={"item": [f"Текущее состояние: {locked_item.get_state_display()}"]},
        )
    if LoanerIssue.objects.filter(
        item=locked_item,
        resolution=LoanerResolution.PENDING,
    ).exists():
        raise BusinessRuleViolation(
            "У единицы уже есть открытая выдача",
            code="loaner_issue_pending",
            rule="BR-21",
            fields={"item": ["Дождитесь разрешения текущей выдачи"]},
        )

    loaner_issue = LoanerIssue.objects.create(
        order=order,
        item=locked_item,
        issued_at=timezone.now(),
        issued_by=user,
        due_date=due_date,
        deposit_amount=deposit,
        resolution=LoanerResolution.PENDING,
    )
    locked_item.state = LoanerItemState.AT_CLIENT
    locked_item.save(update_fields=["state", "updated_at"])
    _deposit_in(issue=loaner_issue, user=user, method=method)
    logger.info(
        "loaner.issue id=%s item=%s order=%s deposit=%s user=%s",
        loaner_issue.pk,
        locked_item.pk,
        order.pk,
        deposit,
        getattr(user, "pk", None),
    )
    return loaner_issue


@transaction.atomic
def resolve_return(
    *,
    issue: LoanerIssue,
    condition_on_return: str,
    deposit_action: str,
    user: User,
    needs_repair: bool = False,
    comment: str = "",
) -> LoanerIssue:
    """Исход returned: единица в фонд (или repairing), залог — возврат или зачёт (BR-24)."""
    locked = _lock_pending_issue(issue=issue, user=user)
    if condition_on_return not in LotCondition.values:
        raise BusinessRuleViolation(
            "Неизвестное состояние при возврате",
            code="invalid_lot_condition",
            rule="",
            fields={"condition_on_return": ["Выберите допустимое состояние"]},
        )
    if deposit_action not in DepositAction.values:
        raise BusinessRuleViolation(
            "Неизвестное действие с залогом",
            code="invalid_deposit_action",
            rule="BR-24",
            fields={"deposit_action": ["Выберите refund или apply"]},
        )

    item = LoanerItem.objects.select_for_update().get(pk=locked.item_id)
    _mark_resolved(
        issue=locked,
        resolution=LoanerResolution.RETURNED,
        user=user,
        condition_on_return=condition_on_return,
        comment=comment,
    )
    item.condition = condition_on_return
    item.state = LoanerItemState.IN_FUND
    item.save(update_fields=["condition", "state", "updated_at"])

    if needs_repair:
        # BR-46: восстановление только через документ LoanerRepair.
        from apps.loaners.services import repairs as repairs_service

        repairs_service.create_draft(
            item=item,
            user=user,
            note=comment.strip() or "Возврат с повреждением",
        )

    if deposit_action == DepositAction.REFUND:
        _deposit_out(issue=locked, amount=locked.deposit_amount, user=user)
    else:
        _apply_deposit_if_any(issue=locked, user=user)

    logger.info(
        "loaner.resolve_return issue=%s action=%s repair=%s user=%s",
        locked.pk,
        deposit_action,
        needs_repair,
        getattr(user, "pk", None),
    )
    return locked


@transaction.atomic
def resolve_exchange(*, issue: LoanerIssue, user: User, comment: str = "") -> LoanerIssue:
    """Исход exchanged: строка обмена, зачёт залога, sold, партия в обменный фонд (BR-25)."""
    locked = _lock_pending_issue(issue=issue, user=user)
    item = LoanerItem.objects.select_for_update().get(pk=locked.item_id)

    # Сначала фиксируем исход: loaner_total учитывает exchanged (BR-18) до зачёта залога.
    _mark_resolved(
        issue=locked,
        resolution=LoanerResolution.EXCHANGED,
        user=user,
        comment=comment,
    )
    item.state = LoanerItemState.SOLD
    item.save(update_fields=["state", "updated_at"])
    _receive_client_part(issue=locked, user=user)

    order = locked.order
    order.closure_type = ClosureType.EXCHANGE
    order.save(update_fields=["closure_type", "updated_at"])

    if locked.deposit_amount > ZERO_MONEY:
        applied = min(
            locked.deposit_amount, item.exchange_price, max(order_debt(order=order), ZERO_MONEY)
        )
        if applied > ZERO_MONEY:
            payments_service.apply_deposit(issue=locked, order=order, user=user, amount=applied)
        _deposit_out(issue=locked, amount=locked.deposit_amount - applied, user=user)
    logger.info(
        "loaner.resolve_exchange issue=%s item=%s order=%s user=%s",
        locked.pk,
        item.pk,
        order.pk,
        getattr(user, "pk", None),
    )
    return locked


@transaction.atomic
def resolve_lost(*, issue: LoanerIssue, comment: str, user: User) -> LoanerIssue:
    """Исход lost: залог удерживается, единица written_off (BR-26)."""
    locked = _lock_pending_issue(issue=issue, user=user)
    reason = comment.strip()
    if not reason:
        raise BusinessRuleViolation(
            "Укажите причину утраты",
            code="lost_comment_required",
            rule="BR-26",
            fields={"comment": ["Обязательное поле"]},
        )
    item = LoanerItem.objects.select_for_update().get(pk=locked.item_id)
    _mark_resolved(
        issue=locked,
        resolution=LoanerResolution.LOST,
        user=user,
        comment=reason,
    )
    item.state = LoanerItemState.WRITTEN_OFF
    item.save(update_fields=["state", "updated_at"])
    # BR-26: залог удерживается — deposit_out / apply_deposit не вызываются.
    logger.info(
        "loaner.resolve_lost issue=%s item=%s user=%s",
        locked.pk,
        item.pk,
        getattr(user, "pk", None),
    )
    return locked
