from __future__ import annotations

from typing import TYPE_CHECKING

from django.db import transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.diagnostics.models import ApprovalDecision, RepairApproval
from apps.diagnostics.selectors import approval_history
from apps.orders.services.orders import change_estimate, lock_editable_order

if TYPE_CHECKING:
    from decimal import Decimal

    from apps.accounts.models import User
    from apps.orders.models import RepairOrder


@transaction.atomic
def record_approval(
    *,
    order: RepairOrder,
    user: User,
    decision: str,
    comment: str,
    quote_id: int | None = None,
    amount: Decimal | None = None,
) -> RepairApproval:
    order = lock_editable_order(order=order, user=user)
    if decision == ApprovalDecision.REQUESTED:
        if amount is not None and amount != order.estimate:
            change_estimate(order=order, user=user, amount=amount)
            order.save(update_fields=["estimate", "updated_at"])
        return RepairApproval.objects.create(
            order=order,
            author=user,
            decision=decision,
            comment=comment,
            amount=order.estimate,
        )
    quote = approval_history(order).first()
    if (
        quote is None
        or quote.pk != quote_id
        or quote.decision != ApprovalDecision.REQUESTED
        or quote.outdated
        or quote.amount != order.estimate
    ):
        raise BusinessRuleViolation(
            "Решение можно записать для последней сметы, ожидающей ответа.",
            code="approval_quote_stale",
            rule="BR-14",
            status_code=409,
        )
    return RepairApproval.objects.create(
        order=order,
        author=user,
        decision=decision,
        comment=comment,
        quote=quote,
        amount=quote.amount,
    )
