from django.db import IntegrityError, transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.warehouse.models import Part, PartAlternative, RepairKit, RepairKitItem
from apps.warehouse.repair_catalog_models import AlternativeStatus
from apps.warehouse.services.stock import positive_quantity


def invalid(detail, *, code="invalid_repair_catalog", status=400):
    return BusinessRuleViolation(detail, code=code, rule="D07", status_code=status)


def _alternative_fields(data):
    data = dict(data)
    if not data["source"].strip():
        raise invalid("Укажите источник замены.")
    if data["status"] in {AlternativeStatus.VERIFIED, AlternativeStatus.CONDITIONAL} and (
        not data["conditions"].strip()
    ):
        raise invalid("Укажите ограничения и условия применения замены.")
    return data


def create_alternative(*, user, data):
    if data["part"] == data["replacement"]:
        raise invalid("Запчасть не может быть своим аналогом.")
    if not data["part"].is_active or not data["replacement"].is_active:
        raise invalid("Выберите активные запчасти.")
    data = _alternative_fields(data)
    try:
        with transaction.atomic():
            return PartAlternative.objects.create(author=user, **data)
    except IntegrityError as exc:
        raise invalid(
            "Аналог уже есть для этой области.", code="alternative_exists", status=409
        ) from exc


@transaction.atomic
def review_alternative(*, alternative, user, data):
    row = PartAlternative.objects.select_for_update().get(pk=alternative.pk)
    if Part.objects.filter(pk__in=(row.part_id, row.replacement_id), is_active=True).count() != 2:
        raise invalid("Одна из запчастей деактивирована.")
    for name, value in _alternative_fields(data).items():
        setattr(row, name, value)
    row.author = user
    row.save(update_fields=("status", "source", "conditions", "author", "updated_at"))
    return row


def publish_kit(*, user, code, name, board, items, base_version=None):
    ids = {row["part"].pk for row in items}
    if not items or len(ids) != len(items):
        raise invalid("Укажите разные запчасти в составе комплекта.")
    try:
        with transaction.atomic():
            if Part.objects.filter(pk__in=ids, is_active=True).count() != len(ids):
                raise invalid("Выберите активные запчасти.")
            latest = RepairKit.objects.filter(code=code).order_by("-version").first()
            if base_version is not None and base_version != (latest.version if latest else 0):
                raise invalid(
                    "Код уже используется. Откройте последнюю версию комплекта.",
                    code="kit_conflict",
                    status=409,
                )
            kit = RepairKit.objects.create(
                code=code,
                version=latest.version + 1 if latest else 1,
                name=name,
                board=board,
                author=user,
            )
            RepairKitItem.objects.bulk_create(
                RepairKitItem(
                    kit=kit, part=row["part"], quantity=positive_quantity(row["quantity"])
                )
                for row in items
            )
            return kit
    except IntegrityError as exc:
        raise invalid(
            "Появилась новая версия комплекта. Обновите список.", code="kit_conflict", status=409
        ) from exc
