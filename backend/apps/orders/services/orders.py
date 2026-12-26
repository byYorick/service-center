from __future__ import annotations

import logging
from datetime import timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import transaction
from django.utils import timezone

from apps.accounts.roles import REPAIR_ASSIGNEE_ROLES, ROLE_TECHNICIAN
from apps.accounts.services.permissions import user_role
from apps.common.exceptions import BusinessRuleViolation
from apps.common.models import CompanySettings
from apps.common.services.amounts import non_negative_money
from apps.diagnostics.models import EstimateChange
from apps.orders.models import (
    ClosureType,
    OrderStatus,
    OrderUrgency,
    RepairOrder,
    StatusChange,
)
from apps.orders.services.numbering import allocate_number
from apps.orders.workflow import PRECONDITIONS_BY_TARGET, TRANSITIONS
from apps.printing.services import barcode as barcode_service

if TYPE_CHECKING:
    from datetime import datetime

    from apps.accounts.models import User
    from apps.clients.models import Client, Device
    from apps.warehouse.models import StorageLocation

logger = logging.getLogger(__name__)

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


def _optional_money(value: Decimal | str | None, *, field: str) -> Decimal | None:
    if value is None:
        return None
    return non_negative_money(value, field=field)


def _default_warranty_days() -> int:
    return CompanySettings.get_solo().default_warranty_days


def _assign_barcode(order: RepairOrder) -> None:
    barcode_service.assign_if_empty(order)


def _lock_visible_order(*, order: RepairOrder, user: User) -> RepairOrder:
    queryset = RepairOrder.objects.select_for_update()
    if user_role(user) == ROLE_TECHNICIAN:
        queryset = queryset.filter(technician=user)
    try:
        return queryset.get(pk=order.pk)
    except RepairOrder.DoesNotExist as exc:
        raise BusinessRuleViolation(
            "Заказ не найден", code="order_not_found", rule="BR-40", status_code=404
        ) from exc


def lock_editable_order(*, order: RepairOrder, user: User) -> RepairOrder:
    """Сериализует изменение заказа с выдачей (BR-20) и назначением мастера (BR-40)."""
    order = _lock_visible_order(order=order, user=user)
    if order.closed_at is not None:
        logger.info("order_closed_edit blocked order=%s", order.pk)
        raise OrderClosed()
    return order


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
        from apps.orders.selectors import order_debt

        order.issued_with_debt = order_debt(order=order) > 0


def _validate_technician(technician: User) -> None:
    if not technician.is_active or user_role(technician) not in REPAIR_ASSIGNEE_ROLES:
        raise BusinessRuleViolation(
            "Назначить можно активного мастера или администратора",
            code="invalid_technician",
            rule="",
            fields={"technician": ["Выберите мастера"]},
        )


def _validate_create_inputs(
    *,
    client: Client,
    device: Device,
    defect_declared: str,
    urgency: str,
    technician: User | None,
) -> str:
    if not client.is_active or not device.is_active:
        raise BusinessRuleViolation(
            "Для приёмки выберите активного клиента и активное оборудование",
            code="inactive_intake_record",
            rule="",
        )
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
    if technician is not None:
        _validate_technician(technician)
    return defect


def _create_order_row(
    *,
    client: Client,
    device: Device,
    defect: str,
    receptionist: User,
    completeness: str,
    appearance: str,
    urgency: str,
    promised_at: datetime | None,
    estimate_amount: Decimal | None,
    discount_amount: Decimal,
    warranty_days: int,
    diagnosis: str,
    technician: User | None,
    warranty_of: RepairOrder | None,
    status_comment: str,
    device_location: StorageLocation | None = None,
) -> RepairOrder:
    from apps.orders.services.equipment import validate_device_location

    validate_device_location(device_location)
    now = timezone.now()
    order = RepairOrder.objects.create(
        number=allocate_number(year=timezone.localdate().year),
        client=client,
        device=device,
        equipment_model_id=device.equipment_model_id,
        equipment_revision_id=device.equipment_revision_id,
        device_location=device_location,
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
        warranty_days=warranty_days,
        warranty_of=warranty_of,
    )
    if estimate_amount is not None:
        EstimateChange.objects.create(
            order=order, author=receptionist, previous=None, amount=estimate_amount
        )
    _assign_barcode(order)
    _record_status_change(
        order=order,
        from_status="",
        to_status=OrderStatus.ACCEPTED,
        user=receptionist,
        comment=status_comment,
    )
    return order


