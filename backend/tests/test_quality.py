from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connection
from PIL import Image
from rest_framework.test import APIClient

from apps.common.exceptions import BusinessRuleViolation
from apps.diagnostics.models import OrderAttachment
from apps.documents.services.context import technical_conclusion_context
from apps.loaners.models import LoanerResolution
from apps.orders.models import OrderStatus
from apps.orders.services import orders
from apps.quality.models import TestProtocol as QualityProtocol
from apps.quality.models import TestTemplate as QualityTemplate
from apps.quality.services import protocols
from tests.factories import (
    LoanerIssueFactory,
    OrderWorkFactory,
    RepairOrderFactory,
    make_admin,
    make_receptionist,
    make_technician,
)

pytestmark = pytest.mark.django_db
BASE = "/api/v1"


def _checks(status="pass"):
    return [
        {"item_code": "visual", "status": status, "note": "Сбой" if status == "fail" else ""},
        {"item_code": "functional", "status": "pass", "measured": "0", "unit": "В"},
    ]


def _send(api, url, target):
    return api.post(url + "transition/", {"to_status": target}, format="json")


def _basic():
    return QualityTemplate.objects.get(code="basic", version=1)


def test_equipment_template_only_lists_and_accepts_matching_orders(api_client):
    admin = make_admin()
    api_client.force_authenticate(admin)
    template_url = BASE + "/quality/templates/"
    items = [{"code": "visual", "label": "Осмотр"}]
    publication = api_client.post(
        template_url,
        {"code": "ups", "name": "Осмотр ИБП", "equipment_kind": "ИБП", "items": items},
        format="json",
    )
    assert publication.status_code == 201, publication.data
    template = publication.data["id"]
    ups = RepairOrderFactory(device__kind="ИБП", status=OrderStatus.IN_REPAIR)
    other = RepairOrderFactory(device__kind="Инвертор", status=OrderStatus.IN_REPAIR)
    inverter = QualityTemplate.objects.get(code="inverter", version=1)
    for order, expected in (
        (ups, {template, _basic().pk}),
        (other, {_basic().pk, inverter.pk}),
    ):
        listed = api_client.get(template_url, {"order": order.pk})
        assert {row["id"] for row in listed.data["results"]} == expected

    for order, expected_status in ((ups, 201), (other, 409)):
        order_url = BASE + f"/orders/{order.pk}/"
        assert _send(api_client, order_url, "quality_check").status_code == 200
        response = api_client.post(
            order_url + "quality/",
            {"template": template, "results": [{"item_code": "visual", "status": "pass"}]},
            format="json",
        )
        assert response.status_code == expected_status, response.data
        if expected_status == 201:
            assert response.data["template_snapshot"]["equipment_kind"] == "ИБП"
        else:
            assert response.data["code"] == "quality_template_equipment"

    api_client.force_authenticate(make_technician())
    assert api_client.get(template_url, {"order": ups.pk}).status_code == 404


