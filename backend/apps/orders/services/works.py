from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, TypedDict

from django.db import transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.orders.models import OrderWork
from apps.orders.services.orders import lock_editable_order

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
) -> OrderWork:
    order = lock_editable_order(order=order, user=user)
    if not work_type.is_active:
        raise BusinessRuleViolation(
            "Вид работ неактивен",
            code="work_type_inactive",
            rule="",
            fields={"work_type": ["Выберите активный вид работ"]},
        )
    qty = _as_positive_quantity(quantity)
    line_price = _as_money(work_type.price if price is None else price, field="price")
    line_discount = _as_money(discount or "0.00", field="discount")
    return OrderWork.objects.create(
        order=order,
        work_type=work_type,
        quantity=qty,
        price=line_price,
        discount=line_discount,
        performer=performer if performer is not None else order.technician,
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
            )
        )
    return created


@transaction.atomic
def remove_work(*, order_work: OrderWork, user: User) -> None:
    lock_editable_order(order=order_work.order, user=user)
    current = OrderWork.objects.filter(pk=order_work.pk).first()
    if current is None:
        return
    order_work = current
    order_work.delete()