@transaction.atomic
def create(
    *,
    client: Client,
    device: Device,
    defect_declared: str = "",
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
    device_location: StorageLocation | None = None,
) -> RepairOrder:
    defect = _validate_create_inputs(
        client=client,
        device=device,
        defect_declared=defect_declared,
        urgency=urgency,
        technician=technician,
    )
    return _create_order_row(
        client=client,
        device=device,
        defect=defect,
        receptionist=receptionist,
        completeness=completeness,
        appearance=appearance,
        urgency=urgency,
        promised_at=promised_at,
        estimate_amount=_optional_money(estimate, field="estimate"),
        discount_amount=_optional_money(discount, field="discount") or Decimal("0.00"),
        warranty_days=_default_warranty_days() if warranty_days is None else warranty_days,
        diagnosis=diagnosis,
        technician=technician,
        warranty_of=None,
        status_comment="Приём оборудования",
        device_location=device_location,
    )


@transaction.atomic
def create_many(
    *,
    client: Client,
    items: list[dict],
    receptionist: User,
    urgency: str = OrderUrgency.NORMAL,
    promised_at: datetime | None = None,
    estimate: Decimal | str | None = None,
    discount: Decimal | str | None = None,
    warranty_days: int | None = None,
    diagnosis: str = "",
    technician: User | None = None,
) -> list[RepairOrder]:
    """Массовый приём: один клиент, несколько аппаратов — атомарно."""
    if not items:
        raise BusinessRuleViolation(
            "Добавьте хотя бы одно оборудование",
            code="items_required",
            rule="",
            fields={"items": ["Добавьте хотя бы одну позицию"]},
        )
    device_ids = [item["device"].pk for item in items]
    if len(device_ids) != len(set(device_ids)):
        raise BusinessRuleViolation(
            "Одно оборудование нельзя принять дважды в одном приёме",
            code="duplicate_device",
            rule="",
            fields={"items": ["Уберите повторяющееся оборудование"]},
        )
    estimate_amount = _optional_money(estimate, field="estimate")
    discount_amount = _optional_money(discount, field="discount") or Decimal("0.00")
    warranty = _default_warranty_days() if warranty_days is None else warranty_days
    created: list[RepairOrder] = []
    for item in items:
        assignee = item.get("technician", technician)
        amount = (
            _optional_money(item["estimate"], field="estimate")
            if "estimate" in item
            else estimate_amount
        )
        device: Device = item["device"]
        defect = _validate_create_inputs(
            client=client,
            device=device,
            defect_declared=str(item.get("defect_declared", "")),
            urgency=urgency,
            technician=assignee,
        )
        created.append(
            _create_order_row(
                client=client,
                device=device,
                defect=defect,
                receptionist=receptionist,
                completeness=str(item.get("completeness", "")),
                appearance=str(item.get("appearance", "")),
                urgency=urgency,
                promised_at=item.get("promised_at", promised_at),
                estimate_amount=amount,
                discount_amount=discount_amount,
                warranty_days=warranty,
                diagnosis=diagnosis,
                technician=assignee,
                warranty_of=None,
                status_comment="Приём оборудования",
                device_location=item.get("device_location"),
            )
        )
    return created


def _assert_warranty_source_eligible(*, source: RepairOrder) -> None:
    if source.status != OrderStatus.ISSUED:
        logger.info("warranty_return not_issued order=%s status=%s", source.pk, source.status)
        raise BusinessRuleViolation(
            "Гарантийный возврат возможен только для выданного заказа",
            code="order_not_issued",
            rule="BR-20",
            fields={"status": ["Заказ должен быть в статусе «выдан»"]},
        )
    if source.closed_at is None:
        logger.info("warranty_return missing_closed_at order=%s", source.pk)
        raise BusinessRuleViolation(
            "У выданного заказа отсутствует дата закрытия",
            code="closed_at_required",
            rule="BR-20",
            fields={"closed_at": ["Нельзя открыть гарантию без даты закрытия"]},
        )
    warranty_until = source.closed_at + timedelta(days=source.warranty_days)
    if timezone.now() > warranty_until:
        logger.info("warranty_return expired order=%s until=%s", source.pk, warranty_until)
        raise BusinessRuleViolation(
            "Срок гарантии истёк",
            code="warranty_expired",
            rule="BR-20",
            fields={"warranty_days": ["Срок гарантии по исходному заказу истёк"]},
        )


