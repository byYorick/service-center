from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from threading import Barrier

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connection
from django.utils import timezone
from PIL import Image, PngImagePlugin
from rest_framework.test import APIClient

from apps.common.exceptions import BusinessRuleViolation
from apps.diagnostics.models import EntryKind, OrderAttachment
from apps.diagnostics.services import approvals, files, journal
from apps.finance.models import CashTransaction
from apps.orders.models import OrderStatus
from tests.factories import (
    PartFactory,
    RepairOrderFactory,
    make_admin,
    make_receptionist,
    make_technician,
)

pytestmark = pytest.mark.django_db
BASE = "/api/v1"


def approval_write(**payload):
    return {"channel_kind": "phone", **payload}


def _image() -> bytes:
    buffer = BytesIO()
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Owner", "Условный клиент")
    Image.new("RGB", (6, 6), color="red").save(buffer, format="PNG", pnginfo=metadata)
    return buffer.getvalue()


def test_diagnostic_template_applies_by_kind_and_keeps_version_after_revision(api_client):
    technician = make_technician()
    admin = make_admin()
    order = RepairOrderFactory(technician=technician, device__kind="ИБП")
    other = RepairOrderFactory(device__kind="Инвертор")
    endpoint = BASE + f"/orders/{order.pk}/diagnostics/"
    templates = endpoint + "templates/"
    another_order = BASE + f"/orders/{other.pk}/diagnostics/"
    fields = {
        "code": "ups-check",
        "name": "Проверка ИБП",
        "equipment_kind": "ИБП",
        "conditions": "Условия из паспорта модели",
        "reference": "Паспорт модели",
    }
    api_client.force_authenticate(technician)
    assert api_client.post(templates, fields).status_code == 403
    assert api_client.get(another_order + "templates/").status_code == 404
    api_client.force_authenticate(admin)
    first = api_client.post(templates, fields)
    assert first.status_code == 201 and first.data["version"] == 1
    original = {
        "kind": "check",
        "text": "Результат записан",
        "template": first.data["id"],
        "reference": fields["reference"],
    }
    assert api_client.get(another_order + "templates/").data["count"] == 0
    assert api_client.post(another_order, original).status_code == 400
    api_client.force_authenticate(technician)
    entry = api_client.post(endpoint, original)
    assert entry.status_code == 201 and entry.data["template_version"] == 1
    api_client.force_authenticate(admin)
    published = api_client.post(templates, {**fields, "conditions": "Уточнённая методика"})
    assert published.status_code == 201 and published.data["version"] == 2
    assert api_client.get(templates).data["results"][0]["id"] == published.data["id"]
    api_client.force_authenticate(technician)
    assert api_client.post(endpoint, original).status_code == 400
    revised = api_client.post(
        endpoint + f"{entry.data['entry_id']}/versions/",
        {"base_version": 1, "reason": "Уточнение", "text": "Проверку повторили"},
    )
    assert revised.status_code == 201 and revised.data["template_version"] == 1


def test_technician_journal_revisions_measurements_and_search():
    tech = make_technician()
    order = RepairOrderFactory(technician=tech, status=OrderStatus.DIAGNOSTICS)
    unrelated = RepairOrderFactory()
    part = PartFactory()
    api = APIClient()
    api.force_authenticate(tech)
    endpoint = BASE + f"/orders/{order.pk}/diagnostics/"
    payload = {
        "kind": "check",
        "text": "Проверка конденсатора К-77",
        "result": "fail",
        "part": part.pk,
        "functional_block": "Вспомогательное питание",
        "position": "C17",
        "conditions": "Профиль A",
        "measurements": [
            {"name": "Тестовая величина", "actual": "0", "unit": "В", "expected": "См. схему"}
        ],
    }
    missing_source = api.post(endpoint, payload, format="json")
    assert missing_source.status_code == 400 and not order.diagnostic_entries.exists()
    payload["reference"] = "Учебная схема, версия A"
    created = api.post(endpoint, payload, format="json", HTTP_IDEMPOTENCY_KEY="diagnostics-write")
    assert created.status_code == 201, created.data
    assert (
        api.post(endpoint, payload, format="json", HTTP_IDEMPOTENCY_KEY="diagnostics-write").data
        == created.data
    )
    assert created.data["measurements"][0]["actual"] == "0.000000"
    entry_id = created.data["entry_id"]
    history = endpoint + f"{entry_id}/versions/"
    edit = {
        "base_version": 1,
        "reason": "Повторная проверка",
        "text": "Измерение с другой настройкой",
        "result": "pass",
        "part": part.pk,
    }
    updated = api.post(history, edit, format="json")
    assert updated.status_code == 201, updated.data
    assert api.post(history, edit, format="json").status_code == 409
    assert api.get(endpoint).data["results"][0]["version"] == 2
    versions = api.get(history).data["results"]
    assert [row["result"] for row in versions] == ["pass", "fail"]
    assert versions[1]["measurements"][0]["expected"] == "См. схему"
    for target in (order, unrelated):
        journal.create_entry(
            order=target, user=make_admin(), kind=EntryKind.CHECK, data={"text": "Повтор К-77"}
        )
    for term in ("К-77", "Проверка конденсатора"):
        matching = api.get(BASE + "/orders/", {"search": term})
        assert matching.data["count"] == 1
        assert matching.data["results"][0]["id"] == order.pk
    assert api.get(BASE + f"/orders/?diagnostic_part={part.pk}").data["count"] == 1
    assert api.get(BASE + f"/orders/{unrelated.pk}/diagnostics/").status_code == 404
    api.force_authenticate(make_receptionist())
    assert api.get(endpoint).status_code == 200
    assert api.post(endpoint, payload, format="json").status_code == 403


