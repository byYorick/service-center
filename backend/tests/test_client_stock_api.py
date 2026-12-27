from __future__ import annotations

from decimal import Decimal
from io import BytesIO

import pytest
from django.contrib.auth.models import Group, Permission
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.orders.services import orders as orders_service
from apps.warehouse.models import ClientReceiptStatus, LotSource
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    PartFactory,
    WarehouseFactory,
    make_admin,
    make_receptionist,
    make_storekeeper,
    make_technician,
)
from tests.factories.warehouse import consignment_zone_warehouse, service_main_warehouse


@pytest.fixture
def api() -> APIClient:
    return APIClient()


def _auth(user) -> dict[str, str]:
    access = str(RefreshToken.for_user(user).access_token)
    return {"HTTP_AUTHORIZATION": f"Bearer {access}"}


def _grant_client_stock_api_perms() -> None:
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
                ("warehouse", "stocklot", ["view_stocklot"]),
                ("warehouse", "stockmovement", ["view_stockmovement"]),
                ("orders", "repairorder", ["view_repairorder"]),
                ("orders", "orderpart", ["view_orderpart"]),
            ],
        )

    for role in ("admin", "storekeeper"):
        add_perms(
            role,
            [
                ("warehouse", "stocklot", ["view_cost"]),
                ("warehouse", "stockmovement", ["add_stockmovement", "change_stockmovement"]),
                (
                    "warehouse",
                    "clientreceipt",
                    ["view_clientreceipt", "add_clientreceipt", "change_clientreceipt"],
                ),
                (
                    "warehouse",
                    "clientreceiptitem",
                    [
                        "view_clientreceiptitem",
                        "add_clientreceiptitem",
                        "change_clientreceiptitem",
                    ],
                ),
                (
                    "warehouse",
                    "inventory",
                    ["view_inventory", "add_inventory", "change_inventory"],
                ),
            ],
        )

    for role in ("admin", "receptionist"):
        add_perms(
            role,
            [
                ("orders", "repairorder", ["add_repairorder", "change_repairorder"]),
                (
                    "orders",
                    "orderpart",
                    ["add_orderpart", "change_orderpart", "delete_orderpart"],
                ),
            ],
        )


@pytest.fixture
def client_stock_perms(db):
    _grant_client_stock_api_perms()
    consignment_zone_warehouse()
    service_main_warehouse()


def _create_order(*, client, receptionist):
    device = DeviceFactory(client=client)
    return orders_service.create(
        client=client,
        device=device,
        defect_declared="Дефект",
        receptionist=receptionist,
    )


@pytest.mark.django_db
def test_client_receipt_create_and_list(api: APIClient, client_stock_perms) -> None:
    storekeeper = make_storekeeper(username="sk-cr")
    client = ClientFactory()
    warehouse = WarehouseFactory(client=client)
    part = PartFactory()

    create_resp = api.post(
        "/api/v1/client-receipts/",
        {
            "client": client.pk,
            "warehouse": warehouse.pk,
            "document_number": "КЛ-42",
            "items": [
                {
                    "part": part.pk,
                    "quantity": "3.000",
                    "client_unit_price": "1500.00",
                }
            ],
        },
        format="json",
        **_auth(storekeeper),
    )
    assert create_resp.status_code == 201, create_resp.data
    assert create_resp.data["status"] == ClientReceiptStatus.POSTED
    assert create_resp.data["document_number"] == "КЛ-42"
    assert len(create_resp.data["items"]) == 1
    item = create_resp.data["items"][0]
    assert item["quantity"] == "3.000"
    assert item["client_unit_price"] == "1500.00"
    assert item["lot"] is not None

    list_resp = api.get("/api/v1/client-receipts/", **_auth(storekeeper))
    assert list_resp.status_code == 200
    assert list_resp.data["count"] >= 1
    assert list_resp.data["results"][0]["items_count"] == 1

    detail = api.get(
        f"/api/v1/client-receipts/{create_resp.data['id']}/",
        **_auth(storekeeper),
    )
    assert detail.status_code == 200
    assert detail.data["items"][0]["part_article"] == part.article


