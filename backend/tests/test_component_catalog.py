from __future__ import annotations

import hashlib
import io
import json
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook, load_workbook
from PIL import Image
from rest_framework.test import APIClient

from apps.common.exceptions import BusinessRuleViolation
from apps.warehouse.models import Attachment, Manufacturer, Part, PartParameterValue, StockMovement
from apps.warehouse.services.component_files import attachment_path
from tests.factories import PartFactory, make_admin, make_receptionist, make_storekeeper
from tests.factories.catalogs import PartCategoryFactory

pytestmark = pytest.mark.django_db
PDF = b"%PDF-1.7\n% datasheet test\n%%EOF\n"
PARTS = "/api/v1/parts/"
IMPORT = "/api/v1/part-imports/"
DEFINITIONS = "/api/v1/part-parameter-definitions/"


@pytest.fixture
def api():
    client = APIClient()
    client.force_authenticate(make_storekeeper())
    return client


def _xlsx(rows):
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet()
    for row in rows:
        sheet.append(row)
    with io.BytesIO() as output:
        workbook.save(output)
        return output.getvalue()


def _import(api, filename, data, mode, **config):
    return api.post(
        IMPORT,
        {
            "file": SimpleUploadedFile(filename, data),
            "config": json.dumps({"mode": mode, **config}),
        },
        format="multipart",
    )


def _define(api, code, kind, **fields):
    result = api.post(
        DEFINITIONS, {"code": code, "name": code, "kind": kind, **fields}, format="json"
    )
    assert result.status_code == 201, result.data
    return result.data


def _component(part):
    return reverse("part-component", args=[part.pk])


def test_sku_survives_legacy_edit_and_is_reserved(api):
    part = PartFactory(article="EL-1")
    assert part.sku == part.article
    response = api.patch(
        f"{PARTS}{part.pk}/",
        {"article": "EL-NEW", "sku": "OVERRIDE"},
        format="json",
    )
    assert response.status_code == 200
    assert response.data["article"] == "EL-NEW"
    assert response.data["sku"] == "EL-1"
    assert api.post(PARTS, {"article": "EL-1", "name": "Дубль"}, format="json").status_code == 400


def test_component_scope_marks_and_unit_filters(api):
    parent = PartCategoryFactory()
    child = PartCategoryFactory(parent=parent)
    part = PartFactory(category=child)
    another = PartFactory()
    manufacturer = api.post("/api/v1/manufacturers/", {"name": "Кристалл"}, format="json")
    again = api.post("/api/v1/manufacturers/", {"name": "кристалл"}, format="json")
    assert manufacturer.data == again.data
    definition = _define(api, "cap", "number", unit="µF", category_id=parent.pk)
    _define(api, "on", "boolean")
    assert definition["compatible_units"] == ["F", "mF", "µF", "nF", "pF"]
    response = api.patch(
        _component(part),
        {
            "manufacturer_id": manufacturer.data["id"],
            "mpn": "ABC771",
            "markings": ["X4"],
            "target_stock": "13.125",
            "package": "SOT-23",
            "parameters": [
                {
                    "code": "cap",
                    "number": "1000",
                    "unit": "nF",
                    "source": "datasheet",
                    "confidence": 0,
                },
                {"code": "on", "boolean": False},
            ],
        },
        format="json",
    )
    assert response.status_code == 200, response.data
    value = response.data["parameters"][0]
    assert (value["number"], value["source"], value["confidence"]) == ("1", "datasheet", 0)
    assert response.data["parameters"][1]["boolean"] is False
    assert response.data["target_stock"] == "13.125"
    assert api.patch(_component(another), {"markings": ["x4"]}, format="json").status_code == 200
    assert api.get(PARTS, {"identifier": "X4"}).data["count"] == 2
    assert api.get(PARTS, {"search": "bc77"}).data["count"] == 1
    assert api.get(PARTS, {"search": "x4"}).data["count"] == 2
    assert (
        api.get(PARTS, {"manufacturer": manufacturer.data["id"], "package": "sot-23"}).data["count"]
        == 1
    )
    query = {
        "parameter": "cap",
        "parameter_min": "950",
        "parameter_max": "1050",
        "parameter_unit": "nF",
    }
    assert [item["id"] for item in api.get(PARTS, query).data["results"]] == [part.pk]
    assert api.get(PARTS, {**query, "parameter_unit": "V"}).status_code == 400
    assert api.get(PARTS, {"parameter": "on", "parameter_value": "false"}).data["count"] == 1
    denied = api.patch(
        _component(another),
        {
            "mpn": "НЕ СОХРАНЯТЬ",
            "parameters": [{"code": "cap", "number": "1"}],
        },
        format="json",
    )
    assert denied.status_code == 400
    another.refresh_from_db()
    assert not another.mpn