def test_quality_attachment_binds_to_current_protocol(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    api = APIClient()
    tech = make_technician()
    order = RepairOrderFactory(technician=tech, status=OrderStatus.IN_REPAIR)
    api.force_authenticate(tech)
    url = BASE + f"/orders/{order.pk}/"
    assert _send(api, url, "quality_check").status_code == 200
    buffer = BytesIO()
    Image.new("RGB", (6, 6), color="blue").save(buffer, format="PNG")
    uploaded = api.post(
        url + "attachments/",
        {
            "kind": "quality",
            "item_code": "visual",
            "source": "microscope",
            "file": SimpleUploadedFile("scope.png", buffer.getvalue()),
        },
    )
    assert uploaded.status_code == 201, uploaded.data
    protocol = api.post(
        url + "quality/",
        {"template": _basic().pk, "results": _checks()},
        format="json",
    )
    assert protocol.status_code == 201, protocol.data
    attachment = OrderAttachment.objects.get(pk=uploaded.data["id"])
    assert attachment.protocol_id == protocol.data["id"]
    assert attachment.item_code == "visual"


def test_failed_protocol_returns_order_and_current_pass_required_for_ready_and_issue():
    api = APIClient()
    user = make_admin()
    api.force_authenticate(user)
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    url = BASE + f"/orders/{order.pk}/"
    assert _send(api, url, "ready").data["code"] == "invalid_transition"
    assert _send(api, url, "quality_check").status_code == 200
    assert _send(api, url, "ready").data["code"] == "quality_pass_required"
    assert _send(api, url, "in_repair").data["code"] == "quality_fail_required"
    template = _basic()
    navigation = api.get(url).data["navigation"]
    assert "ready" in navigation["blocked"]
    assert "in_repair" in navigation["routes"]["quality_check"]
    missing = api.post(
        url + "quality/",
        {
            "template": template.pk,
            "results": [{"item_code": "visual", "status": "fail", "note": "  "}],
        },
        format="json",
    )
    assert missing.status_code == 400 and missing.data["code"] == "quality_return_reason"
    assert not order.quality_protocols.exists()
    order.refresh_from_db()
    assert order.status == OrderStatus.QUALITY_CHECK
    failed = api.post(
        url + "quality/",
        {
            "template": template.pk,
            "results": [
                {"item_code": "visual", "status": "fail", "note": "Нужна повторная проверка"}
            ],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="quality-failure",
    )
    assert failed.status_code == 201 and failed.data["outcome"] == "fail", failed.data
    order.refresh_from_db()
    assert order.status == OrderStatus.IN_REPAIR
    assert str(failed.data["id"]) in order.status_changes.last().comment
    assert "Нужна повторная проверка" in order.status_changes.last().comment
    assert _send(api, url, "quality_check").status_code == 200
    assert _send(api, url, "ready").data["code"] == "quality_pass_required"
    passed = api.post(
        url + "quality/", {"template": template.pk, "results": _checks()}, format="json"
    )
    assert passed.status_code == 201 and passed.data["outcome"] == "pass", passed.data
    assert passed.data["results"][1]["measured"] == "0.000000"
    api.patch(url, {"diagnosis": "Работы после первой проверки"}, format="json")
    assert _send(api, url, "ready").data["code"] == "quality_pass_stale"
    assert (
        api.post(
            url + "quality/", {"template": template.pk, "results": _checks()}, format="json"
        ).status_code
        == 201
    )
    assert _send(api, url, "ready").status_code == 200
    assert (
        api.patch(
            url, {"diagnosis": "Последнее уточнение перед выдачей"}, format="json"
        ).status_code
        == 200
    )
    assert _send(api, url, "issued").data["code"] == "quality_pass_stale"
    assert _send(api, url, "quality_check").status_code == 200
    assert (
        api.post(
            url + "quality/", {"template": template.pk, "results": _checks()}, format="json"
        ).status_code
        == 201
    )
    assert _send(api, url, "ready").status_code == 200
    assert _send(api, url, "issued").status_code == 200
    assert QualityProtocol.objects.get(pk=failed.data["id"]).outcome == "fail"
    assert (
        api.post(
            url + "quality/", {"template": template.pk, "results": _checks()}, format="json"
        ).data["code"]
        == "order_closed"
    )


def test_passed_order_still_checks_pending_loaner_and_debt():
    user = make_admin()
    api = APIClient()
    api.force_authenticate(user)
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    OrderWorkFactory(order=order, quantity="1", price="300.00", discount="0.00")
    loaner = LoanerIssueFactory(order=order, resolution=LoanerResolution.PENDING)
    url = BASE + f"/orders/{order.pk}/"
    assert _send(api, url, "quality_check").status_code == 200
    assert (
        api.post(
            url + "quality/", {"template": _basic().pk, "results": _checks()}, format="json"
        ).status_code
        == 201
    )
    assert _send(api, url, "ready").status_code == 200
    assert _send(api, url, "issued").data["code"] == "loaner_issue_pending"
    loaner.resolution = LoanerResolution.RETURNED
    loaner.save(update_fields=["resolution"])
    assert _send(api, url, "issued").data["code"] == "outstanding_debt"


def test_quality_template_version_and_document_access():
    api = APIClient()
    tech = make_technician()
    admin = make_admin()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, technician=tech)
    url = BASE + f"/orders/{order.pk}/"
    api.force_authenticate(tech)
    assert _send(api, url, "quality_check").status_code == 200
    template = _basic()
    invalid = [{"item_code": "visual", "status": "pass"}]
    result = api.post(
        url + "quality/", {"template": template.pk, "results": invalid}, format="json"
    )
    assert result.status_code == 400 and result.data["code"] == "quality_required_items"
    skipped = [
        {
            "item_code": "visual",
            "status": "not_applicable",
            "exception_reason": "Другая комплектация",
        },
        _checks()[1],
    ]
    assert (
        api.post(
            url + "quality/", {"template": template.pk, "results": skipped}, format="json"
        ).status_code
        == 403
    )
    api.force_authenticate(admin)
    approved = api.post(
        url + "quality/", {"template": template.pk, "results": skipped}, format="json"
    )
    assert approved.status_code == 201 and approved.data["outcome"] == "pass", approved.data
    revised = api.post(
        BASE + "/quality/templates/",
        {
            "code": template.code,
            "name": "Тестовая версия два",
            "items": [{"code": "visual", "label": "Обновлённый осмотр"}],
        },
        format="json",
    )
    assert revised.status_code == 201 and revised.data["version"] == 2, revised.data
    still_old = api.get(url + "quality/").data["results"][0]
    assert still_old["template_snapshot"]["version"] == 1
    assert still_old["results"][0]["exception_reason"] == "Другая комплектация"
    assert (
        api.post(
            url + "quality/", {"template": template.pk, "results": _checks()}, format="json"
        ).data["code"]
        == "quality_template_outdated"
    )
    protocol = QualityProtocol.objects.get(pk=approved.data["id"])
    context = technical_conclusion_context(protocol=protocol)
    assert context["version"] == 1
    assert order.number not in str(context) and order.client.name not in str(context)
    assert "Другая комплектация" not in str(context)
    pdf = BASE + f"/documents/technical_conclusion/{protocol.pk}.pdf"
    api.force_authenticate(tech)
    response = api.get(pdf, HTTP_ACCEPT="application/pdf")
    assert response.status_code == 200 and response.content.startswith(b"%PDF")
    assert response["Cache-Control"] == "private, no-store"
    api.force_authenticate(make_technician())
    assert api.get(pdf).status_code == 404


def test_publish_case_requires_verified_repair_and_filters_identifying_text():
    api = APIClient()
    admin = make_admin()
    api.force_authenticate(admin)
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    url = BASE + f"/orders/{order.pk}/"
    data = {
        "symptom": "Самопроизвольное отключение",
        "cause": "Плохой контакт",
        "action": "Контакт заменён",
        "outcome": "Повторная проверка успешна",
        "confirmed_anonymized": True,
    }
    endpoint = url + "repair-case/"
    assert api.post(endpoint, data, format="json").data["code"] == "case_source_unverified"
    assert _send(api, url, "quality_check").status_code == 200
    assert (
        api.post(
            url + "quality/", {"template": _basic().pk, "results": _checks()}, format="json"
        ).status_code
        == 201
    )
    assert _send(api, url, "ready").status_code == 200
    assert _send(api, url, "issued").status_code == 200
    api.force_authenticate(make_receptionist())
    assert api.post(endpoint, data, format="json").status_code == 403
    api.force_authenticate(admin)
    assert (
        api.post(endpoint, {**data, "symptom": order.device.serial_number}, format="json").data[
            "code"
        ]
        == "case_identifying_data"
    )
    published = api.post(endpoint, data, format="json")
    assert published.status_code == 201, published.data
    assert "source_order" not in published.data and "client" not in published.data
    assert api.post(endpoint, data, format="json").status_code == 409
    api.force_authenticate(make_technician())
    assert api.get(url).status_code == 404
    records = api.get(BASE + "/repair-cases/?search=отключение").data
    assert records["count"] == 1 and records["results"][0]["id"] == published.data["id"]


@pytest.mark.django_db(transaction=True)
def test_concurrent_failed_protocol_and_ready_transition_serialize():
    if connection.vendor != "postgresql":
        pytest.skip("Проверка блокировок строк требует PostgreSQL.")
    user = make_admin()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    orders.transition(order=order, to_status=OrderStatus.QUALITY_CHECK, user=user)
    template = QualityTemplate.objects.create(
        code="concurrent",
        version=1,
        name="Проверка конкурирующих операций",
        items=[
            {"code": "visual", "label": "Осмотр", "required": True},
            {"code": "functional", "label": "Функциональная проверка", "required": True},
        ],
    )
    protocols.record_protocol(order=order, user=user, template=template, results=_checks())
    barrier = Barrier(2, timeout=10)

    def run(action):
        close_old_connections()
        try:
            barrier.wait()
            return action()
        except BusinessRuleViolation as error:
            return error.code
        finally:
            close_old_connections()

    def ready():
        return orders.transition(order=order, to_status=OrderStatus.READY, user=user).status

    def failed():
        return protocols.record_protocol(
            order=order, user=user, template=template, results=_checks("fail")
        ).outcome

    with ThreadPoolExecutor(max_workers=2) as pool:
        ready_result, failed_result = list(pool.map(run, (ready, failed)))
    order.refresh_from_db()
    assert (ready_result, failed_result, order.status) in {
        ("ready", "quality_order_stage", "ready"),
        ("invalid_transition", "fail", "in_repair"),
    }
