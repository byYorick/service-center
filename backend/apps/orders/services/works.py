from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, TypedDict

from django.db import transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.orders.models import OrderWork
from apps.orders.services.orders import check_reduced_total, lock_editable_order

if TYPE_CHECKING:
    from collections.abc import Sequence

    from apps.accounts.models import User
    from apps.orders.models import RepairOrder, WorkType


class WorkItemInput(TypedDict, total=False):
    work_type: WorkType
    quantity: Decimal | str
    price: Decimal | str | None
    discount: Decimal | str | None
    performer: User | None
    duration_minutes: int | None


def _as_money(value: Decimal | str, *, field: str) -> Decimal:
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    if amount < Decimal("0"):
        raise BusinessRuleViolation(
            "Сумма не может быть отрицательной",
            code="negative_amount",
            rule="",
            fields={field: ["Значение должно быть ≥ 0"]},
        )
    return amount


def _as_positive_quantity(value: Decimal | str) -> Decimal:
    qty = value if isinstance(value, Decimal) else Decimal(str(value))
    if qty <= Decimal("0"):
        raise BusinessRuleViolation(
            "Количество должно быть больше нуля",
            code="non_positive_quantity",
            rule="",
            fields={"quantity": ["Укажите количество больше нуля"]},
        )
    return qty


@transaction.atomic
def add_work(
    *,
    order: RepairOrder,
    work_type: WorkType,
    user: User,
    quantity: Decimal | str = "1",
    price: Decimal | str | None = None,
    discount: Decimal | str | None = None,
    performer: User | None = None,
    duration_minutes: int | None = None,
) -> OrderWork:
    order = lock_editable_order(order=order, user=user)
    if not work_type.is_active:
        raise BusinessRuleViolation(
            "Вид работ неактивен",
            code="work_type_inactive",
            rule="",
            fields={"work_type": ["Выберите активный вид работ"]},
        )
    if duration_minutes is not None and not 0 <= duration_minutes <= 32767:
        raise BusinessRuleViolation(
            "Укажите время работы от 0 до 32767 минут.",
            code="invalid_work_duration",
            rule="",
            fields={"duration_minutes": ["Некорректное время работы."]},
        )
    qty = _as_positive_quantity(quantity)
    line_price = _as_money(work_type.price if price is None else price, field="price")
    line_discount = _as_money(discount or "0.00", field="discount")
    if line_discount > qty * line_price:
        raise BusinessRuleViolation(
            "Скидка превышает стоимость работы.",
            code="discount_exceeds_total",
            rule="BR-18",
            fields={"discount": ["Уменьшите скидку"]},
        )
    return OrderWork.objects.create(
        order=order,
        work_type=work_type,
        quantity=qty,
        price=line_price,
        discount=line_discount,
        performer=performer if performer is not None else order.technician,
        duration_minutes=duration_minutes,
    )


@transaction.atomic
def add_works(
    *,
    order: RepairOrder,
    items: Sequence[WorkItemInput],
    user: User,
) -> list[OrderWork]:
    """Пакетное добавление работ в одной транзакции (all-or-nothing)."""
    if not items:
        raise BusinessRuleViolation(
            "Добавьте хотя бы одну позицию",
            code="items_required",
            rule="",
            fields={"items": ["Добавьте хотя бы одну позицию"]},
        )
    created: list[OrderWork] = []
    for item in items:
        created.append(
            add_work(
                order=order,
                work_type=item["work_type"],
                user=user,
                quantity=item.get("quantity", "1"),
                price=item.get("price"),
                discount=item.get("discount"),
                performer=item.get("performer"),
                duration_minutes=item.get("duration_minutes"),
            )
        )
    return created


@transaction.atomic
def remove_work(*, order_work: OrderWork, user: User) -> None:
    order = lock_editable_order(order=order_work.order, user=user)
    current = OrderWork.objects.filter(pk=order_work.pk).first()
    if current is None:
        return
    order_work = current
    order_work.delete()
    check_reduced_total(order=order)
