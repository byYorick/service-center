from __future__ import annotations

import re
from typing import TYPE_CHECKING

from django.db import transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.knowledge.models import CaseState, RepairCase, RepairCaseRevision
from apps.orders.models import ClosureType, OrderStatus, RepairOrder
from apps.quality.models import ProtocolOutcome

if TYPE_CHECKING:
    from apps.accounts.models import User


@transaction.atomic
def publish_case(*, order: RepairOrder, user: User, content: dict) -> RepairCase:
    content = dict(content)
    if not content.pop("confirmed_anonymized", False):
        raise BusinessRuleViolation(
            "Подтвердите проверку текста на персональные данные.",
            code="case_confirmation_required",
            rule="D05",
        )
    order = RepairOrder.objects.select_for_update().get(pk=order.pk)
    protocol = order.quality_protocols.first()
    if (
        order.status != OrderStatus.ISSUED
        or not order.closed_at
        or order.closure_type != ClosureType.REPAIR
        or protocol is None
        or protocol.outcome != ProtocolOutcome.PASS
    ):
        raise BusinessRuleViolation(
            "Нужен выданный ремонт с успешным протоколом.",
            code="case_source_unverified",
            rule="D05",
            status_code=409,
        )
    if RepairCase.objects.filter(source_order=order).exists():
        raise BusinessRuleViolation(
            "Случай по этому ремонту уже опубликован.",
            code="case_exists",
            rule="D05",
            status_code=409,
        )
    part = content.get("part")
    if (
        part
        and not order.parts.filter(lot__part=part).exists()
        and not order.diagnostic_entries.filter(revisions__part=part).exists()
    ):
        raise BusinessRuleViolation(
            "Компонент должен присутствовать в ремонте или диагностике.",
            code="case_part_mismatch",
            rule="D05",
        )
    anonymize_check(order=order, values=content.values())
    case = RepairCase.objects.create(
        source_order=order,
        published_by=user,
        equipment_model_id=order.equipment_model_id,
        equipment_revision_id=order.equipment_revision_id,
        fault_code_id=order.fault_code_id,
        **content,
    )
    revision = RepairCaseRevision.objects.create(
        case=case,
        version=1,
        state=CaseState.PUBLISHED,
        source="Подтверждённый ремонт",
        author=user,
        reviewer=user,
        published_at=case.published_at,
        **{field: content[field] for field in ("symptom", "cause", "action", "outcome")},
    )
    case.published_revision = revision
    case.save(update_fields=("published_revision",))
    return case


def anonymize_check(*, order, values):
    text = " ".join(value for value in values if isinstance(value, str)).casefold()
    identifiers = (order.client.name, order.client.email, order.device.serial_number, order.number)
    digits = re.sub(r"\D", "", order.client.phone)
    if (
        any(len(value.strip()) >= 3 and value.strip().casefold() in text for value in identifiers)
        or (len(digits) >= 7 and digits in re.sub(r"\D", "", text))
        or re.search(r"[\w.+-]+@[\w.-]+\.[a-zа-я]{2,}", text)
    ):
        raise BusinessRuleViolation(
            "Удалите контактные данные и идентификаторы клиента или устройства.",
            code="case_identifying_data",
            rule="D05",
        )
