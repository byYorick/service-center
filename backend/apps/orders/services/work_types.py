from __future__ import annotations

from decimal import Decimal

from django.db import transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.orders.models import WorkType


def _as_money(value: Decimal | str) -> Decimal:
    if isinstance(value, Decimal):
        amount = value
    else:
        amount = Decimal(str(value))
    if amount < Decimal("0"):
        raise BusinessRuleViolation(
            "Цена не может быть отрицательной",
            code="negative_price",
            rule="",
            fields={"price": ["Цена должна быть ≥ 0"]},
        )
    return amount


@transaction.atomic
def create_work_type(
    *,
    name: str,
    price: Decimal | str = "0.00",
    default_duration: int = 0,
    category: str = "",
    is_active: bool = True,
) -> WorkType:
    return WorkType.objects.create(
        name=name.strip(),
        price=_as_money(price),
        default_duration=default_duration,
        category=category.strip(),
        is_active=is_active,
    )


@transaction.atomic
def update_work_type(
    *,
    work_type: WorkType,
    name: str | None = None,
    price: Decimal | str | None = None,
    default_duration: int | None = None,
    category: str | None = None,
    is_active: bool | None = None,
) -> WorkType:
    if name is not None:
        work_type.name = name.strip()
    if price is not None:
        work_type.price = _as_money(price)
    if default_duration is not None:
        work_type.default_duration = default_duration
    if category is not None:
        work_type.category = category.strip()
    if is_active is not None:
        work_type.is_active = is_active
    work_type.save()
    return work_type


@transaction.atomic
def deactivate_work_type(*, work_type: WorkType) -> WorkType:
    work_type.is_active = False
    work_type.save(update_fields=["is_active", "updated_at"])
    return work_type
