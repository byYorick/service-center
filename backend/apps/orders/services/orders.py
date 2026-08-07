from __future__ import annotations

import logging
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.roles import ROLE_TECHNICIAN
from apps.accounts.services.permissions import user_role
from apps.common.exceptions import BusinessRuleViolation
from apps.orders.models import (
    ClosureType,
    OrderNumberCounter,
    OrderStatus,
    OrderUrgency,
    RepairOrder,
    StatusChange,
)
from apps.orders.workflow import PRECONDITIONS_BY_TARGET, TRANSITIONS

if TYPE_CHECKING:
    from datetime import datetime

    from apps.accounts.models import User
    from apps.clients.models import Client, Device

logger = logging.getLogger(__name__)

_ORDER_BARCODE_PREFIX = "1"

_CLOSURE_BY_FROM_STATUS: dict[str, str] = {
    OrderStatus.READY: ClosureType.REPAIR,
    OrderStatus.DECLINED: ClosureType.DECLINED,
    OrderStatus.IRREPARABLE: ClosureType.IRREPARABLE,
}


class InvalidTransition(BusinessRuleViolation):
    def __init__(self, detail: str, *, fields: dict[str, list[str]] | None = None) -> None:
        super().__init__(
            detail,
            code="invalid_transition",
            rule="BR-14",
            fields=fields,
        )


class OrderClosed(BusinessRuleViolation):
    def __init__(self, detail: str = "Закрытый заказ нельзя изменять") -> None:
        super().__init__(detail, code="order_closed", rule="BR-20")


def _as_money(value: Decimal | str | None, *, field: str) -> Decimal | None:
    if value is None:
        return None
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    if amount < Decimal("0"):
        raise BusinessRuleViolation(
            "Сумма не может быть отрицательной",
            code="negative_amount",
            rule="",
            fields={field: ["Значение должно быть ≥ 0"]},
        )
    return amount


def _allocate_number(*, year: int) -> str:
    # Блокируем строку счётчика, а не max(number)+1: иначе гонка даст дубликат (BR-13).
    try:
        counter = OrderNumberCounter.objects.select_for_update().get(year=year)
    except OrderNumberCounter.DoesNotExist:
        try:
            OrderNumberCounter.objects.create(year=year, last_value=0)
        except IntegrityError:
            pass
        counter = OrderNumberCounter.objects.select_for_update().get(year=year)
    counter.last_value += 1
    counter.save(update_fields=["last_value"])
    return f"{year}-{counter.last_value:05d}"


def _assign_barcode(order: RepairOrder) -> None:
    # BR-43: тип объекта «заказ» — префикс 1. TODO(слой 12): единый сервис штрихкодов.
    if order.barcode:
        return
    order.barcode = f"{_ORDER_BARCODE_PREFIX}{order.pk:011d}"
    order.save(update_fields=["barcode", "updated_at"])


def ensure_order_editable(order: RepairOrder) -> None:
    """BR-20: после закрытия — только чтение (кроме гарантийного возврата через transition)."""
    # related order на OrderWork/OrderPart может быть устаревшим после transition.
    order.refresh_from_db(fields=["closed_at"])
    if order.closed_at is not None:
        logger.info("order_closed_edit blocked order=%s", order.pk)
        raise OrderClosed()


def _record_status_change(
    *,
    order: RepairOrder,
    from_status: str,
    to_status: str,
    user: User,
    comment: str,
) -> StatusChange:
    # История только append, без update/delete (BR-15).
    return StatusChange.objects.create(
        order=order,
        from_status=from_status,
        to_status=to_status,
        user=user,
        comment=comment.strip(),
    )


def _run_preconditions(
    *,
    order: RepairOrder,
    to_status: str,
    user: User,
    context: dict[str, object],
) -> None:
    for check in PRECONDITIONS_BY_TARGET.get(to_status, []):
        check(order, user, **context)


def _apply_issue_side_effects(
    *,
    order: RepairOrder,
    from_status: str,
    context: dict[str, object],
) -> None:
    order.closed_at = timezone.now()
    # Обмен (BR-25) выставляет closure_type заранее — не перезаписываем при выдаче.
    if order.closure_type != ClosureType.EXCHANGE:
        order.closure_type = _CLOSURE_BY_FROM_STATUS.get(from_status, "")
    # Флаг из context после успешного check_no_outstanding_debt (BR-17).
    if context.get("issued_with_debt"):
        order.issued_with_debt = True


def _apply_warranty_return_side_effects(*, order: RepairOrder) -> None:
    order.closed_at = None
    order.closure_type = ""
    order.issued_with_debt = False


