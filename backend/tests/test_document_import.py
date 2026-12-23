import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connection
from django.utils import timezone
from rest_framework.test import APIClient

from apps.finance.models import CashTransaction
from apps.trade.models import Purchase, PurchaseStatus, SupplierOffer
from apps.warehouse.models import Part, PartAlternative, StockMovement
from apps.warehouse.services.storage_locations import create_location
from tests.factories import (
    PartFactory,
    SupplierFactory,
    WarehouseFactory,
    make_admin,
    make_technician,
    service_main_warehouse,
)

pytestmark = pytest.mark.django_db

URL = "/api/v1/document-imports/"


def _send(api, csv, kind, mode, **settings):
    return api.post(
        URL,
        {
            "config": json.dumps({"kind": kind, "mode": mode, **settings}),
            "file": SimpleUploadedFile("import.csv", csv.encode(), content_type="text/csv"),
        },
    )


def _apply(api, csv, kind):
    checked = _send(api, csv, kind, "preview")
    assert checked.status_code == 200 and not checked.data["errors"], checked.data
    return _send(api, csv, kind, "apply", token=checked.data["token"])


def test_opening_import_preview_and_repeat_create_one_movement(api_client):
    admin = make_admin()
    warehouse = service_main_warehouse()
    part = PartFactory(sku="000123")
    csv = f"sku,warehouse,quantity,unit_cost\n{part.sku},{warehouse.code},2,1.00\n"
    api_client.force_authenticate(make_technician())
    assert _send(api_client, csv, "opening", "preview").status_code == 403
    api_client.force_authenticate(admin)
    review = _send(api_client, csv, "opening", "preview")
    assert review.status_code == 200 and not review.data["errors"], review.data
    assert not StockMovement.objects.exists()
    assert (
        _send(
            api_client, csv.replace(",2,", ",3,"), "opening", "apply", token=review.data["token"]
        ).status_code
        == 409
    )
    corrupt = _send(
        api_client, csv + f"{part.sku},{warehouse.code},=1+1,1.00\n", "opening", "preview"
    )
    assert corrupt.data["errors"][0]["row"] == 3 and "token" not in corrupt.data
    assert not StockMovement.objects.exists()

    result = _send(api_client, csv, "opening", "apply", token=review.data["token"])
    assert result.status_code == 200 and result.data["applied"] == 1, result.data
    again = _apply(api_client, csv, "opening")
    assert again.data["repeated"]
    assert StockMovement.objects.count() == 1
    assert StockMovement.objects.get().lot.part == part
    assert not CashTransaction.objects.exists()


def test_purchase_offer_and_alternative_imports_do_not_change_stock(api_client):
    supplier = SupplierFactory()
    part, replacement = PartFactory.create_batch(2)
    api_client.force_authenticate(make_admin())
    today = timezone.localdate()
    purchase = (
        "sku,supplier,document_number,date,unit_cost,quantity\n"
        f"{part.sku},{supplier.pk},PD-12,{today},2.75,2\n"
        f"{replacement.sku},{supplier.pk},PD-12,{today},1.20,3\n"
    )
    drafted = _apply(api_client, purchase, "purchase")
    assert drafted.status_code == 200, drafted.data
    order = Purchase.objects.get()
    assert order.status == PurchaseStatus.DRAFT and order.items.count() == 2

    offer = (
        "sku,supplier,vendor_sku,unit_price,currency,observed_at,valid_until,source\n"
        f"{part.sku},{supplier.pk},V-144,4.50,RUB,{timezone.now().isoformat()},"
        f"{today + timedelta(days=1)},Прайс\n"
    )
    assert _apply(api_client, offer, "offer").status_code == 200
    assert SupplierOffer.objects.get().vendor_sku == "V-144"

    alternatives = f"sku,replacement_sku,source\n{part.sku},{replacement.sku},Документация\n"
    assert _apply(api_client, alternatives, "alternative").status_code == 200
    assert PartAlternative.objects.get().status == "candidate"
    assert not StockMovement.objects.exists() and not CashTransaction.objects.exists()


def test_client_opening_import_keeps_owner_and_address(api_client):
    api_client.force_authenticate(make_admin())
    part = PartFactory()
    warehouse = WarehouseFactory()
    location = create_location(
        warehouse=warehouse, code="CL-01", name="Клиентская ячейка", kind="cell", parent=None
    )
    csv = (
        "sku,warehouse,location,owner,quantity\n"
        f"{part.sku},{warehouse.code},{location.code},{warehouse.client_id},2\n"
    )
    result = _apply(api_client, csv, "opening")
    assert result.status_code == 200, result.data
    movement = StockMovement.objects.get()
    assert (movement.lot.part, movement.warehouse, movement.location, movement.owner) == (
        part,
        warehouse,
        location,
        warehouse.client,
    )
    assert not CashTransaction.objects.exists()