def test_range_overlap_and_unknown_is_distinct_from_zero(api):
    zero, unknown, span = PartFactory.create_batch(3)
    _define(api, "res", "number", unit="Ω")
    _define(api, "temp", "range", unit="°C")
    _define(api, "mode", "enum", options=["быстрый", "обычный"])
    _define(api, "notes", "text")
    for part, parameters in (
        (zero, [{"code": "res", "number": "0", "unit": "mΩ"}, {"code": "mode", "text": "обычный"}]),
        (unknown, [{"code": "res", "number": None}]),
        (
            span,
            [
                {"code": "temp", "number": "-20", "range_end": "40"},
                {"code": "notes", "text": "Pin 4"},
            ],
        ),
    ):
        response = api.patch(_component(part), {"parameters": parameters}, format="json")
        assert response.status_code == 200, response.data
    assert PartParameterValue.objects.get(part=unknown).number is None
    query = {"parameter": "res", "parameter_min": "0", "parameter_max": "0"}
    assert [row["id"] for row in api.get(PARTS, query).data["results"]] == [zero.pk]
    query = {"parameter": "temp", "parameter_min": "40", "parameter_max": "42"}
    assert [row["id"] for row in api.get(PARTS, query).data["results"]] == [span.pk]
    assert api.get(PARTS, {"parameter": "notes", "parameter_value": "pin"}).data["count"] == 1
    assert api.get(PARTS, {"parameter": "mode", "parameter_value": "быстрый"}).data["count"] == 0
    response = api.patch(
        _component(span),
        {"parameters": [{"code": "temp", "number": "40", "range_end": "-20"}]},
        format="json",
    )
    assert response.status_code == 400


def test_parent_cycle_refused(api):
    api.force_authenticate(make_admin())
    parent = PartCategoryFactory()
    child = PartCategoryFactory(parent=parent)
    response = api.patch(
        f"/api/v1/part-categories/{parent.pk}/", {"parent_id": child.pk}, format="json"
    )
    assert response.status_code == 400
    parent.refresh_from_db()
    assert parent.parent_id is None


