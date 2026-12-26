from django.db.models import Sum

from apps.common.exceptions import BusinessRuleViolation
from apps.printing.models import SharedLayout
from apps.warehouse.models import StockMovement


def publish(*, category, media, purpose, lines, user):
    if not any(row["field"] not in ("none", "custom") for row in lines):
        raise BusinessRuleViolation(
            "Выберите хотя бы одно поле карточки.", code="empty_layout", rule=""
        )
    return SharedLayout.objects.update_or_create(
        category=category, media=media, purpose=purpose, defaults={"author": user, "lines": lines}
    )[0]


def addresses(purchase):
    """Факт размещения, без подсказок из карточки."""
    return list(
        StockMovement.objects.filter(
            lot_id__in=purchase.items.values("lot_id"), location__kind="cell", owner=None
        )
        .values(
            "lot_id",
            "location_id",
            "location__code",
            "location__name",
            "lot__part_id",
            "lot__part__category_id",
        )
        .annotate(balance=Sum("quantity"))
        .filter(balance__gt=0)
        .order_by("location__code", "lot_id")
    )