@transaction.atomic
def open_warranty_return(
    *,
    order: RepairOrder,
    user: User,
    defect_declared: str = "",
    completeness: str = "",
    appearance: str = "",
    urgency: str = OrderUrgency.NORMAL,
    promised_at: datetime | None = None,
    estimate: Decimal | str | None = None,
    discount: Decimal | str | None = None,
    warranty_days: int | None = None,
    diagnosis: str = "",
    technician: User | None = None,
    comment: str = "",
) -> RepairOrder:
    """BR-20: новый заказ по гарантии; исходный остаётся issued."""
    source = RepairOrder.objects.select_for_update().get(pk=order.pk)
    _assert_warranty_source_eligible(source=source)
    defect = _validate_create_inputs(
        client=source.client,
        device=source.device,
        defect_declared=defect_declared,
        urgency=urgency,
        technician=technician,
    )
    status_comment = comment.strip() or f"Гарантийный возврат по заказу {source.number}"
    return _create_order_row(
        client=source.client,
        device=source.device,
        defect=defect,
        receptionist=user,
        completeness=completeness,
        appearance=appearance,
        urgency=urgency,
        promised_at=promised_at,
        estimate_amount=_optional_money(estimate, field="estimate"),
        discount_amount=_optional_money(discount, field="discount") or Decimal("0.00"),
        warranty_days=_default_warranty_days() if warranty_days is None else warranty_days,
        diagnosis=diagnosis,
        technician=technician,
        warranty_of=source,
        status_comment=status_comment,
    )


def _check_confirmation(order: RepairOrder, expected: dict) -> None:
    """Сверяем подтверждённые в интерфейсе данные после блокировки заказа."""
    from apps.orders import selectors

    money = selectors.order_money(order=order)
    if (
        expected["status"] != order.status
        or expected["client"] != order.client_id
        or expected["total"] != money.total
        or expected["debt"] != money.debt
    ):
        raise BusinessRuleViolation(
            "Статус или расчёты изменились. Проверьте заказ и подтвердите переход заново.",
            code="order_confirmation_stale",
            rule="BR-14",
            status_code=409,
        )


@transaction.atomic
def transition(
    *,
    order: RepairOrder,
    to_status: str,
    user: User,
    comment: str = "",
    expected: dict | None = None,
    **context: object,
) -> RepairOrder:
    order = _lock_visible_order(order=order, user=user)
    if expected is not None:
        _check_confirmation(order, expected)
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

    # При записи не используем данные предварительного просмотра.
    context.pop("preview_debt", None)
    _run_preconditions(order=order, to_status=to_status, user=user, context=context)
    from apps.orders.services import requirements

    if to_status in requirements.CANCEL_STATUSES:
        requirements.cancel_for_failed_order(order=order, user=user)

    from_status = order.status
    order.status = to_status
    if to_status == OrderStatus.ISSUED:
        _apply_issue_side_effects(
            order=order,
            from_status=from_status,
            context=context,
        )
        if order.issued_with_debt and not comment.strip():
            raise BusinessRuleViolation(
                "При выдаче с долгом укажите комментарий",
                code="debt_issue_comment_required",
                rule="BR-17",
                fields={"comment": ["Обязательное поле"]},
            )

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
    return [
        target for target, reason in transition_checks(order, user, **context).items() if not reason
    ]


def transition_checks(order: RepairOrder, user: User, **context: object) -> dict[str, str]:
    """Причина первого отказа для каждой дуги. При записи проверяем заново под блокировкой."""
    result = {}
    for target in TRANSITIONS.get(order.status, []):
        try:
            _run_preconditions(order=order, to_status=target, user=user, context=context)
        except BusinessRuleViolation as exc:
            result[target] = exc.detail
        else:
            result[target] = ""
    return result