@transaction.atomic
def create(
    *,
    client: Client,
    device: Device,
    defect_declared: str,
    receptionist: User,
    completeness: str = "",
    appearance: str = "",
    urgency: str = OrderUrgency.NORMAL,
    promised_at: datetime | None = None,
    estimate: Decimal | str | None = None,
    discount: Decimal | str | None = None,
    warranty_days: int | None = None,
    diagnosis: str = "",
    technician: User | None = None,
) -> RepairOrder:
    if device.client_id != client.pk:
        raise BusinessRuleViolation(
            "Оборудование принадлежит другому клиенту",
            code="device_client_mismatch",
            rule="",
            fields={"device": ["Выберите оборудование этого клиента"]},
        )
    if urgency not in OrderUrgency.values:
        raise BusinessRuleViolation(
            "Неизвестная срочность",
            code="invalid_urgency",
            rule="",
            fields={"urgency": ["Выберите допустимое значение"]},
        )

    defect = defect_declared.strip()
    if not defect:
        raise BusinessRuleViolation(
            "Укажите заявленную неисправность",
            code="defect_required",
            rule="",
            fields={"defect_declared": ["Обязательное поле"]},
        )

    now = timezone.now()
    number = _allocate_number(year=timezone.localdate().year)
    estimate_amount = _as_money(estimate, field="estimate")
    discount_amount = _as_money(discount, field="discount") or Decimal("0.00")

    if technician is not None and user_role(technician) != ROLE_TECHNICIAN:
        raise BusinessRuleViolation(
            "Назначить можно только пользователя с ролью мастера",
            code="invalid_technician",
            rule="",
            fields={"technician": ["Выберите мастера"]},
        )

    order = RepairOrder.objects.create(
        number=number,
        client=client,
        device=device,
        status=OrderStatus.ACCEPTED,
        receptionist=receptionist,
        technician=technician,
        accepted_at=now,
        promised_at=promised_at,
        defect_declared=defect,
        completeness=completeness.strip(),
        appearance=appearance.strip(),
        diagnosis=diagnosis.strip(),
        urgency=urgency,
        estimate=estimate_amount,
        discount=discount_amount,
        warranty_days=30 if warranty_days is None else warranty_days,
    )
    _assign_barcode(order)
    _record_status_change(
        order=order,
        from_status="",
        to_status=OrderStatus.ACCEPTED,
        user=receptionist,
        comment="Приём оборудования",
    )
    return order


@transaction.atomic
def transition(
    *,
    order: RepairOrder,
    to_status: str,
    user: User,
    comment: str = "",
    **context: object,
) -> RepairOrder:
    order = RepairOrder.objects.select_for_update().get(pk=order.pk)
    allowed = TRANSITIONS.get(order.status, [])
    if to_status not in allowed:
        logger.info(
            "invalid_transition order=%s from=%s to=%s",
            order.pk,
            order.status,
            to_status,
        )
        raise InvalidTransition(
            f"Переход из «{order.status}» в «{to_status}» запрещён",
            fields={"to_status": ["Недопустимый переход"]},
        )

    _run_preconditions(order=order, to_status=to_status, user=user, context=context)

    from_status = order.status
    order.status = to_status
    if to_status == OrderStatus.ISSUED:
        _apply_issue_side_effects(
            order=order,
            from_status=from_status,
            context=context,
        )
    elif to_status == OrderStatus.WARRANTY_RETURN:
        _apply_warranty_return_side_effects(order=order)

    order.save()
    _record_status_change(
        order=order,
        from_status=from_status,
        to_status=to_status,
        user=user,
        comment=comment,
    )
    return order


def available_transitions(
    order: RepairOrder,
    user: User,
    **context: object,
) -> list[str]:
    """Список целевых статусов, проходящих TRANSITIONS и предусловия."""
    result: list[str] = []
    for to_status in TRANSITIONS.get(order.status, []):
        try:
            _run_preconditions(order=order, to_status=to_status, user=user, context=context)
        except BusinessRuleViolation:
            continue
        result.append(to_status)
    return result


@transaction.atomic
def assign_technician(*, order: RepairOrder, user: User, technician: User) -> RepairOrder:
    order = RepairOrder.objects.select_for_update().get(pk=order.pk)
    ensure_order_editable(order)
    if user_role(technician) != ROLE_TECHNICIAN:
        raise BusinessRuleViolation(
            "Назначить можно только пользователя с ролью мастера",
            code="invalid_technician",
            rule="",
            fields={"technician": ["Выберите мастера"]},
        )
    order.technician = technician
    order.save(update_fields=["technician", "updated_at"])
    return order


@transaction.atomic
def update(*, order: RepairOrder, **fields: object) -> RepairOrder:
    """Правка незакрытых полей карточки (диагноз, срок, скидка и т.п.)."""
    order = RepairOrder.objects.select_for_update().get(pk=order.pk)
    ensure_order_editable(order)

    if "diagnosis" in fields:
        order.diagnosis = str(fields["diagnosis"] or "").strip()
    if "promised_at" in fields:
        order.promised_at = fields["promised_at"]  # type: ignore[assignment]
    if "urgency" in fields:
        urgency = str(fields["urgency"])
        if urgency not in OrderUrgency.values:
            raise BusinessRuleViolation(
                "Неизвестная срочность",
                code="invalid_urgency",
                rule="",
                fields={"urgency": ["Выберите допустимое значение"]},
            )
        order.urgency = urgency
    if "discount" in fields:
        order.discount = _as_money(fields["discount"], field="discount") or Decimal("0.00")  # type: ignore[arg-type]
    if "estimate" in fields:
        order.estimate = _as_money(fields["estimate"], field="estimate")  # type: ignore[arg-type]
    if "completeness" in fields:
        order.completeness = str(fields["completeness"] or "").strip()
    if "appearance" in fields:
        order.appearance = str(fields["appearance"] or "").strip()
    if "warranty_days" in fields:
        order.warranty_days = int(fields["warranty_days"])  # type: ignore[arg-type]

    order.save()
    return order