@pytest.mark.django_db
def test_client_receipt_forbidden_for_receptionist(api: APIClient, client_stock_perms) -> None:
    receptionist = make_receptionist(username="rec-cr")
    client = ClientFactory()
    warehouse = WarehouseFactory(client=client)
    part = PartFactory()
    response = api.post(
        "/api/v1/client-receipts/",
        {
            "client": client.pk,
            "warehouse": warehouse.pk,
            "items": [{"part": part.pk, "quantity": "1"}],
        },
        format="json",
        **_auth(receptionist),
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_client_stock_flow_take_return_report(api: APIClient, client_stock_perms) -> None:
    storekeeper = make_storekeeper(username="sk-flow")
    receptionist = make_receptionist(username="rec-flow")
    client = ClientFactory()
    warehouse = WarehouseFactory(client=client)
    part = PartFactory()
    headers = _auth(storekeeper)

    receipt = api.post(
        "/api/v1/client-receipts/",
        {
            "client": client.pk,
            "warehouse": warehouse.pk,
            "items": [{"part": part.pk, "quantity": "5.000", "client_unit_price": "10.00"}],
        },
        format="json",
        **headers,
    )
    assert receipt.status_code == 201
    lot_id = receipt.data["items"][0]["lot"]

    stock = api.get(f"/api/v1/clients/{client.pk}/stock/", **headers)
    assert stock.status_code == 200
    assert stock.data["count"] == 1
    row = stock.data["results"][0]
    assert row["lot"] == lot_id
    assert row["quantity"] == "5.000"
    assert row["is_sellable"] is False
    assert row["warehouse_kind"] == "client"
    assert row["unit_cost"] == "0.00"

    order = _create_order(client=client, receptionist=receptionist)
    take = api.post(
        f"/api/v1/clients/{client.pk}/stock/take-for-repair/",
        {"lot": lot_id, "quantity": "2.000", "order": order.pk},
        format="json",
        **_auth(receptionist),
    )
    assert take.status_code == 201, take.data
    assert take.data["document_ref"] == f"repairorder:{order.pk}"
    assert len(take.data["movements"]) == 2

    from django.utils import timezone

    order.closed_at = timezone.now()
    order.save(update_fields=["closed_at"])
    denied = api.post(
        f"/api/v1/clients/{client.pk}/stock/take-for-repair/",
        {"lot": lot_id, "quantity": "1.000", "order": order.pk},
        format="json",
        **_auth(receptionist),
    )
    assert denied.data["code"] == "order_closed"

    stock_zone = api.get(
        f"/api/v1/clients/{client.pk}/stock/",
        **headers,
    )
    kinds = {r["warehouse_kind"] for r in stock_zone.data["results"]}
    assert "consignment_zone" in kinds
    assert "client" in kinds

    ret = api.post(
        f"/api/v1/clients/{client.pk}/stock/return/",
        {"lot": lot_id, "quantity": "1.000", "warehouse": warehouse.pk},
        format="json",
        **headers,
    )
    assert ret.status_code == 201, ret.data
    assert ret.data["document_ref"] == f"client_return:{lot_id}"

    movements = api.get(
        f"/api/v1/clients/{client.pk}/stock/movements/",
        **headers,
    )
    assert movements.status_code == 200
    assert movements.data["count"] >= 1
    assert "part_article" in movements.data["results"][0]

    report = api.get(
        "/api/v1/reports/client-consignment/",
        {"client": client.pk},
        **headers,
    )
    assert report.status_code == 200, report.data
    assert report.data["client"] == client.pk
    assert report.data["receipts"] == "5.000"
    assert report.data["taken_for_repair"] == "2.000"
    assert report.data["returned"] == "1.000"
    opening = Decimal(report.data["opening_balance"])
    closing = Decimal(report.data["closing_balance"])
    move_sum = Decimal(report.data["movements_sum"])
    assert opening + move_sum == closing

    excel = api.get(
        "/api/v1/reports/client-consignment/",
        {"client": client.pk, "warehouse": warehouse.pk, "format": "xlsx"},
        **headers,
    )
    assert excel.status_code == 200
    worksheet = load_workbook(BytesIO(excel.content)).active
    excel_headers, excel_row = worksheet.values
    assert excel_row[excel_headers.index("lot")] == lot_id
    assert Decimal(excel_row[excel_headers.index("receipts")]) == Decimal("5.000")


@pytest.mark.django_db
def test_take_for_repair_foreign_order_rejected(api: APIClient, client_stock_perms) -> None:
    storekeeper = make_storekeeper(username="sk-foreign")
    receptionist = make_receptionist(username="rec-foreign")
    owner = ClientFactory()
    other = ClientFactory()
    warehouse = WarehouseFactory(client=owner)
    part = PartFactory()

    receipt = api.post(
        "/api/v1/client-receipts/",
        {
            "client": owner.pk,
            "warehouse": warehouse.pk,
            "items": [{"part": part.pk, "quantity": "1"}],
        },
        format="json",
        **_auth(storekeeper),
    )
    lot_id = receipt.data["items"][0]["lot"]
    foreign_order = _create_order(client=other, receptionist=receptionist)

    response = api.post(
        f"/api/v1/clients/{owner.pk}/stock/take-for-repair/",
        {"lot": lot_id, "quantity": "1", "order": foreign_order.pk},
        format="json",
        **_auth(receptionist),
    )
    # заказ другого клиента не находится в queryset клиента URL
    assert response.status_code == 404


@pytest.mark.django_db
def test_receive_removed_creates_used_lot(api: APIClient, client_stock_perms) -> None:
    receptionist = make_receptionist(username="rec-removed")
    client = ClientFactory()
    warehouse = WarehouseFactory(client=client)
    part = PartFactory()
    order = _create_order(client=client, receptionist=receptionist)

    response = api.post(
        f"/api/v1/clients/{client.pk}/stock/receive-removed/",
        {
            "order": order.pk,
            "part": part.pk,
            "quantity": "1.000",
            "warehouse": warehouse.pk,
            "note": "Снято с аппарата",
        },
        format="json",
        **_auth(receptionist),
    )
    assert response.status_code == 201, response.data
    assert response.data["source"] == LotSource.CLIENT
    assert response.data["condition"] == "used"
    assert response.data["unit_cost"] == "0.00"


@pytest.mark.django_db
def test_lot_is_sellable_false_for_consignment(api: APIClient, client_stock_perms) -> None:
    storekeeper = make_storekeeper(username="sk-sellable")
    client = ClientFactory()
    warehouse = WarehouseFactory(client=client)
    part = PartFactory()
    receipt = api.post(
        "/api/v1/client-receipts/",
        {
            "client": client.pk,
            "warehouse": warehouse.pk,
            "items": [{"part": part.pk, "quantity": "1"}],
        },
        format="json",
        **_auth(storekeeper),
    )
    lot_id = receipt.data["items"][0]["lot"]
    detail = api.get(f"/api/v1/lots/{lot_id}/", **_auth(storekeeper))
    assert detail.status_code == 200
    assert detail.data["is_sellable"] is False
    assert detail.data["source"] == LotSource.CLIENT


@pytest.mark.django_db
def test_report_requires_client_and_storekeeper(api: APIClient, client_stock_perms) -> None:
    technician = make_technician(username="tech-report")
    storekeeper = make_storekeeper(username="sk-report")
    client = ClientFactory()

    missing = api.get("/api/v1/reports/client-consignment/", **_auth(storekeeper))
    assert missing.status_code == 400
    assert missing.data["code"] == "validation_error"

    forbidden = api.get(
        "/api/v1/reports/client-consignment/",
        {"client": client.pk},
        **_auth(technician),
    )
    assert forbidden.status_code == 403
    forbidden_xlsx = api.get(
        "/api/v1/reports/client-consignment/",
        {"client": client.pk, "format": "xlsx"},
        **_auth(technician),
    )
    assert forbidden_xlsx.status_code == 403

    ok = api.get(
        "/api/v1/reports/client-consignment/",
        {"client": client.pk},
        **_auth(storekeeper),
    )
    assert ok.status_code == 200
    assert ok.data["closing_balance"] == "0.000"


@pytest.mark.django_db
def test_inventory_seeds_client_reconciliation(api: APIClient, client_stock_perms) -> None:
    storekeeper = make_storekeeper(username="sk-inv")
    client = ClientFactory()
    warehouse = WarehouseFactory(client=client)
    part = PartFactory()
    headers = _auth(storekeeper)

    api.post(
        "/api/v1/client-receipts/",
        {
            "client": client.pk,
            "warehouse": warehouse.pk,
            "items": [{"part": part.pk, "quantity": "2"}],
        },
        format="json",
        **headers,
    )
    inv = api.post(
        "/api/v1/inventories/",
        {"warehouse": warehouse.pk},
        format="json",
        **headers,
    )
    assert inv.status_code == 201, inv.data
    assert len(inv.data["items"]) == 1
    assert inv.data["items"][0]["expected_quantity"] == "2.000"
    assert inv.data["items"][0]["actual_quantity"] == "2.000"


@pytest.mark.django_db
def test_admin_can_create_receipt(api: APIClient, client_stock_perms) -> None:
    admin = make_admin(username="admin-cr")
    client = ClientFactory()
    warehouse = WarehouseFactory(client=client)
    part = PartFactory()
    response = api.post(
        "/api/v1/client-receipts/",
        {
            "client": client.pk,
            "warehouse": warehouse.pk,
            "items": [{"part": part.pk, "quantity": "1"}],
        },
        format="json",
        **_auth(admin),
    )
    assert response.status_code == 201