def order_navigation(order: RepairOrder, user: User, *, debt: Decimal) -> dict:
    if not user.has_perm("orders.change_repairorder"):
        checks = dict.fromkeys(TRANSITIONS[order.status], "Нет прав на смену статуса.")
    else:
        checks = transition_checks(order, user, preview_debt=debt)
    debt_exception = False
    if (
        debt > 0
        and checks.get(OrderStatus.ISSUED)
        and user.has_perm("orders.change_repairorder")
        and user.has_perm("orders.close_order_with_debt")
    ):
        try:
            _run_preconditions(
                order=order,
                to_status=OrderStatus.ISSUED,
                user=user,
                context={"issued_with_debt": True, "preview_debt": debt},
            )
        except BusinessRuleViolation:
            pass
        else:
            debt_exception = True
    return {
        "routes": TRANSITIONS,
        "blocked": {target: reason for target, reason in checks.items() if reason},
        "can_issue_with_debt": debt_exception,
    }


@transaction.atomic
def assign_technician(*, order: RepairOrder, user: User, technician: User) -> RepairOrder:
    order = lock_editable_order(order=order, user=user)
    _validate_technician(technician)
    order.technician = technician
    order.save(update_fields=["technician", "updated_at"])
    return order


def check_reduced_total(*, order: RepairOrder) -> None:
    """BR-31. Вызывается внутри транзакции с блокировкой заказа после уменьшения суммы."""
    from apps.orders import selectors

    if not order.payments.exists():
        return
    money = selectors.order_money(order=order)
    if money.paid + money.deposit_applied > 0 and money.debt < 0:
        raise BusinessRuleViolation(
            "Сумма заказа станет меньше внесённых оплат и зачтённых залогов. "
            "Проверьте расчёты и оформите возврат до изменения заказа.",
            code="order_overpay",
            rule="BR-31",
            status_code=409,
        )


def change_estimate(*, order: RepairOrder, user: User, amount: Decimal | None) -> None:
    """Вызывается под блокировкой заказа в транзакции сохранения."""
    if order.estimate != amount:
        EstimateChange.objects.create(
            order=order, author=user, previous=order.estimate, amount=amount
        )
        order.estimate = amount


@transaction.atomic
def update(*, order: RepairOrder, user: User, **fields: object) -> RepairOrder:
    """Правка незакрытых полей карточки (диагноз, срок, скидка и т.п.)."""
    order = lock_editable_order(order=order, user=user)

    if "defect_declared" in fields:
        order.defect_declared = str(fields["defect_declared"] or "").strip()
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
        previous_discount = order.discount
        order.discount = _optional_money(fields["discount"], field="discount") or Decimal("0.00")  # type: ignore[arg-type]
        if order.discount > previous_discount:
            check_reduced_total(order=order)
    if "estimate" in fields:
        amount = _optional_money(fields["estimate"], field="estimate")  # type: ignore[arg-type]
        change_estimate(order=order, user=user, amount=amount)
    if "completeness" in fields:
        order.completeness = str(fields["completeness"] or "").strip()
    if "appearance" in fields:
        order.appearance = str(fields["appearance"] or "").strip()
    if "warranty_days" in fields:
        order.warranty_days = int(fields["warranty_days"])  # type: ignore[arg-type]

    order.save()
    return order


def bulk_transition(
    *,
    order_ids: list[int],
    to_status: str,
    user: User,
    comment: str = "",
    issued_with_debt: bool = False,
    expected: dict[str, dict] | None = None,
) -> dict[str, list]:
    """Переход статусов по списку id: каждый заказ отдельно (частичный успех ок)."""
    from apps.orders import selectors

    succeeded: list[int] = []
    failed: list[dict[str, object]] = []
    rows = selectors.orders_visible_to(user=user).filter(pk__in=order_ids)
    # При защищённом повторе блокировки удерживаются до записи общего результата.
    if transaction.get_connection().in_atomic_block:
        rows = rows.select_for_update(of=("self",)).order_by("pk")
    visible = {order.pk: order for order in rows}
    for order_id in order_ids:
        order = visible.get(order_id)
        if order is None:
            failed.append(
                {
                    "id": order_id,
                    "detail": "Заказ не найден или недоступен",
                    "code": "not_found",
                    "rule": "BR-40",
                }
            )
            continue
        try:
            transition(
                order=order,
                to_status=to_status,
                user=user,
                comment=comment,
                issued_with_debt=issued_with_debt,
                expected=expected[str(order_id)] if expected is not None else None,
            )
            succeeded.append(order_id)
        except BusinessRuleViolation as exc:
            failed.append(
                {
                    "id": order_id,
                    "detail": exc.detail,
                    "code": exc.code,
                    "rule": exc.rule,
                }
            )
    return {"succeeded": succeeded, "failed": failed}