def test_private_attachment_permissions_versions_and_hash(api, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    part, other = PartFactory.create_batch(2)
    url = reverse("part-attachment-upload", args=[part.pk])
    for version in (1, 2):
        response = api.post(
            url, {"file": SimpleUploadedFile("datasheet.pdf", PDF)}, format="multipart"
        )
        assert response.status_code == 201, response.data
        metadata = response.data
        assert metadata["version"] == version
        assert metadata["sha256"] == hashlib.sha256(PDF).hexdigest()
        assert "storage_key" not in metadata
    attachment = Attachment.objects.get(pk=metadata["id"])
    assert attachment_path(attachment.storage_key).read_bytes() == PDF
    slug = f"/media/private/components/{attachment.storage_key.hex}"
    download = reverse("part-attachment-download", args=[part.pk, attachment.pk])
    assert APIClient().get(download).status_code == 401
    assert api.get(slug).status_code == 404
    api.force_authenticate(make_receptionist())
    assert api.get(_component(part)).status_code == 200
    assert api.patch(_component(part), {"mpn": "DENIED"}, format="json").status_code == 403
    assert api.post(url, {"file": SimpleUploadedFile("datasheet.pdf", PDF)}).status_code == 403
    assert api.get(IMPORT + "template/").status_code == 403
    assert _import(api, "test.csv", b"sku\nX1\n", "inspect").status_code == 403
    assert (
        api.get(reverse("part-attachment-download", args=[other.pk, attachment.pk])).status_code
        == 404
    )
    response = api.get(download)
    assert response.status_code == 200
    assert response["Content-Disposition"].startswith("attachment")
    assert response["Cache-Control"] == "private, no-store"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert b"".join(response.streaming_content) == PDF


def test_bad_upload_and_quota_do_not_leave_files(api, settings, tmp_path, monkeypatch):
    settings.MEDIA_ROOT = tmp_path
    part = PartFactory()
    url = reverse("part-attachment-upload", args=[part.pk])
    for filename in ("bad.svg", "bad.html", "bad.pdf", "bad.png"):
        response = api.post(url, {"file": SimpleUploadedFile(filename, b"format mismatch")})
        assert response.status_code == 400
    with io.BytesIO() as image:
        Image.new("RGB", (5, 5)).save(image, format="JPEG", comment=b"private metadata")
        result = api.post(url, {"file": SimpleUploadedFile("image.jpg", image.getvalue())})
    assert result.status_code == 201
    attachment = Attachment.objects.get()
    assert b"private metadata" not in attachment_path(attachment.storage_key).read_bytes()
    monkeypatch.setattr("apps.warehouse.services.component_files.PART_QUOTA", 12)
    result = api.post(url, {"file": SimpleUploadedFile("new.pdf", PDF)})
    assert result.status_code == 400
    assert Attachment.objects.count() == 1
    assert len(list(tmp_path.rglob(attachment.storage_key.hex))) == 1


def test_excel_import_5000_rows_preview_apply_and_repeat(api):
    legacy = PartFactory(article="ZIP-001", sale_price="123.45", min_stock="5")
    _define(api, "res", "number", unit="Ω")
    header = ("Артикул", "Наименование", "Производитель", "Маркировка", "Цена", "param.res")
    rows = [
        ("ZIP-001", "Старая позиция", "Кристалл", "AB|BC", "999.00", "1000 mΩ"),
        *(
            (f"EL-{number:05}", f"Компонент {number}", "кристалл", "AB", "2.50", "2000 mΩ")
            for number in range(1, 5000)
        ),
    ]
    content = _xlsx([header, *rows])
    config = {
        "mapping": dict(
            zip(
                header,
                ("sku", "name", "manufacturer", "markings", "sale_price", "param.res"),
                strict=True,
            )
        ),
        "update_fields": ["name", "manufacturer", "markings", "param.res"],
    }
    preview = _import(api, "catalog.xlsx", content, "preview", **config)
    assert preview.status_code == 200, preview.data
    assert (preview.data["created"], preview.data["updated"], preview.data["errors"]) == (
        4999,
        1,
        [],
    )
    assert Part.objects.count() == 1
    assert Manufacturer.objects.count() == 0
    config["token"] = preview.data["token"]
    apply = _import(api, "catalog.xlsx", content, "apply", **config)
    assert apply.status_code == 200, apply.data
    assert apply.data["created"] == 4999
    assert Part.objects.count() == 5000
    assert StockMovement.objects.count() == 0
    assert Manufacturer.objects.count() == 1
    assert PartParameterValue.objects.get(part=legacy).number == Decimal("1")
    assert Part.objects.get(sku="EL-00001").sale_price == Decimal("2.50")
    legacy.refresh_from_db()
    assert legacy.sale_price == Decimal("123.45")
    assert legacy.min_stock == Decimal("5")
    applied_at = legacy.updated_at
    repeat = _import(api, "catalog.xlsx", content, "apply", **config)
    assert repeat.status_code == 200, repeat.data
    assert (repeat.data["unchanged"], repeat.data["updated"], repeat.data["created"]) == (
        5000,
        0,
        0,
    )
    legacy.refresh_from_db()
    assert legacy.updated_at == applied_at


def test_import_rejects_duplicates_formulas_bad_rows_and_extra_rows(api):
    data = _xlsx(
        [
            ("sku", "name", "sale_price"),
            ("C1", "Одна", 1),
            ("C1", "Дубль", 2),
            ("A2", "Формула", "=1+1"),
            ("A3", "Цена", "-5"),
            ("A4", "Название", "10"),
        ]
    )
    preview = _import(api, "issues.xlsx", data, "preview")
    assert preview.status_code == 200, preview.data
    assert [entry["row"] for entry in preview.data["errors"]] == [2, 3, 4, 5]
    assert "token" not in preview.data
    assert Part.objects.count() == 0
    assert _import(api, "broken.xlsx", b"not a workbook", "inspect").status_code == 400
    oversized = b"sku,name\n" + b"X1,Row\n" * 5001
    assert _import(api, "oversized.csv", oversized, "inspect").status_code == 400


def test_csv_token_binds_source_config_user_and_catalog_state(api):
    part = PartFactory(article="R2", name="Исходная", sale_price="1")
    data = "\ufeffsku;name;sale_price\nR2;Проверенная;2,50\n".encode()
    preview = _import(api, "parts.csv", data, "preview")
    assert preview.status_code == 200, preview.data
    token = preview.data["token"]
    assert (
        _import(api, "parts.csv", data, "apply", token=token, update_fields=[]).status_code == 409
    )
    assert _import(api, "parts.csv", data + b"\n", "apply", token=token).status_code == 409
    api.force_authenticate(make_admin())
    assert _import(api, "parts.csv", data, "apply", token=token).status_code == 409
    token = _import(api, "parts.csv", data, "preview").data["token"]
    Part.objects.filter(pk=part.pk).update(name="Другой редактор")
    assert _import(api, "parts.csv", data, "apply", token=token).status_code == 409
    part.refresh_from_db()
    assert part.name == "Другой редактор"
    assert part.sale_price == Decimal("1")


def test_catalog_xlsx_template_includes_safe_headers(api):
    _define(api, "rated_voltage", "number", unit="V")
    download = api.get(IMPORT + "template/")
    assert download.status_code == 200
    archive = io.BytesIO(b"".join(download.streaming_content))
    workbook = load_workbook(archive)
    try:
        values = [cell.value for cell in workbook.active[1]]
        assert values[0] == "sku"
        assert "param.rated_voltage" in values
        assert all(cell.data_type == "s" for cell in workbook.active[1])
    finally:
        workbook.close()


@pytest.mark.django_db(transaction=True)
def test_concurrent_uploads_receive_distinct_versions(settings, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from django.db import connection, connections

    from apps.warehouse.services.component_files import upload_attachment

    if connection.vendor != "postgresql":
        pytest.skip("Блокировки строк проверяем на PostgreSQL.")
    settings.MEDIA_ROOT = tmp_path
    part = PartFactory()
    uploader = make_storekeeper()
    start = Barrier(2)

    def upload():
        try:
            start.wait(timeout=5)
            return upload_attachment(
                part_id=part.pk,
                user_id=uploader.pk,
                upload=SimpleUploadedFile("same.pdf", PDF),
            ).version
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(upload) for _ in range(2)]
        versions = [future.result(timeout=10) for future in futures]
    assert sorted(versions) == [1, 2]
    assert len(list((tmp_path / "private" / "components").iterdir())) == 2


@pytest.mark.django_db(transaction=True)
def test_concurrent_import_cannot_create_duplicate_sku():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from django.db import connection, connections

    from apps.warehouse.services.component_import import inspect_or_import

    if connection.vendor != "postgresql":
        pytest.skip("Блокировки строк проверяем на PostgreSQL.")
    user = make_storekeeper()
    args = {"suffix": ".csv", "data": b"sku,name\nSC-RACE,Race test\n", "user_id": user.pk}
    preview = inspect_or_import(**args, config={"mode": "preview"})
    start = Barrier(2)

    def apply():
        try:
            start.wait(timeout=5)
            result = inspect_or_import(**args, config={"mode": "apply", "token": preview["token"]})
            return "created" if result["created"] else "unchanged"
        except BusinessRuleViolation as error:
            assert error.status_code == 409
            return "conflict"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(apply) for _ in range(2)]
        results = [future.result(timeout=10) for future in futures]
    assert results.count("created") == 1
    assert set(results) <= {"created", "unchanged", "conflict"}
    assert Part.objects.filter(sku="SC-RACE").count() == 1


