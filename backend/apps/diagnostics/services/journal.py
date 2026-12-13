from __future__ import annotations

from typing import TYPE_CHECKING

from django.db import IntegrityError, transaction
from django.db.models import Max

from apps.common.exceptions import BusinessRuleViolation
from apps.diagnostics import selectors
from apps.diagnostics.models import (
    DiagnosticEntry,
    DiagnosticRevision,
    DiagnosticTemplate,
    EntryKind,
    Measurement,
)
from apps.diagnostics.permissions import is_diagnostics_admin
from apps.orders.models import RepairOrder
from apps.orders.services.orders import lock_editable_order

if TYPE_CHECKING:
    from apps.accounts.models import User


def invalid(field: str, detail: str) -> BusinessRuleViolation:
    return BusinessRuleViolation(
        detail, code="diagnostics_invalid", rule="D09", fields={field: [detail]}
    )


def publish_template(*, user: User, data: dict) -> DiagnosticTemplate:
    code = data["code"]
    current = DiagnosticTemplate.objects.filter(code=code).aggregate(max=Max("version"))["max"] or 0
    try:
        with transaction.atomic():
            return DiagnosticTemplate.objects.create(author=user, version=current + 1, **data)
    except IntegrityError as exc:
        if DiagnosticTemplate.objects.filter(code=code, version=current + 1).exists():
            raise BusinessRuleViolation(
                "Версия уже опубликована. Обновите список шаблонов.",
                code="diagnostic_template_version_conflict",
                rule="D09",
                status_code=409,
            ) from exc
        raise


def _append(*, entry: DiagnosticEntry, user: User, version: int, data: dict) -> DiagnosticRevision:
    fields = dict(data)
    measurements = fields.pop("measurements", [])
    if any(row.get("actual") is not None and not row.get("unit") for row in measurements):
        raise invalid("measurements", "Укажите единицу для каждого измеренного значения.")
    if any(row.get("expected") for row in measurements) and not fields.get("reference"):
        raise invalid("reference", "Укажите источник ожидаемых значений.")
    revision = DiagnosticRevision.objects.create(
        entry=entry, author=user, version=version, **fields
    )
    Measurement.objects.bulk_create([Measurement(revision=revision, **row) for row in measurements])
    return revision


@transaction.atomic
def create_entry(*, order: RepairOrder, user: User, kind: str, data: dict) -> DiagnosticRevision:
    order = lock_editable_order(order=order, user=user)
    if kind == EntryKind.ADDENDUM:
        raise invalid("kind", "Используйте действие дополнения к закрытому заказу.")
    data = dict(data)
    template_id = data.pop("template", None)
    if template_id is not None:
        if kind != EntryKind.CHECK:
            raise invalid("template", "Шаблон применяется к записи проверки.")
        template = selectors.templates_for(order).filter(pk=template_id).first()
        if template is None:
            raise invalid("template", "Выберите актуальный шаблон для этого вида оборудования.")
        data["template"] = template
    entry = DiagnosticEntry.objects.create(order=order, kind=kind)
    return _append(entry=entry, user=user, version=1, data=data)


@transaction.atomic
def revise_entry(
    *, order: RepairOrder, user: User, entry_id: int, base_version: int, data: dict
) -> DiagnosticRevision:
    order = lock_editable_order(order=order, user=user)
    entry = DiagnosticEntry.objects.filter(order=order, pk=entry_id).first()
    if entry is None:
        raise BusinessRuleViolation(
            "Запись не найдена.", code="not_found", rule="BR-40", status_code=404
        )
    current = entry.revisions.first()
    if current.version != base_version:
        raise BusinessRuleViolation(
            "Запись уже обновлена. Откройте актуальную версию.",
            code="stale_diagnostic_revision",
            rule="D09",
            status_code=409,
        )
    return _append(
        entry=entry,
        user=user,
        version=base_version + 1,
        data={**data, "template_id": current.template_id},
    )


@transaction.atomic
def addendum(*, order: RepairOrder, user: User, text: str, reason: str) -> DiagnosticRevision:
    if not is_diagnostics_admin(user):
        raise BusinessRuleViolation(
            "Недостаточно прав для дополнения.", code="forbidden", rule="BR-20", status_code=403
        )
    order = RepairOrder.objects.select_for_update().get(pk=order.pk)
    if not order.closed_at:
        raise invalid("order", "Дополнение оформляется после закрытия заказа.")
    if not reason.strip():
        raise invalid("reason", "Укажите причину дополнения.")
    entry = DiagnosticEntry.objects.create(order=order, kind=EntryKind.ADDENDUM)
    return _append(entry=entry, user=user, version=1, data={"text": text, "reason": reason})