def test_import_rejects_catalog_change_after_preview(api_client):
    part = PartFactory()
    warehouse = service_main_warehouse()
    api_client.force_authenticate(make_admin())
    csv = f"sku,warehouse,quantity\n{part.sku},{warehouse.code},2\n"
    checked = _send(api_client, csv, "opening", "preview")
    part.is_active = False
    part.save(update_fields=("is_active", "updated_at"))
    assert (
        _send(api_client, csv, "opening", "apply", token=checked.data["token"]).status_code == 409
    )
    assert not StockMovement.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_import_confirmation_applies_only_once(api_client):
    if connection.vendor != "postgresql":
        pytest.skip("Проверка транзакционной блокировки требует PostgreSQL.")
    admin = make_admin()
    permission, _ = Permission.objects.get_or_create(
        content_type=ContentType.objects.get_for_model(Part),
        codename="view_part",
        defaults={"name": "Просмотр номенклатуры"},
    )
    admin.user_permissions.add(permission)
    part = PartFactory()
    warehouse = service_main_warehouse()
    api_client.force_authenticate(admin)
    csv = f"sku,warehouse,quantity\n{part.sku},{warehouse.code},2\n"
    preview = _send(api_client, csv, "opening", "preview")
    assert preview.status_code == 200 and not preview.data["errors"], preview.data
    gate = Barrier(2, timeout=15)

    def confirm():
        close_old_connections()
        try:
            worker = APIClient()
            worker.force_authenticate(admin)
            gate.wait()
            result = _send(worker, csv, "opening", "apply", token=preview.data["token"])
            return result.status_code, result.data
        finally:
            connection.close()

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: confirm(), range(2)))
    assert all(status == 200 for status, _ in results), results
    assert sorted(data["repeated"] for _, data in results) == [False, True]
    assert StockMovement.objects.count() == 1


def test_offer_preview_requires_consent_preserves_pack_and_checks_state(api_client):
    supplier, part = SupplierFactory(), PartFactory()
    api_client.force_authenticate(make_admin())
    offer = SupplierOffer.objects.create(
        supplier=supplier,
        part=part,
        vendor_sku="M-01",
        unit_price="10.00",
        pack_size="20",
        source="Каталог",
        observed_at=timezone.now() - timedelta(days=2),
        valid_until=timezone.localdate(),
    )
    csv = (
        "sku;supplier;vendor_sku;unit_price;currency;observed_at;valid_until;source\n"
        f"{part.sku};{supplier.pk};M-01;5,45;RUB;{timezone.now().isoformat()};"
        f"{timezone.localdate() + timedelta(days=2)};Прайс\n"
    )
    assert "token" not in _send(api_client, csv, "offer", "preview").data
    review = _send(api_client, csv, "offer", "preview", update_offers=True).data
    assert review["preview"][0]["action"] == "Обновление"
    assert "10.00 RUB → 5.45 RUB" in review["preview"][0]["details"]
    assert _send(api_client, csv, "offer", "apply", token=review["token"]).status_code == 409
    offer.source = "Другая версия"
    offer.save()
    stale = _send(api_client, csv, "offer", "apply", update_offers=True, token=review["token"])
    assert stale.data["code"] == "stale_document_import"
    review = _send(api_client, csv, "offer", "preview", update_offers=True).data
    done = _send(api_client, csv, "offer", "apply", update_offers=True, token=review["token"])
    assert done.status_code == 200 and done.data["applied"] == 1, done.data
    offer.refresh_from_db()
    assert str(offer.unit_price) == "5.45" and str(offer.pack_size) == "20.000"
    assert SupplierOffer.objects.count() == 1


def test_preview_shows_valid_rows_but_blocks_duplicate_document(api_client):
    supplier, part = SupplierFactory(), PartFactory()
    api_client.force_authenticate(make_admin())
    csv = "sku;supplier;document_number;date;unit_cost;quantity\n"
    line = f"{part.sku};{supplier.pk};SC-4;{timezone.localdate()};25,70;3\n"
    review = _send(api_client, csv + line + line, "purchase", "preview").data
    conflict = _send(
        api_client, csv + line + line.replace("SC-4", "sc-4"), "purchase", "preview"
    ).data
    assert "token" not in conflict
    assert review["errors"][0]["row"] == 3 and "token" not in review
    assert review["preview"][0]["sku"] == part.sku
    assert "25.70" in review["preview"][0]["details"]
    assert not Purchase.objects.exists()
