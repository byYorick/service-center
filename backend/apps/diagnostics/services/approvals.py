from __future__ import annotations

from typing import TYPE_CHECKING

from django.db import transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.diagnostics.models import ApprovalChannel, ApprovalDecision, RepairApproval
from apps.diagnostics.selectors import approval_history
from apps.orders.services.orders import change_estimate, lock_editable_order

if TYPE_CHECKING:
    from decimal import Decimal

    from apps.accounts.models import User
    from apps.orders.models import RepairOrder


def _client_channel(*, order: RepairOrder, channel_kind: str) -> str:
    if channel_kind == ApprovalChannel.IN_PERSON:
        return ApprovalChannel.IN_PERSON.label
    if channel_kind == ApprovalChannel.WITHOUT_APPROVAL:
        if not order.client.skip_approval:
            raise BusinessRuleViolation(
                "Канал «Без согласования» доступен только для клиента с этой настройкой.",
                code="approval_channel_invalid",
                rule="BR-14",
                fields={"channel_kind": ["Включите «Без согласования» в карточке клиента"]},
            )
        return ApprovalChannel.WITHOUT_APPROVAL.label
    client = order.client
    contacts = {
        ApprovalChannel.PHONE: (client.phone or "").strip(),
        ApprovalChannel.SOCIAL: (client.social or "").strip(),
    }
    if channel_kind not in contacts:
        raise BusinessRuleViolation(
            "Выберите телефон, аккаунт в соцсетях, личное согласование или «Без согласования».",
            code="approval_channel_invalid",
            rule="BR-14",
            fields={"channel_kind": ["Укажите канал связи"]},
        )
    value = contacts[channel_kind]
    if value:
        return value
    if not any(contacts.values()):
        raise BusinessRuleViolation(
            "Укажите телефон или аккаунт в соцсетях в карточке клиента.",
            code="approval_channel_missing",
            rule="BR-14",
            fields={"channel_kind": ["В карточке клиента нет канала связи"]},
        )
    label = ApprovalChannel(channel_kind).label
    raise BusinessRuleViolation(
        f"В карточке клиента не указан канал «{label}».",
        code="approval_channel_missing",
        rule="BR-14",
        fields={"channel_kind": [f"Заполните поле «{label}» в карточке клиента"]},
    )


@transaction.atomic
def record_approval(
    *,
    order: RepairOrder,
    user: User,
    decision: str,
    channel_kind: str,
    comment: str = "",
    quote_id: int | None = None,
    amount: Decimal | None = None,
) -> RepairApproval:
    order = lock_editable_order(order=order, user=user)
    channel = _client_channel(order=order, channel_kind=channel_kind)
    comment = comment.strip()
    if decision == ApprovalDecision.REQUESTED:
        if amount is not None and amount != order.estimate:
            change_estimate(order=order, user=user, amount=amount)
            order.save(update_fields=["estimate", "updated_at"])
        return RepairApproval.objects.create(
            order=order,
            author=user,
            decision=decision,
            channel_kind=channel_kind,
            channel=channel,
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
        channel_kind=channel_kind,
        channel=channel,
        comment=comment,
        quote=quote,
        amount=quote.amount,
    )