def test_order_attachment_validates_owner_type_metadata_and_private_storage(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    tech = make_technician()
    order = RepairOrderFactory(technician=tech)
    other = RepairOrderFactory(technician=tech)
    api = APIClient()
    api.force_authenticate(tech)
    revision = journal.create_entry(
        order=other, user=tech, kind=EntryKind.CHECK, data={"text": "Другой заказ"}
    )
    base = BASE + f"/orders/{order.pk}/attachments/"
    invalid = api.post(
        base, {"kind": "intake", "file": SimpleUploadedFile("report.svg", b"<svg />")}
    )
    assert invalid.status_code == 400, invalid.data
    invalid = api.post(
        base, {"kind": "intake", "file": SimpleUploadedFile("image.png", b"not an image")}
    )
    assert invalid.status_code == 400, invalid.data
    misplaced = api.post(
        base,
        {
            "kind": "diagnostic",
            "revision": revision.pk,
            "file": SimpleUploadedFile("photo.png", _image()),
        },
    )
    assert misplaced.status_code == 400, misplaced.data
    created = api.post(base, {"kind": "intake", "file": SimpleUploadedFile("photo.png", _image())})
    assert created.status_code == 201, created.data
    same = api.post(base, {"kind": "intake", "file": SimpleUploadedFile("photo.png", _image())})
    assert same.data["id"] == created.data["id"]
    attachment = OrderAttachment.objects.get()
    download = base + f"{attachment.pk}/download/"
    response = api.get(download)
    assert response.status_code == 200
    assert response["Cache-Control"] == "private, no-store"
    assert response["Content-Disposition"].startswith("attachment")
    assert response["X-Content-Type-Options"] == "nosniff"
    raw = b"".join(response.streaming_content)
    assert sha256(raw).hexdigest() == attachment.sha256
    assert Image.open(BytesIO(raw)).info == {}
    assert api.get(f"/media/private/orders/{attachment.storage_key.hex}").status_code == 404
    assert (
        api.get(BASE + f"/orders/{other.pk}/attachments/{attachment.pk}/download/").status_code
        == 404
    )
    files.attachment_path(attachment.storage_key).unlink()
    assert api.get(download).status_code == 404
    retried = api.post(base, {"kind": "intake", "file": SimpleUploadedFile("photo.png", _image())})
    assert retried.status_code == 201 and retried.data["id"] == attachment.pk
    assert api.get(download).status_code == 200
    own = journal.create_entry(
        order=order, user=tech, kind=EntryKind.CHECK, data={"text": "Фото измерения"}
    )
    linked = api.post(
        base,
        {
            "kind": "diagnostic",
            "revision": own.pk,
            "file": SimpleUploadedFile("measurement.png", _image()),
        },
    )
    assert linked.status_code == 201 and linked.data["revision_id"] == own.pk
    assert [row["id"] for row in api.get(base + f"?revision={own.pk}").data["results"]] == [
        linked.data["id"]
    ]
    assert api.get(base + f"?revision={revision.pk}").data["count"] == 0
    api.force_authenticate(make_technician())
    assert api.get(download).status_code == 404
    unauthorized = APIClient()
    assert unauthorized.get(download).status_code == 401
    assert files.attachment_path(attachment.storage_key).is_file()


def _mp4() -> bytes:
    return b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"mdat" + b"\x00" * 16


def test_order_attachment_accepts_video_repair_and_enforces_quality_stage(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    tech = make_technician()
    order = RepairOrderFactory(technician=tech, status=OrderStatus.IN_REPAIR)
    api = APIClient()
    api.force_authenticate(tech)
    base = BASE + f"/orders/{order.pk}/attachments/"
    video = api.post(
        base,
        {
            "kind": "repair",
            "source": "webcam",
            "file": SimpleUploadedFile("clip.mp4", _mp4(), content_type="video/mp4"),
        },
    )
    assert video.status_code == 201, video.data
    assert video.data["mime_type"] == "video/mp4"
    assert video.data["source"] == "webcam"
    denied = api.post(
        base,
        {
            "kind": "quality",
            "file": SimpleUploadedFile("photo.png", _image()),
        },
    )
    assert denied.status_code == 400, denied.data
    other = make_technician()
    api.force_authenticate(other)
    assert (
        api.post(
            base,
            {"kind": "repair", "file": SimpleUploadedFile("clip.mp4", _mp4())},
        ).status_code
        == 404
    )
    api.force_authenticate(make_receptionist())
    forbidden = api.post(
        base,
        {"kind": "repair", "file": SimpleUploadedFile("clip.mp4", _mp4())},
    )
    assert forbidden.status_code == 403
    assert forbidden.data["code"] == "attachment_kind_forbidden"


def test_approval_snapshots_and_blocks_work_until_current_consent():
    api = APIClient()
    user, tech = make_receptionist(), make_technician()
    order = RepairOrderFactory(technician=tech, status=OrderStatus.APPROVAL, estimate="150.00")
    base = BASE + f"/orders/{order.pk}/"
    api.force_authenticate(user)
    first = api.post(
        base + "approvals/",
        approval_write(decision="requested", comment="Звонок"),
        format="json",
    )
    assert first.status_code == 201, first.data
    assert first.data["amount"] == "150.00"
    assert (
        api.post(base + "transition/", {"to_status": "in_repair"}, format="json").data["code"]
        == "repair_approval_required"
    )
    new = api.post(
        base + "approvals/",
        approval_write(decision="requested", comment="Смета обновлена", amount="210.00"),
        format="json",
    )
    assert new.status_code == 201, new.data
    accept = approval_write(
        decision="approved", quote_id=new.data["id"], comment="Согласие по телефону"
    )
    api.force_authenticate(tech)
    assert api.post(base + "approvals/", accept, format="json").status_code == 403
    api.force_authenticate(user)
    stale = api.post(base + "approvals/", {**accept, "quote_id": first.data["id"]}, format="json")
    assert stale.status_code == 409
    approved = api.post(base + "approvals/", accept, format="json")
    assert approved.status_code == 201 and approved.data["amount"] == "210.00"
    assert (
        api.post(base + "transition/", {"to_status": "in_repair"}, format="json").status_code == 200
    )
    assert not CashTransaction.objects.exists()


def test_new_quote_after_ready_blocks_issue_but_declined_order_can_be_returned():
    api = APIClient()
    api.force_authenticate(make_receptionist())
    order = RepairOrderFactory(status=OrderStatus.READY)
    base = BASE + f"/orders/{order.pk}/"
    quote = api.post(
        base + "approvals/",
        approval_write(decision="requested", comment="Новая смета"),
        format="json",
    )
    assert quote.status_code == 201, quote.data
    issued = api.post(base + "transition/", {"to_status": "issued"}, format="json")
    assert issued.status_code == 409 and issued.data["code"] == "repair_approval_required"
    order.refresh_from_db()
    assert order.status == OrderStatus.READY and order.closed_at is None
    response = api.post(
        base + "approvals/",
        {
            "decision": "approved",
            "quote_id": quote.data["id"],
            "channel_kind": "phone",
            "comment": "Клиент подтвердил новую смету",
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    assert api.post(base + "transition/", {"to_status": "issued"}, format="json").status_code == 200

    cancelled = RepairOrderFactory(status=OrderStatus.DECLINED)
    cancelled_base = BASE + f"/orders/{cancelled.pk}/"
    assert (
        api.post(
            cancelled_base + "approvals/",
            approval_write(decision="requested", comment="Старая смета"),
            format="json",
        ).status_code
        == 201
    )
    assert (
        api.post(cancelled_base + "transition/", {"to_status": "issued"}, format="json").status_code
        == 200
    )


def test_closed_order_journal_unchanged_admin_can_append_reasoned_addendum():
    order = RepairOrderFactory(status=OrderStatus.ACCEPTED)
    admin = make_admin()
    original = journal.create_entry(
        order=order, user=admin, kind=EntryKind.CONCLUSION, data={"text": "Прежнее заключение"}
    )
    order.status = OrderStatus.ISSUED
    order.closed_at = timezone.now()
    order.save(update_fields=["status", "closed_at"])
    api = APIClient()
    api.force_authenticate(admin)
    base = BASE + f"/orders/{order.pk}/diagnostics/"
    assert (
        api.post(base, {"kind": "check", "text": "Новое наблюдение"}, format="json").data["code"]
        == "order_closed"
    )
    payload = {"text": "Уточнение маркировки", "reason": "Версия документации обновилась"}
    api.force_authenticate(make_receptionist())
    assert api.post(base + "addendum/", payload, format="json").status_code == 403
    api.force_authenticate(admin)
    added = api.post(base + "addendum/", payload, format="json")
    assert added.status_code == 201 and added.data["kind"] == "addendum"
    original.refresh_from_db()
    assert original.text == "Прежнее заключение" and original.version == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_revisions_of_same_base_only_one_succeeds():
    if connection.vendor != "postgresql":
        pytest.skip("Проверка блокировок строк требует PostgreSQL.")
    user = make_admin()
    order = RepairOrderFactory()
    revision = journal.create_entry(
        order=order, user=user, kind=EntryKind.CHECK, data={"text": "Исходная проверка"}
    )
    barrier = Barrier(2, timeout=10)

    def revise(text):
        close_old_connections()
        try:
            barrier.wait()
            return journal.revise_entry(
                order=order,
                user=user,
                entry_id=revision.entry_id,
                base_version=1,
                data={"text": text, "reason": "Повторная проверка"},
            ).version
        except BusinessRuleViolation as error:
            return error.code
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(revise, ("Первая версия", "Вторая версия")))
    assert set(results) == {2, "stale_diagnostic_revision"}
    assert revision.entry.revisions.count() == 2


def test_changed_estimate_requires_a_fresh_client_decision():
    api = APIClient()
    api.force_authenticate(make_receptionist())
    order = RepairOrderFactory(status=OrderStatus.APPROVAL, estimate="150")
    url = f"/api/v1/orders/{order.pk}/"

    def quote():
        return api.post(
            url + "approvals/",
            approval_write(decision="requested", comment="Звонок"),
            format="json",
        ).data["id"]

    def approve(pk):
        return api.post(
            url + "approvals/",
            approval_write(decision="approved", quote_id=pk, comment="Подтверждено"),
            format="json",
        )

    first = quote()
    assert api.patch(url, {"estimate": "160"}, format="json").status_code == 200
    assert approve(first).status_code == 409
    assert approve(quote()).status_code == 201
    assert api.patch(url, {"estimate": "170"}, format="json").status_code == 200
    blocked = api.post(url + "transition/", {"to_status": "in_repair"}, format="json")
    assert blocked.status_code == 409 and blocked.data["code"] == "approval_quote_stale"
    assert approve(quote()).status_code == 201
    assert (
        api.post(url + "transition/", {"to_status": "in_repair"}, format="json").status_code == 200
    )


def test_estimate_history_and_return_to_same_amount_does_not_restore_consent():
    api = APIClient()
    api.force_authenticate(make_receptionist())
    order = RepairOrderFactory(status=OrderStatus.APPROVAL, estimate="150")
    url = f"/api/v1/orders/{order.pk}/"

    def request_quote():
        return api.post(
            url + "approvals/",
            approval_write(decision="requested", comment="Телефон", amount="200"),
            format="json",
        ).data["id"]

    def approve(pk):
        return api.post(
            url + "approvals/",
            approval_write(decision="approved", quote_id=pk, comment="Да"),
            format="json",
        )

    def change_back():
        for amount in ("210", "210", "200"):
            assert api.patch(url, {"estimate": amount}, format="json").status_code == 200

    first = request_quote()
    change_back()
    assert approve(first).status_code == 409
    assert approve(request_quote()).status_code == 201
    change_back()
    assert api.get(url + "approvals/").data["results"][0]["outdated"]
    assert (
        api.post(url + "transition/", {"to_status": "in_repair"}, format="json").data["code"]
        == "approval_quote_stale"
    )
    assert approve(request_quote()).status_code == 201
    history = api.get(url + "estimate-changes/").data["results"]
    assert len(history) == 5
    assert history[-1]["previous"] == "150.00" and history[-1]["amount"] == "200.00"
    assert api.patch(url, {"estimate": None}, format="json").status_code == 200
    assert api.get(url + "estimate-changes/").data["results"][0]["amount"] is None
    api.force_authenticate(make_technician())
    assert api.get(url + "estimate-changes/").status_code in (403, 404)


def test_approval_channel_comes_from_client_card():
    api = APIClient()
    api.force_authenticate(make_receptionist())
    order = RepairOrderFactory(status=OrderStatus.APPROVAL, estimate="150.00")
    order.client.social = "@client_repair"
    order.client.save(update_fields=["social"])
    url = f"/api/v1/orders/{order.pk}/approvals/"

    missing = api.post(url, {"decision": "requested", "comment": "Без канала"}, format="json")
    assert missing.status_code == 400

    requested = api.post(
        url, approval_write(decision="requested", channel_kind="social"), format="json"
    )
    assert requested.status_code == 201, requested.data
    assert requested.data["channel_kind"] == "social"
    assert requested.data["channel"] == "@client_repair"

    order.client.social = "@changed"
    order.client.save(update_fields=["social"])
    history = api.get(url).data["results"][0]
    assert history["channel"] == "@client_repair"

    empty_phone = RepairOrderFactory(status=OrderStatus.APPROVAL, estimate="90.00")
    empty_phone.client.phone = ""
    empty_phone.client.social = "@only_social"
    empty_phone.client.save(update_fields=["phone", "social"])
    refused = api.post(
        f"/api/v1/orders/{empty_phone.pk}/approvals/",
        approval_write(decision="requested"),
        format="json",
    )
    assert refused.status_code == 400
    assert refused.data["code"] == "approval_channel_missing"

    bare = RepairOrderFactory(status=OrderStatus.APPROVAL, estimate="90.00")
    bare.client.phone = ""
    bare.client.social = ""
    bare.client.save(update_fields=["phone", "social"])
    none = api.post(
        f"/api/v1/orders/{bare.pk}/approvals/",
        approval_write(decision="requested", channel_kind="social"),
        format="json",
    )
    assert none.status_code == 400
    assert none.data["code"] == "approval_channel_missing"

    in_person = api.post(
        f"/api/v1/orders/{bare.pk}/approvals/",
        approval_write(decision="requested", channel_kind="in_person"),
        format="json",
    )
    assert in_person.status_code == 201, in_person.data
    assert in_person.data["channel_kind"] == "in_person"
    assert in_person.data["channel"] == "Лично"

    with pytest.raises(BusinessRuleViolation) as exc:
        approvals.record_approval(
            order=order,
            user=make_receptionist(),
            decision="requested",
            channel_kind="email",
        )
    assert exc.value.code == "approval_channel_invalid"


def test_skip_approval_client_can_start_repair_without_consent():
    api = APIClient()
    api.force_authenticate(make_receptionist())
    order = RepairOrderFactory(
        technician=make_technician(), status=OrderStatus.APPROVAL, estimate="150.00"
    )
    url = f"/api/v1/orders/{order.pk}/"

    refused = api.post(
        url + "approvals/",
        approval_write(decision="requested", channel_kind="without_approval"),
        format="json",
    )
    assert refused.status_code == 400
    assert refused.data["code"] == "approval_channel_invalid"

    order.client.skip_approval = True
    order.client.save(update_fields=["skip_approval"])
    requested = api.post(
        url + "approvals/",
        approval_write(decision="requested", channel_kind="without_approval"),
        format="json",
    )
    assert requested.status_code == 201, requested.data
    assert requested.data["channel_kind"] == "without_approval"
    assert requested.data["channel"] == "Без согласования"
    started = api.post(url + "transition/", {"to_status": "in_repair"}, format="json")
    assert started.status_code == 200, started.data
    assert started.data["status"] == "in_repair"