def test_category_template_inheritance_and_reparent(api):
    api.force_authenticate(make_admin())
    url = "/api/v1/part-categories/"
    for code in ("sc_peak_test", "sc_power_test"):
        assert (
            api.post(
                DEFINITIONS,
                {"code": code, "name": code, "kind": "number", "unit": "V"},
                format="json",
            ).status_code
            == 201
        )
    codes = ["sc_power_test", "sc_peak_test"]
    parent = api.post(url, {"name": "Входы", "template": codes}, format="json")
    assert parent.status_code == 201
    assert parent.data["template"] == codes
    pk = parent.data["id"]
    child = PartCategoryFactory(parent_id=pk)
    part = PartFactory(category=child)
    info = f"{PARTS}{part.pk}/component/"
    assert set(codes).issubset({item["code"] for item in api.get(info).data["definitions"]})
    values = {"parameters": [{"code": codes[0], "number": "2", "source": "Тест", "confidence": 0}]}
    assert api.patch(info, values, format="json").status_code == 200
    for template in ([codes[0], codes[0]], ["missing_test"]):
        assert api.patch(f"{url}{pk}/", {"template": template}, format="json").status_code == 400
    assert api.patch(f"{url}{pk}/", {"parent_id": child.pk}, format="json").status_code == 400
    assert api.patch(f"{url}{child.pk}/", {"parent_id": None}, format="json").status_code == 200
    after = api.get(info).data
    assert not set(codes).intersection(item["code"] for item in after["definitions"])
    assert after["parameters"][0]["confidence"] == 0
    assert api.patch(f"{url}{pk}/", {"is_active": False}, format="json").status_code == 200
    assert api.post(url, {"name": "Дочерняя", "parent_id": pk}, format="json").status_code == 400
    assert (
        api.patch(
            f"{url}{pk}/?include_inactive=true", {"is_active": True}, format="json"
        ).status_code
        == 200
    )


def test_preview_shows_only_changed_fields_without_writing(api):
    part = PartFactory(name="Было")
    data = f"sku,name,package\n{part.sku},Стало,0603\nNEW-02,Диод,SMD\n".encode()
    report = _import(api, "parts.csv", data, "preview", update_fields=["name"]).data
    assert report["preview"][0] == {
        "row": 2,
        "sku": part.sku,
        "action": "updated",
        "name": "Стало",
        "fields": ["name"],
    }
    assert report["preview"][1]["action"] == "created"
    part.refresh_from_db()
    assert part.name == "Было"
    assert not Part.objects.filter(sku="NEW-02").exists()
