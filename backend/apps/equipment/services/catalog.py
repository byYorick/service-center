from __future__ import annotations

from django.db import IntegrityError, transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.equipment.models import BoardRevision, EquipmentModel, EquipmentRevision, FaultCode


def invalid_equipment(field: str, message: str) -> BusinessRuleViolation:
    return BusinessRuleViolation(
        message,
        code="equipment_mismatch",
        rule="D09",
        fields={field: [message]},
    )


def validate_identification(model_id: int | None, revision_id: int | None) -> None:
    if (
        revision_id is not None
        and not EquipmentRevision.objects.filter(
            pk=revision_id,
            equipment_model_id=model_id,
        ).exists()
    ):
        raise invalid_equipment(
            "equipment_revision", "Ревизия должна относиться к выбранной модели."
        )


_IDENTITY = {
    EquipmentModel: ("manufacturer", "name"),
    EquipmentRevision: ("equipment_model", "code"),
    BoardRevision: ("equipment_revision", "pcb_code", "version"),
    FaultCode: ("equipment_model", "equipment_revision", "code"),
}


CatalogRecord = EquipmentModel | EquipmentRevision | BoardRevision | FaultCode


def _check_unique(record: CatalogRecord) -> None:
    criteria = {}
    for key in _IDENTITY[type(record)]:
        value = getattr(record, key)
        criteria[f"{key}__iexact" if isinstance(value, str) else key] = value
    if type(record).objects.filter(**criteria).exclude(pk=record.pk).exists():
        raise BusinessRuleViolation(
            "Такая запись уже существует.", code="equipment_duplicate", rule="D09", status_code=409
        )


@transaction.atomic
def save_record(
    *, model: type[CatalogRecord], fields: dict, pk: int | None = None
) -> CatalogRecord:
    record = model() if pk is None else model.objects.select_for_update().get(pk=pk)
    for key in ("equipment_model", "equipment_revision"):
        if pk is not None and key in fields and fields[key] != getattr(record, key):
            raise invalid_equipment(key, "Создайте отдельную запись для другой модели или ревизии.")
    for key, value in fields.items():
        setattr(record, key, value)
    if isinstance(record, FaultCode):
        validate_identification(record.equipment_model_id, record.equipment_revision_id)
    _check_unique(record)
    try:
        with transaction.atomic():
            record.save()
    except IntegrityError:
        _check_unique(record)
        raise
    return record
