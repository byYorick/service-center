from __future__ import annotations

from typing import TYPE_CHECKING

from django.db import IntegrityError, transaction
from django.db.models import Max

from apps.common.exceptions import BusinessRuleViolation
from apps.diagnostics.permissions import is_diagnostics_admin
from apps.diagnostics.services.files import bind_quality_attachments
from apps.orders.models import OrderStatus
from apps.orders.services import orders
from apps.quality import selectors
from apps.quality.models import (
    ProtocolOutcome,
    ResultOutcome,
    TestProtocol,
    TestResult,
    TestTemplate,
)

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.orders.models import RepairOrder


def quality_error(code: str, message: str, status: int = 409) -> BusinessRuleViolation:
    return BusinessRuleViolation(message, code=code, rule="D04", status_code=status)


def _normalize_item(item: dict) -> dict:
    return {
        "code": item["code"],
        "label": item["label"],
        "required": item["required"],
        "needs_measurement": bool(item.get("needs_measurement")),
        "needs_mode": bool(item.get("needs_mode")),
        "needs_load": bool(item.get("needs_load")),
        "needs_duration": bool(item.get("needs_duration")),
    }


@transaction.atomic
def publish_template(
    *, user: User, code: str, name: str, items: list[dict], equipment_kind: str = ""
) -> TestTemplate:
    codes = {item["code"] for item in items}
    if len(codes) != len(items) or not any(item["required"] for item in items):
        raise quality_error(
            "invalid_test_template",
            "Укажите уникальные коды и хотя бы один обязательный пункт.",
            400,
        )
    items = [_normalize_item(item) for item in items]
    current = (
        TestTemplate.objects.filter(code=code).aggregate(version=Max("version"))["version"] or 0
    )
    try:
        with transaction.atomic():
            return TestTemplate.objects.create(
                code=code,
                name=name,
                version=current + 1,
                items=items,
                author=user,
                equipment_kind=equipment_kind,
            )
    except IntegrityError as exc:
        if TestTemplate.objects.filter(code=code, version=current + 1).exists():
            raise quality_error(
                "quality_template_version_conflict",
                "Другой сотрудник уже опубликовал версию. Обновите список.",
            ) from exc
        raise


def _get_outcome(*, template: TestTemplate, results: list[dict], user: User) -> str:
    expected = {item["code"] for item in template.items}
    provided = {row["item_code"] for row in results}
    if not results or len(provided) != len(results) or not provided <= expected:
        raise quality_error(
            "quality_invalid_items", "Укажите разные пункты выбранного шаблона.", 400
        )
    for row in results:
        if row.get("measured") is not None and not row.get("unit", "").strip():
            raise quality_error("quality_unit_required", "Укажите единицу измерения.", 400)
        if row["status"] == ResultOutcome.NOT_APPLICABLE:
            if not is_diagnostics_admin(user):
                raise quality_error(
                    "quality_exception_forbidden", "Пропуск испытания согласует администратор.", 403
                )
            if not row.get("exception_reason", "").strip():
                raise quality_error(
                    "quality_exception_reason", "Укажите причину неприменимости.", 400
                )
    outcomes = {row["status"] for row in results}
    if ResultOutcome.FAIL in outcomes:
        if not any(
            row.get("note", "").strip() for row in results if row["status"] == ResultOutcome.FAIL
        ):
            raise quality_error(
                "quality_return_reason",
                "Укажите причину возврата в ремонт в непройденной проверке.",
                400,
            )
        return ProtocolOutcome.FAIL
    required = {item["code"] for item in template.items if item["required"]}
    if not required <= provided or ResultOutcome.PASS not in outcomes:
        raise quality_error(
            "quality_required_items",
            "Заполните обязательные пункты и отметьте хотя бы одну пройденную проверку.",
            400,
        )
    return ProtocolOutcome.PASS


def _equipment_label(order: RepairOrder) -> str:
    model = order.equipment_model
    revision = order.equipment_revision
    if not model:
        return ""
    return " · ".join(
        value
        for value in (model.manufacturer, model.name, revision.code if revision else "")
        if value
    )


@transaction.atomic
def record_protocol(
    *, order: RepairOrder, user: User, template: TestTemplate, results: list[dict]
) -> TestProtocol:
    order = orders.lock_editable_order(order=order, user=user)
    cycle = selectors.latest_cycle(order)
    if order.status != OrderStatus.QUALITY_CHECK or cycle is None:
        raise quality_error("quality_order_stage", "Переведите заказ на контроль качества.")
    if not selectors.current_templates().filter(pk=template.pk).exists():
        raise quality_error("quality_template_outdated", "Выберите актуальную версию шаблона.")
    if not selectors.current_templates(order=order).filter(pk=template.pk).exists():
        raise quality_error(
            "quality_template_equipment",
            "Выбранный шаблон не применяется к этому виду оборудования.",
        )
    outcome = _get_outcome(template=template, results=results, user=user)
    protocol = TestProtocol.objects.create(
        order=order,
        started_at_status=cycle,
        template=template,
        author=user,
        outcome=outcome,
        template_snapshot={
            "code": template.code,
            "name": template.name,
            "version": template.version,
            "equipment_kind": template.equipment_kind,
            "items": template.items,
        },
        equipment_label=_equipment_label(order),
        repair_digest=selectors.repair_digest(order),
    )
    TestResult.objects.bulk_create([TestResult(protocol=protocol, **row) for row in results])
    bind_quality_attachments(order=order, protocol=protocol)
    if outcome == ProtocolOutcome.FAIL:
        reasons = [
            row["note"].strip()
            for row in results
            if row["status"] == ResultOutcome.FAIL and row.get("note", "").strip()
        ]
        orders.transition(
            order=order,
            to_status=OrderStatus.IN_REPAIR,
            user=user,
            quality_protocol_id=protocol.pk,
            comment=f"Протокол №{protocol.pk}. Возврат в ремонт. " + " · ".join(reasons),
        )
    return protocol


def require_current_pass(order: RepairOrder, *, allow_legacy_ready: bool = False) -> None:
    cycle = selectors.latest_cycle(order)
    if cycle is None and allow_legacy_ready:
        return
    protocol = order.quality_protocols.filter(started_at_status=cycle).first() if cycle else None
    if protocol is None or protocol.outcome != ProtocolOutcome.PASS:
        raise quality_error(
            "quality_pass_required", "Зафиксируйте успешный протокол контроля качества."
        )
    if protocol.repair_digest != selectors.repair_digest(order):
        raise quality_error(
            "quality_pass_stale",
            "После испытаний изменились сведения о ремонте. Повторите контроль качества.",
        )
