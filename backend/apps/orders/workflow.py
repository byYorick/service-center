"""Машина статусов заказ-наряда (BR-14). Единственное описание переходов."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

from apps.common.exceptions import BusinessRuleViolation
from apps.orders.models import OrderStatus

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.orders.models import RepairOrder

logger = logging.getLogger(__name__)

TRANSITIONS: dict[str, list[str]] = {
    # Диагностику и согласование можно пропустить: сразу в ремонт (BR-14).
    OrderStatus.ACCEPTED: [
        OrderStatus.IN_REPAIR,
        OrderStatus.DIAGNOSTICS,
        OrderStatus.DECLINED,
    ],
    OrderStatus.DIAGNOSTICS: [
        OrderStatus.IN_REPAIR,
        OrderStatus.APPROVAL,
        OrderStatus.IRREPARABLE,
    ],
    OrderStatus.APPROVAL: [
        OrderStatus.AWAITING_PARTS,
        OrderStatus.IN_REPAIR,
        OrderStatus.DECLINED,
    ],
    OrderStatus.AWAITING_PARTS: [OrderStatus.IN_REPAIR],
    OrderStatus.IN_REPAIR: [OrderStatus.QUALITY_CHECK, OrderStatus.IRREPARABLE],
    OrderStatus.QUALITY_CHECK: [OrderStatus.READY, OrderStatus.IN_REPAIR, OrderStatus.IRREPARABLE],
    OrderStatus.READY: [OrderStatus.ISSUED, OrderStatus.QUALITY_CHECK],
    OrderStatus.DECLINED: [OrderStatus.ISSUED],
    OrderStatus.IRREPARABLE: [OrderStatus.ISSUED],
    OrderStatus.ISSUED: [],
}

# Предусловие перехода: (order, user, **context) -> None; при отказе — BusinessRuleViolation.
TransitionPrecondition = Callable[..., None]


def check_no_pending_loaner(
    order: RepairOrder,
    user: User,
    **_context: object,
) -> None:
    """BR-16: запрет «выдан» при LoanerIssue с resolution=pending."""
    from apps.loaners.models import LoanerIssue, LoanerResolution

    if LoanerIssue.objects.filter(
        order=order,
        resolution=LoanerResolution.PENDING,
    ).exists():
        logger.info(
            "loaner_issue_pending blocked order=%s user=%s",
            order.pk,
            getattr(user, "pk", None),
        )
        raise BusinessRuleViolation(
            "Нельзя выдать заказ: по нему есть невозвращённая подмена",
            code="loaner_issue_pending",
            rule="BR-16",
            fields={"loaner": ["Сначала разрешите выдачу подмены"]},
        )


def check_no_outstanding_debt(
    order: RepairOrder,
    user: User,
    **context: object,
) -> None:
    """BR-17: запрет «выдан» при ненулевом долге, кроме права close_order_with_debt + флаг."""
    from apps.orders import selectors as order_selectors

    debt = context.get("preview_debt")
    if debt is None:
        debt = order_selectors.order_debt(order=order)
    allow_with_debt = bool(context.get("issued_with_debt"))
    if debt < 0:
        raise BusinessRuleViolation(
            "Сумма заказа меньше скидок или внесённых средств. Проверьте скидки и возвраты.",
            code="negative_order_debt",
            rule="BR-17",
            status_code=409,
        )
    if debt == 0:
        if allow_with_debt and not user.has_perm("orders.close_order_with_debt"):
            raise BusinessRuleViolation(
                "Выдача с долгом доступна только администратору",
                code="close_order_with_debt_forbidden",
                rule="BR-17",
                status_code=403,
            )
        return

    if allow_with_debt and user.has_perm("orders.close_order_with_debt"):
        return

    logger.info(
        "outstanding_debt blocked order=%s debt=%s user=%s flag=%s",
        order.pk,
        debt,
        getattr(user, "pk", None),
        allow_with_debt,
    )
    raise BusinessRuleViolation(
        "Нельзя выдать заказ при ненулевом долге",
        code="outstanding_debt",
        rule="BR-17",
        fields={"debt": [f"Остаток долга: {debt}"]},
    )


def check_order_reservations(order: RepairOrder, user: User, **context: object) -> None:
    from apps.orders.services.requirements import check_no_unresolved_parts

    check_no_unresolved_parts(order, user, **context)


def check_order_parts_returned(order: RepairOrder, user: User, **context: object) -> None:
    from apps.orders.services.requirements import check_no_issued_parts

    check_no_issued_parts(order, user, **context)


def check_recorded_approval(order: RepairOrder, user: User, **context: object) -> None:
    from apps.diagnostics.models import ApprovalDecision
    from apps.diagnostics.selectors import approval_history

    if order.client.skip_approval:
        return
    latest = approval_history(order).first()
    if latest and (latest.outdated or latest.amount != order.estimate):
        raise BusinessRuleViolation(
            "Сумма сметы изменилась. Передайте новую смету клиенту и запишите его решение.",
            code="approval_quote_stale",
            rule="BR-14",
            status_code=409,
        )
    if latest and latest.decision != ApprovalDecision.APPROVED:
        raise BusinessRuleViolation(
            "Зафиксируйте согласие клиента по актуальной смете.",
            code="repair_approval_required",
            rule="BR-14",
            status_code=409,
        )


def check_repair_entry(order: RepairOrder, user: User, **context: object) -> None:
    from apps.quality.models import ProtocolOutcome
    from apps.quality.selectors import latest_cycle

    if order.status != OrderStatus.QUALITY_CHECK:
        check_recorded_approval(order, user, **context)
        return
    protocol_id = context.get("quality_protocol_id")
    if (
        not protocol_id
        or not order.quality_protocols.filter(
            pk=protocol_id,
            started_at_status=latest_cycle(order),
            outcome=ProtocolOutcome.FAIL,
        ).exists()
    ):
        raise BusinessRuleViolation(
            "Возврат с контроля оформляется неуспешным протоколом.",
            code="quality_fail_required",
            rule="D04",
            status_code=409,
        )


def check_quality_pass(order: RepairOrder, user: User, **context: object) -> None:
    from apps.quality.services.protocols import require_current_pass

    require_current_pass(order)


def check_quality_before_issue(order: RepairOrder, user: User, **context: object) -> None:
    from apps.quality.services.protocols import require_current_pass

    if order.status == OrderStatus.READY:
        require_current_pass(order, allow_legacy_ready=True)


def check_approval_before_issue(order: RepairOrder, user: User, **context: object) -> None:
    if order.status == OrderStatus.READY:
        check_recorded_approval(order, user, **context)


# Список расширяется слоями 08 и 10 без переписывания transition().
ISSUED_PRECONDITIONS: list[TransitionPrecondition] = [
    check_no_pending_loaner,
    check_no_outstanding_debt,
    check_order_reservations,
    check_approval_before_issue,
    check_quality_before_issue,
]

PRECONDITIONS_BY_TARGET: dict[str, list[TransitionPrecondition]] = {
    OrderStatus.ISSUED: ISSUED_PRECONDITIONS,
    OrderStatus.AWAITING_PARTS: [check_recorded_approval],
    OrderStatus.IN_REPAIR: [check_repair_entry],
    OrderStatus.QUALITY_CHECK: [check_order_reservations],
    OrderStatus.READY: [check_order_reservations, check_recorded_approval, check_quality_pass],
    OrderStatus.DECLINED: [check_order_parts_returned],
    OrderStatus.IRREPARABLE: [check_order_parts_returned],
}
