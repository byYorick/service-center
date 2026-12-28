"""API-тесты печати этикеток и сканера (слой 12)."""

from __future__ import annotations

from pathlib import Path

import pytest
from django.contrib.auth.models import Group, Permission
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.clients.models import WarehouseKind
from apps.clients.services import warehouses as warehouses_service
from apps.loaners.models import LoanerOrigin
from apps.loaners.services import fund as fund_service
from apps.orders.services import orders as orders_service
from apps.printing.models import LabelTemplate, PrintJob, PrintJobStatus
from apps.printing.services import barcode as barcode_service
from apps.warehouse.models import LotCondition, LotSource
from apps.warehouse.services import stock as stock_service
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    PartFactory,
    make_admin,
    make_receptionist,
    make_storekeeper,
)


@pytest.fixture
def api() -> APIClient:
    return APIClient()


def _auth(user) -> dict[str, str]:
    access = str(RefreshToken.for_user(user).access_token)
    return {"HTTP_AUTHORIZATION": f"Bearer {access}"}


def _grant_printing_api_perms() -> None:
    from django.apps import apps as django_apps
    from django.contrib.auth.management import create_permissions

    for app_config in django_apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, verbosity=0)
        app_config.models_module = None

    def add_perms(group_name: str, specs: list[tuple[str, str, list[str]]]) -> None:
        group, _ = Group.objects.get_or_create(name=group_name)
        for app_label, model, codenames in specs:
            perms = Permission.objects.filter(
                content_type__app_label=app_label,
                content_type__model=model,
                codename__in=codenames,
            )
            group.permissions.add(*perms)

    for role in ("admin", "receptionist", "technician", "storekeeper"):
        add_perms(
            role,
            [
                ("printing", "printjob", ["view_printjob", "add_printjob"]),
                ("orders", "repairorder", ["view_repairorder"]),
                ("warehouse", "stocklot", ["view_stocklot"]),
                ("warehouse", "part", ["view_part"]),
                ("clients", "warehouse", ["view_warehouse"]),
            ],
        )

    for role in ("admin", "storekeeper", "receptionist"):
        add_perms(role, [("loaners", "loaneritem", ["view_loaneritem"])])

    add_perms(
        "admin",
        [
            ("printing", "printjob", ["change_printjob", "delete_printjob"]),
            ("accounts", "user", ["view_user"]),
        ],
    )


@pytest.fixture
def printing_perms(db):
    _grant_printing_api_perms()


def _create_order():
    client = ClientFactory()
    return orders_service.create(
        client=client,
        device=DeviceFactory(client=client),
        defect_declared="Не включается",
        receptionist=make_receptionist(username=f"recv-{timezone.now().timestamp()}"),
    )


def _create_lot():
    return stock_service.create_lot(
        part=PartFactory(),
        condition=LotCondition.NEW,
        unit_cost="100.00",
        source=LotSource.PURCHASE,
        sale_price="250.00",
    )


def _create_loaner(user):
    return fund_service.create_item(
        part=PartFactory(),
        inventory_no=f"LF-API-{timezone.now().timestamp()}",
        exchange_price="5000.00",
        acquired_cost="2000.00",
        origin=LoanerOrigin.PURCHASE,
        user=user,
    )


def _create_warehouse():
    return warehouses_service.create_warehouse(
        kind=WarehouseKind.CLIENT,
        name="Склад клиента API",
        client=ClientFactory(),
        code="API-WH",
    )


