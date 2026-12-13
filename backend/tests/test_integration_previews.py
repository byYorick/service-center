import json
from io import BytesIO
from pathlib import Path
from subprocess import CompletedProcess

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image

from apps.trade.models import PurchaseRequest, SupplierOffer
from apps.warehouse.models import StockMovement
from tests.factories import PartFactory, SupplierFactory, make_admin

pytestmark = pytest.mark.django_db


def test_supplier_feed_preview_keeps_source_and_never_posts(api_client):
    user = make_admin()
    supplier = SupplierFactory()
    part = PartFactory()
    valid = {
        "sku": part.sku,
        "vendor_sku": "V-14",
        "unit_price": "10.75",
        "currency": "RUB",
        "observed_at": timezone.now().isoformat(),
        "valid_until": timezone.localdate().isoformat(),
    }
    data = {
        "source": "https://supplier.example/offers",
        "offers": [valid, valid, {**valid, "vendor_sku": "V-15", "sku": "missing"}],
    }
    file = SimpleUploadedFile(
        "offers.json", json.dumps(data).encode(), content_type="application/json"
    )
    api_client.force_authenticate(user)
    result = api_client.post(
        "/api/v1/supplier-offer-feeds/preview/", {"supplier": supplier.pk, "file": file}
    )
    assert result.status_code == 200
    assert result.data[0]["offer"]["source"] == "API · supplier.example"
    assert result.data[0]["offer"]["unit_price"] == "10.75"
    assert result.data[1]["offer"] is None and result.data[2]["offer"] is None
    assert not SupplierOffer.objects.exists()
    assert not PurchaseRequest.objects.exists()
    assert not StockMovement.objects.exists()


def test_marking_ocr_returns_candidates_without_changes(api_client, settings, monkeypatch):
    part = PartFactory(sku="CAP-310")
    settings.OCR_TESSERACT_BIN = "/bin/true"
    subprocess_calls = []

    def synthetic(args, **kwargs):
        subprocess_calls.append((args, kwargs))
        return CompletedProcess(args, 0, stdout=b"CAP-310\n", stderr=b"")

    monkeypatch.setattr("apps.warehouse.services.recognition.subprocess.run", synthetic)
    buffer = BytesIO()
    Image.new("RGB", (80, 40), "white").save(buffer, format="PNG")
    api_client.force_authenticate(make_admin())
    path = "/api/v1/marking-recognition/"
    upload = {"file": SimpleUploadedFile("mark.png", buffer.getvalue())}
    result = api_client.post(path, upload)
    assert result.status_code == 200
    assert result.data["text"] == part.sku
    assert result.data["candidates"][0]["part"] == part.pk
    assert Path(subprocess_calls[0][0][0]).is_absolute()
    assert subprocess_calls[0][1]["timeout"] == 8
    settings.OCR_TESSERACT_BIN = ""
    assert (
        api_client.post(
            path, {"file": SimpleUploadedFile("mark.png", buffer.getvalue())}
        ).status_code
        == 503
    )


def test_marking_ocr_includes_short_smd_codes_and_returns_distinct_candidates(
    api_client, settings, monkeypatch
):
    from apps.warehouse.services.components import update_component

    first = PartFactory(sku="LM358")
    second = PartFactory(sku="REG-45")
    update_component(part_id=second.pk, data={"markings": ["AZ"]})
    settings.OCR_TESSERACT_BIN = "/bin/true"
    monkeypatch.setattr(
        "apps.warehouse.services.recognition.subprocess.run",
        lambda *args, **kwargs: CompletedProcess(args, 0, stdout=b"LM358 AZ\n", stderr=b""),
    )
    picture = BytesIO()
    Image.new("RGB", (80, 40), "white").save(picture, format="PNG")
    api_client.force_authenticate(make_admin())
    response = api_client.post(
        "/api/v1/marking-recognition/",
        {"file": SimpleUploadedFile("mark.png", picture.getvalue())},
    )
    assert response.status_code == 200
    assert {row["part"] for row in response.data["candidates"]} == {first.pk, second.pk}