@pytest.mark.django_db
def test_print_label_stub_device_returns_failed_job(
    api: APIClient,
    printing_perms,
    settings,
) -> None:
    settings.LABEL_PRINTER_DEVICE = "/dev/null"
    user = make_storekeeper(username="sk-print")
    lot = _create_lot()

    response = api.post(
        "/api/v1/labels/print/",
        {"template": "lot", "object_id": lot.pk, "copies": 1},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 201, response.data
    assert response.data["status"] == PrintJobStatus.FAILED
    assert response.data["error"]
    assert response.data["template"] == LabelTemplate.LOT
    assert response.data["object_ref"] == f"lot:{lot.pk}"
    assert response.data["user"] == user.pk


@pytest.mark.django_db
def test_part_label_stub_device_returns_failed_job(api, printing_perms, settings) -> None:
    settings.LABEL_PRINTER_DEVICE = "/dev/null"
    user = make_storekeeper(username="sk-part-stub")
    part = PartFactory()
    lines = [{"text": "А-01", "size": 30, "bold": True}]
    preview = api.post(
        f"/api/v1/labels/parts/{part.pk}/preview/",
        {"lines": lines},
        format="json",
        **_auth(user),
    )
    assert preview.status_code == 200
    assert preview.data["device"] == ""
    response = api.post(
        f"/api/v1/labels/parts/{part.pk}/print/",
        {"lines": lines, "copies": 1, "device": ""},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 201, response.data
    assert response.data["status"] == PrintJobStatus.FAILED
    assert response.data["error"]
    assert PrintJob.objects.filter(pk=response.data["id"]).exists()


@pytest.mark.django_db
def test_print_label_to_temp_device(
    api: APIClient,
    printing_perms,
    settings,
    tmp_path: Path,
) -> None:
    device = tmp_path / "lp0"
    device.write_bytes(b"")
    settings.LABEL_PRINTER_DEVICE = str(device)
    settings.LABEL_PRINTER_TIMEOUT = 5.0
    user = make_storekeeper(username="sk-print-ok")
    lot = _create_lot()

    response = api.post(
        "/api/v1/labels/print/",
        {"template": "lot", "object_id": lot.pk, "copies": 2},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 201, response.data
    assert response.data["status"] == PrintJobStatus.PRINTED
    assert response.data["copies"] == 2
    assert response.data["error"] == ""
    assert device.read_bytes().startswith(b"SIZE ")


@pytest.mark.django_db
def test_print_invalid_template_and_copies(api: APIClient, printing_perms) -> None:
    user = make_storekeeper(username="sk-print-bad")
    lot = _create_lot()

    bad_template = api.post(
        "/api/v1/labels/print/",
        {"template": "unknown", "object_id": lot.pk},
        format="json",
        **_auth(user),
    )
    assert bad_template.status_code == 400
    assert bad_template.data["code"] == "invalid_label_template"

    bad_copies = api.post(
        "/api/v1/labels/print/",
        {"template": "lot", "object_id": lot.pk, "copies": 0},
        format="json",
        **_auth(user),
    )
    assert bad_copies.status_code == 400
    assert bad_copies.data["code"] == "invalid_copies"


@pytest.mark.django_db
def test_print_unknown_object(api: APIClient, printing_perms) -> None:
    user = make_storekeeper(username="sk-unknown")

    response = api.post(
        "/api/v1/labels/print/",
        {"template": "lot", "object_id": 9_999_999},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 404
    assert response.data["code"] == "unknown_barcode"


@pytest.mark.django_db
def test_print_batch(api: APIClient, printing_perms, settings, tmp_path: Path) -> None:
    device = tmp_path / "lp-batch"
    device.write_bytes(b"")
    settings.LABEL_PRINTER_DEVICE = str(device)
    user = make_storekeeper(username="sk-batch")
    lot1 = _create_lot()
    lot2 = _create_lot()

    response = api.post(
        "/api/v1/labels/print-batch/",
        {
            "items": [
                {"template": "lot", "object_id": lot1.pk, "copies": 1},
                {"template": "lot", "object_id": lot2.pk, "copies": 2},
            ]
        },
        format="json",
        **_auth(user),
    )
    assert response.status_code == 201, response.data
    assert response.data["count"] == 2
    assert len(response.data["results"]) == 2
    assert [j["object_ref"] for j in response.data["results"]] == [
        f"lot:{lot1.pk}",
        f"lot:{lot2.pk}",
    ]


@pytest.mark.django_db
def test_labels_preview_png(api: APIClient, printing_perms) -> None:
    user = make_storekeeper(username="sk-preview")
    lot = _create_lot()

    response = api.get(
        "/api/v1/labels/preview/",
        {"template": "lot", "object_id": lot.pk},
        **_auth(user),
    )
    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert "inline" in response["Content-Disposition"]
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.mark.django_db
def test_print_jobs_list_filters_own_vs_admin(
    api: APIClient,
    printing_perms,
    settings,
) -> None:
    settings.LABEL_PRINTER_DEVICE = "/dev/null"
    storekeeper = make_storekeeper(username="sk-jobs")
    other = make_storekeeper(username="sk-jobs-other")
    admin = make_admin(username="adm-jobs")
    lot = _create_lot()

    own = api.post(
        "/api/v1/labels/print/",
        {"template": "lot", "object_id": lot.pk},
        format="json",
        **_auth(storekeeper),
    )
    assert own.status_code == 201
    other_job = api.post(
        "/api/v1/labels/print/",
        {"template": "lot", "object_id": lot.pk},
        format="json",
        **_auth(other),
    )
    assert other_job.status_code == 201

    listed = api.get("/api/v1/print-jobs/", **_auth(storekeeper))
    assert listed.status_code == 200
    assert listed.data["count"] == 1
    assert listed.data["results"][0]["id"] == own.data["id"]

    admin_list = api.get("/api/v1/print-jobs/", **_auth(admin))
    assert admin_list.status_code == 200
    assert admin_list.data["count"] >= 2

    filtered = api.get(
        "/api/v1/print-jobs/",
        {"status": PrintJobStatus.FAILED, "template": "lot"},
        **_auth(admin),
    )
    assert filtered.status_code == 200
    assert all(row["status"] == PrintJobStatus.FAILED for row in filtered.data["results"])


@pytest.mark.django_db
def test_print_job_retry_owner_and_forbidden(
    api: APIClient,
    printing_perms,
    settings,
    tmp_path: Path,
) -> None:
    settings.LABEL_PRINTER_DEVICE = "/dev/null"
    owner = make_storekeeper(username="sk-retry")
    stranger = make_storekeeper(username="sk-retry-other")
    lot = _create_lot()

    created = api.post(
        "/api/v1/labels/print/",
        {"template": "lot", "object_id": lot.pk},
        format="json",
        **_auth(owner),
    )
    assert created.status_code == 201
    job_id = created.data["id"]

    forbidden = api.post(
        f"/api/v1/print-jobs/{job_id}/retry/",
        {},
        format="json",
        **_auth(stranger),
    )
    assert forbidden.status_code == 404

    device = tmp_path / "lp-retry"
    device.write_bytes(b"")
    settings.LABEL_PRINTER_DEVICE = str(device)

    retried = api.post(
        f"/api/v1/print-jobs/{job_id}/retry/",
        {},
        format="json",
        **_auth(owner),
    )
    assert retried.status_code == 200, retried.data
    assert retried.data["status"] == PrintJobStatus.PRINTED
    assert PrintJob.objects.get(pk=job_id).status == PrintJobStatus.PRINTED
    duplicate = api.post(f"/api/v1/print-jobs/{job_id}/retry/", {}, **_auth(owner))
    assert duplicate.status_code == 409
    assert duplicate.data["code"] == "print_job_not_failed"


@pytest.mark.django_db
def test_printer_commands_admin_only(api: APIClient, printing_perms, settings) -> None:
    settings.LABEL_PRINTER_DEVICE = "/dev/null"
    storekeeper = make_storekeeper(username="sk-printer")
    admin = make_admin(username="adm-printer")

    denied = api.post("/api/v1/printer/gap-detect/", {}, format="json", **_auth(storekeeper))
    assert denied.status_code == 403

    gap = api.post("/api/v1/printer/gap-detect/", {}, format="json", **_auth(admin))
    assert gap.status_code == 200
    assert gap.data["ok"] is False
    assert "detail" in gap.data

    self_test = api.post("/api/v1/printer/self-test/", {}, format="json", **_auth(admin))
    assert self_test.status_code == 200
    assert self_test.data["ok"] is False


@pytest.mark.django_db
def test_scan_resolves_objects(api: APIClient, printing_perms) -> None:
    receptionist = make_receptionist(username="recv-scan")
    order = _create_order()
    lot = _create_lot()
    loaner = _create_loaner(receptionist)
    warehouse = _create_warehouse()

    cases = [
        (order, "order", f"/orders/{order.pk}", order.number),
        (lot, "lot", f"/stock/lots/{lot.pk}", lot.part.article),
        (loaner, "loaner_item", f"/loaners/{loaner.pk}", loaner.inventory_no),
        (warehouse, "warehouse", f"/stock?warehouse={warehouse.pk}", warehouse.code),
    ]
    for obj, object_type, url, title_part in cases:
        code = barcode_service.encode(obj)
        response = api.get(f"/api/v1/scan/{code}/", **_auth(receptionist))
        assert response.status_code == 200, response.data
        assert response.data["type"] == object_type
        assert response.data["id"] == obj.pk
        assert response.data["url"] == url
        assert title_part in response.data["title"]
        assert response.data["barcode"] == code


@pytest.mark.django_db
def test_scan_unknown_barcode(api: APIClient, printing_perms) -> None:
    user = make_receptionist(username="recv-scan-bad")

    response = api.get("/api/v1/scan/9999999999999/", **_auth(user))
    assert response.status_code == 404
    assert response.data["code"] == "unknown_barcode"

    alpha = api.get("/api/v1/scan/ABC/", **_auth(user))
    assert alpha.status_code == 404
    assert alpha.data["code"] == "unknown_barcode"


@pytest.mark.django_db
def test_print_requires_auth(api: APIClient) -> None:
    response = api.post(
        "/api/v1/labels/print/",
        {"template": "lot", "object_id": 1},
        format="json",
    )
    assert response.status_code == 401


@pytest.mark.django_db
def test_br42_lost_response_does_not_duplicate_copies(api, printing_perms, monkeypatch):
    from apps.printing.services import tspl

    calls = []
    monkeypatch.setattr(tspl, "send", calls.append)
    headers = _auth(make_storekeeper()) | {"HTTP_IDEMPOTENCY_KEY": "print-twice"}
    payload = {"template": "lot", "object_id": _create_lot().pk, "copies": 3}
    for _ in range(2):
        result = api.post("/api/v1/labels/print/", payload, format="json", **headers)
        assert result.status_code == 201
    assert len(calls) == 1
    assert calls[0].endswith(b"PRINT 3,1\r\n")
    assert PrintJob.objects.count() == 1


@pytest.mark.parametrize("complete", [True, False])
def test_windows_raw_handles_partial_write(complete):
    from unittest.mock import Mock

    from apps.printing.services.windows_raw import write_job

    spooler = Mock()

    def write(handle, data, size, written):
        assert data == b"x\x00y"
        written._obj.value = size if complete else 1
        return True

    spooler.WritePrinter.side_effect = write
    if complete:
        write_job(spooler, "Принтер", b"x\x00y")
        spooler.EndDocPrinter.assert_called_once()
    else:
        with pytest.raises(OSError):
            write_job(spooler, "Принтер", b"x\x00y")
        spooler.AbortPrinter.assert_called_once()
    spooler.ClosePrinter.assert_called_once()


def test_windows_printer_timeout(settings, monkeypatch):
    import subprocess
    from unittest.mock import Mock

    from apps.printing.services import tspl

    settings.LABEL_PRINTER_QUEUE = "Этикетки"
    monkeypatch.setattr(tspl, "sys", Mock(platform="win32", executable="python.exe"))
    run = Mock(side_effect=subprocess.TimeoutExpired("printer", 5))
    monkeypatch.setattr(subprocess, "run", run)
    assert "проверьте очередь" in tspl.send(b"SELFTEST")
    assert run.call_args.args[0][-1] == "Этикетки"
    assert run.call_args.kwargs["input"] == b"SELFTEST"


@pytest.mark.django_db
def test_windows_queue_selection(api, printing_perms, settings, tmp_path, monkeypatch):
    import json
    import subprocess
    from unittest.mock import Mock

    from apps.printing.services import printers, tspl

    settings.LABEL_PRINTER_FILE = tmp_path / "label-printer.json"
    settings.LABEL_PRINTER_QUEUE = "Из переменной"
    admin = _auth(make_admin(username="printer-admin"))
    user = _auth(make_storekeeper(username="printer-sk"))
    url = "/api/v1/printer/settings/"
    assert api.get(url, **user).status_code == 403
    assert api.put(url, {"queue": ""}, format="json", **user).status_code == 403
    assert api.post("/api/v1/printer/test-label/", {}, **user).status_code == 403
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    queues = [
        {"Name": "Этикетки", "DriverName": "Gprinter GP-1224T", "PortName": "USB001"},
        {"Name": "gp1224t (копия 1)", "DriverName": "Generic", "PortName": "USB002"},
        {"Name": "GP-1224D", "DriverName": "Generic", "PortName": "USB003"},
    ]
    run = Mock(return_value=Mock(stdout=json.dumps(queues, ensure_ascii=False).encode()))
    monkeypatch.setattr(printers.subprocess, "run", run)
    data = api.get(url, **admin).data
    assert data["queue"] == "Из переменной"
    assert [item["recommended"] for item in data["printers"]] == [True, True, False]
    assert api.put(url, {"queue": "нет"}, format="json", **admin).status_code == 400
    assert not settings.LABEL_PRINTER_FILE.exists()
    saved = api.put(url, {"queue": "Этикетки"}, format="json", **admin)
    assert saved.data["queue"] == "Этикетки"
    assert json.loads(settings.LABEL_PRINTER_FILE.read_text(encoding="utf-8")) == "Этикетки"
    monkeypatch.setattr(tspl, "sys", Mock(platform="win32", executable="python.exe"))
    send = Mock(return_value=None)
    monkeypatch.setattr(tspl, "_send_windows", send)
    assert tspl.self_test() is None
    send.assert_called_once_with("Этикетки", b"SELFTEST\r\n", 5)
    run.side_effect = subprocess.TimeoutExpired("Get-Printer", 8)
    assert "Диспетчер печати" in api.get(url, **admin).data["detail"]
    assert api.put(url, {"queue": "GP-1224D"}, format="json", **admin).status_code == 503
    assert tspl.printer_name() == "Этикетки"
    assert api.put(url, {"queue": ""}, format="json", **admin).status_code == 200
    assert "Выберите" in tspl.self_test()
    assert send.call_count == 1


@pytest.mark.django_db
def test_printer_test_label_and_retry(api, printing_perms, settings, monkeypatch):
    from unittest.mock import Mock
    from uuid import uuid4

    from apps.printing.services import tspl

    admin = _auth(make_admin(username="printer-tester"))
    url = "/api/v1/printer/test-label/"
    assert not api.get("/api/v1/printer/settings/", **admin).data["windows"]
    assert (
        api.put("/api/v1/printer/settings/", {"queue": "x"}, format="json", **admin).status_code
        == 400
    )
    send = Mock(side_effect=["Нет ответа", None])
    monkeypatch.setattr(tspl, "send", send)
    key = str(uuid4())
    for _ in range(2):
        result = api.post(url, {}, format="json", HTTP_IDEMPOTENCY_KEY=key, **admin)
        assert result.status_code == 200
        assert result.data["ok"] is False
    assert send.call_count == 1
    job = PrintJob.objects.get(template="test", status=PrintJobStatus.FAILED)
    assert job.copies == 1
    payload = send.call_args.args[0]
    assert payload.startswith(b"SIZE 30 mm, 20 mm")
    assert b"BITMAP 0,0,30,160,0," in payload
    assert payload.endswith(b"PRINT 1,1\r\n")
    retry = api.post(f"/api/v1/print-jobs/{job.pk}/retry/", {}, **admin)
    assert retry.data["status"] == PrintJobStatus.PRINTED
    assert send.call_args.args[0] == payload


@pytest.mark.django_db
def test_document_printer_is_separate_and_admin_only(
    api, printing_perms, settings, tmp_path, monkeypatch
):
    from unittest.mock import Mock

    from apps.printing.services import document_printer, printers

    settings.LABEL_PRINTER_FILE = tmp_path / "label-printer.json"
    settings.LABEL_PRINTER_QUEUE = "Этикетки"
    admin = _auth(make_admin(username="printer-doc-admin"))
    other = _auth(make_storekeeper(username="printer-doc-sk"))
    url = "/api/v1/printer/document/"
    spool = Mock()
    monkeypatch.setattr(document_printer, "_spool", spool)
    queues = [
        {"name": "Этикетки", "documents": True},
        {"name": "GP-1224T", "documents": False},
        {"name": "PDF", "documents": False},
        {"name": "Офис", "documents": True},
    ]
    monkeypatch.setattr(printers, "_queues", lambda: queues)
    assert api.get(url).status_code == 401
    assert api.get(url, **other).data == {"queue": ""}
    assert api.put(url, {"queue": "Офис"}, format="json", **other).status_code == 403
    assert api.post(url + "test/", {"queue": "Офис"}, **other).status_code == 403
    for bad in ("Этикетки", "GP-1224T", "PDF", "Удалён"):
        assert api.put(url, {"queue": bad}, format="json", **admin).status_code == 400
    data = api.put(url, {"queue": "Офис"}, format="json", **admin).data
    assert data["document_queue"] == "Офис"
    assert data["queue"] == "Этикетки"
    assert api.get(url, **other).data == {"queue": "Офис"}
    assert (
        api.put("/api/v1/printer/settings/", {"queue": "Офис"}, format="json", **admin).status_code
        == 400
    )
    assert printers.selected_queue() == "Этикетки"
    result = api.post(url + "test/", {"queue": "Офис"}, format="json", **admin)
    assert result.data == {"ok": True, "device": "Офис"}
    spool.assert_called_once()
    assert spool.call_args.args[0] == "Офис"
    assert spool.call_args.args[1].startswith(b"%PDF-")
    assert api.put(url, {"queue": ""}, format="json", **admin).data["document_queue"] == ""
    assert printers.selected_queue() == "Этикетки"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "media, pixels, header",
    [
        (None, (240, 160), b"SIZE 30 mm, 20 mm"),
        ("20x20", (160, 160), b"SIZE 20 mm, 20 mm"),
        ("15x15", (120, 120), b"SIZE 15 mm, 15 mm"),
    ],
)
def test_part_label_uses_preview_and_retries_original(
    api, printing_perms, settings, monkeypatch, media, pixels, header
):
    from base64 import b64decode
    from io import BytesIO
    from unittest.mock import Mock
    from uuid import uuid4

    from PIL import Image

    from apps.printing.services import tspl

    user = make_storekeeper(username="cell-label")
    part = PartFactory()
    url = f"/api/v1/labels/parts/{part.pk}/"
    lines = [
        {"text": "А-03-12", "size": 40, "bold": True},
        {"text": "Керамика 0805", "size": 30, "bold": True},
        {"text": "100 нФ · 50 В · C0G", "size": 28, "bold": False},
    ]
    settings.LABEL_PRINTER_QUEUE = "Этикетки"
    send = Mock(side_effect=["Нет ответа", None])
    monkeypatch.setattr(tspl, "send", send)
    auth = _auth(user)
    layout = {"lines": lines}
    if media:
        layout["media"] = media
        lines[0]["align"] = "right"
    preview = api.post(url + "preview/", layout, format="json", **auth)
    assert preview.status_code == 200
    assert preview.data["device"] == "Этикетки"
    image = Image.open(BytesIO(b64decode(preview.data["png"])))
    assert image.size == pixels
    assert image.getextrema() == (0, 255)
    payload = {**layout, "copies": 3, "device": "Этикетки"}
    for change in (
        {"media": "4x4"},
        {"lines": []},
        {"lines": lines * 2},
        {"copies": 0},
        {"copies": 101},
    ):
        bad = api.post(url + "print/", payload | change, format="json", **auth)
        assert bad.status_code == 400
    assert (
        api.post(url + "print/", payload | {"device": "Офис"}, format="json", **auth).status_code
        == 409
    )
    assert api.post(url + "print/", payload, format="json").status_code == 401
    assert (
        api.post("/api/v1/labels/parts/99999999/print/", payload, format="json", **auth).status_code
        == 404
    )
    send.assert_not_called()
    key = str(uuid4())
    for _ in range(2):
        result = api.post(url + "print/", payload, format="json", HTTP_IDEMPOTENCY_KEY=key, **auth)
        assert result.status_code == 201
        assert result.data["status"] == "failed"
    expected = tspl.build(image, 3)
    send.assert_called_once_with(expected)
    assert expected.endswith(b"PRINT 3,1\r\n")
    job = PrintJob.objects.get(template="part")
    assert expected.startswith(header)
    assert job.part_lines == {"media": media or "30x20", "lines": lines}
    if not media:
        job.part_lines = lines
        job.save(update_fields=["part_lines"])
    part.name = "Другое название"
    part.save()
    result = api.post(f"/api/v1/print-jobs/{job.pk}/retry/", {}, **auth)
    assert result.data["status"] == "printed"
    assert send.call_args.args[0] == expected
    job.refresh_from_db()
    assert job.part_lines is None


@pytest.mark.django_db
def test_label_options_roundtrip(api, printing_perms, settings, tmp_path, monkeypatch):
    from apps.printing.services import labels, printers, tspl

    settings.LABEL_PRINTER_FILE = tmp_path / "label-printer.json"
    settings.LABEL_PRINTER_FILE.write_text('"GP"', encoding="utf-8")
    monkeypatch.setattr(printers, "_queues", lambda: [{"name": "GP"}])
    admin = _auth(make_admin(username="label-settings"))
    url = "/api/v1/printer/settings/"
    image = labels.render_test_label()
    assert api.get(url, **admin).data["options"] == {"mode": "printer", "speed": 3, "density": 8}
    assert b"SET RIBBON" not in tspl.build(image, 1)
    for mode, speed, density, ribbon in [("transfer", 4, 15, "ON"), ("direct", 2, 0, "OFF")]:
        options = {"mode": mode, "speed": speed, "density": density}
        body = {"queue": "GP", "options": options}
        assert api.put(url, body, format="json", **admin).status_code == 200
        assert api.put(url, {"queue": "GP"}, format="json", **admin).data["options"] == options
        assert api.get(url, **admin).data["options"] == options
        assert printers.selected_queue() == "GP"
        expected = f"SET RIBBON {ribbon}\r\nDENSITY {density}\r\nSPEED {speed}\r\n"
        assert expected.encode() in tspl.build(image, 1)
    for bad in [{"speed": 1}, {"speed": 5}, {"density": -1}, {"density": 16}, {"mode": "bad"}]:
        body["options"] = options | bad
        assert api.put(url, body, format="json", **admin).status_code == 400
        assert printers.label_options() == options
    settings.LABEL_PRINTER_FILE.write_text('{"queue":"GP","options":{"mode":"bad"}}')
    assert printers.selected_queue() == ""
    assert printers.label_options() == printers.DEFAULT_OPTIONS
