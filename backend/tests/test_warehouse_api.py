from __future__ import annotations

import json
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.warehouse.models import LotCondition, LotSource, MovementKind, Part, StockMovement
from apps.warehouse.services import stock as stock_service
from tests.factories import (
    ClientFactory,
    PartFactory,
    make_admin,
    make_receptionist,
    make_storekeeper,
)
from tests.factories.warehouse import exchange_fund_warehouse, service_main_warehouse


@pytest.fixture
def api() -> APIClient:
    return APIClient()


def _auth(user) -> dict[str, str]:
    access = str(RefreshToken.for_user(user).access_token)
    return {"HTTP_AUTHORIZATION": f"Bearer {access}"}


@pytest.mark.django_db
def test_zip_catalog_update_keeps_configured_price_and_minimum_stock(tmp_path) -> None:
    existing = PartFactory(article="ZIP-1", sale_price="123.45", min_stock="5.000")
    fixture = tmp_path / "zip.json"
    fixture.write_text(
        json.dumps(
            {
                "categories": ["ZIP"],
                "parts": [
                    {"article": "ZIP-1", "name": "Обновлённая позиция", "category": "ZIP"},
                    {"article": "ZIP-2", "name": "Новая позиция", "category": "ZIP"},
                ],
            }
        ),
        encoding="utf-8",
    )

    call_command("import_zip_catalog", "--fixture", str(fixture), "--update")

    existing.refresh_from_db()
    assert existing.name == "Обновлённая позиция"
    assert existing.category.name == "ZIP"
    assert existing.sale_price == Decimal("123.45")
    assert existing.min_stock == Decimal("5.000")
    created = Part.objects.get(article="ZIP-2")
    assert created.sale_price == Decimal("0.00")
    assert created.min_stock == Decimal("0.000")


def _grant_warehouse_api_perms() -> None:
    """Права как в data-миграциях 0003/0004 (на случай чистой тестовой БД)."""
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
                    "inventory",
                    ["view_inventory", "add_inventory", "change_inventory"],
                ),
                (
                    "warehouse",
                    "inventoryitem",
                    ["view_inventoryitem", "add_inventoryitem", "change_inventoryitem"],
                ),
            ],
        )


@pytest.fixture
def warehouse_perms(db):
    _grant_warehouse_api_perms()


def _receive_lot(
    *,
    part=None,
    quantity: Decimal = Decimal("10"),
    unit_cost: Decimal | str = "100.00",
    warehouse=None,
    owner=None,
    condition: str = LotCondition.NEW,
    user=None,
):
    wh = warehouse or service_main_warehouse()
    usr = user or make_storekeeper()
    lot = stock_service.create_lot(
        part=part or PartFactory(),
        condition=condition,
        unit_cost=unit_cost,
        source=LotSource.PURCHASE,
        source_ref="purchase:api-test",
    )
    stock_service.receive(
        lot=lot,
        warehouse=wh,
        quantity=quantity,
        kind=MovementKind.PURCHASE_IN,
        document_ref="purchase:api-test",
        user=usr,
        owner=owner,
    )
    return lot


@pytest.mark.django_db
def test_stock_requires_auth(api: APIClient) -> None:
    assert api.get("/api/v1/stock/").status_code == 401


@pytest.mark.django_db
def test_br39_stock_hides_cost_without_view_cost(api: APIClient, warehouse_perms) -> None:
    part = PartFactory(min_stock=Decimal("100"))
    _receive_lot(part=part, quantity=Decimal("5"), unit_cost="50.00")

    receptionist = make_receptionist(username="rec-cost")
    headers = _auth(receptionist)
    response = api.get("/api/v1/stock/", **headers)
    assert response.status_code == 200
    assert response.data["stock_value"] is None
    assert response.data["results"]
    assert response.data["results"][0]["unit_cost_avg"] is None

    storekeeper = make_storekeeper(username="sk-cost")
    sk_headers = _auth(storekeeper)
    sk_resp = api.get("/api/v1/stock/", **sk_headers)
    assert sk_resp.status_code == 200
    assert sk_resp.data["stock_value"] == "250.00"
    assert sk_resp.data["results"][0]["unit_cost_avg"] is not None


@pytest.mark.django_db
def test_br39_lot_detail_hides_unit_cost(api: APIClient, warehouse_perms) -> None:
    lot = _receive_lot(unit_cost="77.50")
    receptionist = make_receptionist(username="rec-lot")
    response = api.get(f"/api/v1/lots/{lot.pk}/", **_auth(receptionist))
    assert response.status_code == 200
    assert response.data["unit_cost"] is None
    assert "movements" in response.data
    assert response.data["balance"] == "10.000"

    admin = make_admin(username="adm-lot")
    admin_resp = api.get(f"/api/v1/lots/{lot.pk}/", **_auth(admin))
    assert admin_resp.data["unit_cost"] == "77.50"


@pytest.mark.django_db
def test_parts_lots_list(api: APIClient, warehouse_perms) -> None:
    part = PartFactory()
    lot = _receive_lot(part=part, quantity=Decimal("3"))
    user = make_storekeeper(username="sk-parts-lots")
    response = api.get(f"/api/v1/parts/{part.pk}/lots/", **_auth(user))
    assert response.status_code == 200
    assert response.data["count"] == 1
    row = response.data["results"][0]
    assert row["id"] == lot.pk
    assert row["balance"] == "3.000"
    assert row["placements"]
    assert row["unit_cost"] == "100.00"


@pytest.mark.django_db
def test_br02_transfer_insufficient_stock(api: APIClient, warehouse_perms) -> None:
    lot = _receive_lot(quantity=Decimal("2"))
    main = service_main_warehouse()
    other = exchange_fund_warehouse()
    user = make_storekeeper(username="sk-transfer-fail")
    response = api.post(
        "/api/v1/stock/transfers/",
        {
            "lot": lot.pk,
            "from_warehouse": main.pk,
            "to_warehouse": other.pk,
            "quantity": "5",
        },
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "insufficient_stock"


@pytest.mark.django_db
def test_br05_transfer_creates_pair(api: APIClient, warehouse_perms) -> None:
    lot = _receive_lot(quantity=Decimal("10"))
    main = service_main_warehouse()
    other = exchange_fund_warehouse()
    user = make_storekeeper(username="sk-transfer-ok")
    response = api.post(
        "/api/v1/stock/transfers/",
        {
            "lot": lot.pk,
            "from_warehouse": main.pk,
            "to_warehouse": other.pk,
            "quantity": "4",
            "comment": "перемещение",
        },
        format="json",
        **_auth(user),
    )
    assert response.status_code == 201
    assert response.data["document_ref"].startswith("stock_transfer:")
    kinds = {m["kind"] for m in response.data["movements"]}
    assert kinds == {"transfer_out", "transfer_in"}
    qty_sum = sum(Decimal(m["quantity"]) for m in response.data["movements"])
    assert qty_sum == Decimal("0")


@pytest.mark.django_db
def test_br05_transfer_replay_creates_only_one_movement_pair(api: APIClient, warehouse_perms):
    lot = _receive_lot(quantity=Decimal("10"))
    user = make_storekeeper()
    payload = {
        "lot": lot.pk,
        "from_warehouse": service_main_warehouse().pk,
        "to_warehouse": exchange_fund_warehouse().pk,
        "quantity": "3",
    }
    headers = {**_auth(user), "HTTP_IDEMPOTENCY_KEY": "stock-transfer-1"}
    url = "/api/v1/stock/transfers/"
    first = api.post(url, payload, format="json", **headers)
    assert first.status_code == 201, first.data
    replay = api.post(url, payload, format="json", **headers)
    assert replay.status_code == 201
    assert replay.json() == first.json()
    assert StockMovement.objects.filter(lot=lot, kind=MovementKind.TRANSFER_IN).count() == 1
    assert StockMovement.objects.filter(lot=lot, kind=MovementKind.TRANSFER_OUT).count() == 1


@pytest.mark.django_db
def test_br05_same_warehouse_rejected(api: APIClient, warehouse_perms) -> None:
    lot = _receive_lot(quantity=Decimal("5"))
    main = service_main_warehouse()
    user = make_storekeeper(username="sk-same-wh")
    response = api.post(
        "/api/v1/stock/transfers/",
        {
            "lot": lot.pk,
            "from_warehouse": main.pk,
            "to_warehouse": main.pk,
            "quantity": "1",
        },
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "same_warehouse"


@pytest.mark.django_db
def test_write_off_requires_reason_and_permission(api: APIClient, warehouse_perms) -> None:
    lot = _receive_lot(quantity=Decimal("5"))
    main = service_main_warehouse()
    receptionist = make_receptionist(username="rec-wo")
    denied = api.post(
        "/api/v1/stock/write-offs/",
        {
            "lot": lot.pk,
            "warehouse": main.pk,
            "quantity": "1",
            "reason": "брак",
        },
        format="json",
        **_auth(receptionist),
    )
    assert denied.status_code == 403

    storekeeper = make_storekeeper(username="sk-wo")
    empty_reason = api.post(
        "/api/v1/stock/write-offs/",
        {
            "lot": lot.pk,
            "warehouse": main.pk,
            "quantity": "1",
            "reason": "   ",
        },
        format="json",
        **_auth(storekeeper),
    )
    assert empty_reason.status_code == 400
    assert empty_reason.data["code"] == "write_off_reason_required"

    ok = api.post(
        "/api/v1/stock/write-offs/",
        {
            "lot": lot.pk,
            "warehouse": main.pk,
            "quantity": "1",
            "reason": "брак",
        },
        format="json",
        **_auth(storekeeper),
    )
    assert ok.status_code == 201
    assert ok.data["kind"] == "write_off"
    assert ok.data["quantity"] == "-1.000"


@pytest.mark.django_db
def test_pick_preview_fifo(api: APIClient, warehouse_perms) -> None:
    part = PartFactory()
    main = service_main_warehouse()
    user = make_storekeeper(username="sk-fifo")
    lot_old = _receive_lot(part=part, quantity=Decimal("3"), unit_cost="10.00", user=user)
    lot_new = _receive_lot(part=part, quantity=Decimal("5"), unit_cost="20.00", user=user)

    response = api.get(
        f"/api/v1/lots/{lot_new.pk}/pick-preview/",
        {"quantity": "4", "warehouse": main.pk},
        **_auth(user),
    )
    assert response.status_code == 200
    assert response.data["total"] == "4.000"
    allocs = response.data["allocations"]
    assert allocs[0]["lot_id"] == lot_old.pk
    assert allocs[0]["quantity"] == "3.000"
    assert allocs[1]["lot_id"] == lot_new.pk
    assert allocs[1]["quantity"] == "1.000"
    assert allocs[0]["unit_cost"] == "10.00"

    receptionist = make_receptionist(username="rec-fifo")
    denied = api.get(
        f"/api/v1/lots/{lot_new.pk}/pick-preview/",
        {"quantity": "1", "warehouse": main.pk},
        **_auth(receptionist),
    )
    assert denied.status_code == 403


@pytest.mark.django_db
def test_inventory_flow_apply(api: APIClient, warehouse_perms) -> None:
    lot = _receive_lot(quantity=Decimal("10"))
    main = service_main_warehouse()
    user = make_storekeeper(username="sk-inv")
    headers = _auth(user)

    created = api.post(
        "/api/v1/inventories/",
        {"warehouse": main.pk, "comment": "проверка"},
        format="json",
        **headers,
    )
    assert created.status_code == 201
    inv_id = created.data["id"]
    assert created.data["status"] == "draft"

    lines = api.put(
        f"/api/v1/inventories/{inv_id}/lines/",
        [{"lot": lot.pk, "actual_quantity": "8"}],
        format="json",
        **headers,
    )
    assert lines.status_code == 200
    assert len(lines.data) == 1
    assert lines.data[0]["difference"] == "-2.000"

    applied = api.post(f"/api/v1/inventories/{inv_id}/apply/", {}, format="json", **headers)
    assert applied.status_code == 200
    assert applied.data["inventory"]["status"] == "posted"
    assert any(m["kind"] == "inventory_adjust" for m in applied.data["movements"])

    # Повторное проведение запрещено (AR-08).
    again = api.post(f"/api/v1/inventories/{inv_id}/apply/", {}, format="json", **headers)
    assert again.status_code == 400
    assert again.data["code"] == "inventory_not_draft"

    receptionist = make_receptionist(username="rec-inv")
    denied = api.get("/api/v1/inventories/", **_auth(receptionist))
    assert denied.status_code == 403


@pytest.mark.django_db
def test_inventory_empty_apply(api: APIClient, warehouse_perms) -> None:
    main = service_main_warehouse()
    user = make_storekeeper(username="sk-inv-empty")
    headers = _auth(user)
    created = api.post(
        "/api/v1/inventories/",
        {"warehouse": main.pk},
        format="json",
        **headers,
    )
    inv_id = created.data["id"]
    applied = api.post(f"/api/v1/inventories/{inv_id}/apply/", {}, format="json", **headers)
    assert applied.status_code == 400
    assert applied.data["code"] == "inventory_empty"


@pytest.mark.django_db
def test_stock_owner_filter_service(api: APIClient, warehouse_perms) -> None:
    part = PartFactory()
    client = ClientFactory()
    user = make_storekeeper(username="sk-owner")
    _receive_lot(part=part, quantity=Decimal("4"), owner=None, user=user)
    _receive_lot(part=part, quantity=Decimal("2"), owner=client, user=user)

    service_only = api.get(
        "/api/v1/stock/",
        {"owner": ""},
        **_auth(user),
    )
    assert service_only.status_code == 200
    assert service_only.data["results"][0]["quantity"] == "4.000"

    owned = api.get(
        "/api/v1/stock/",
        {"owner": client.pk},
        **_auth(user),
    )
    assert owned.data["results"][0]["quantity"] == "2.000"


@pytest.mark.django_db
def test_opening_stock_api(api: APIClient, warehouse_perms) -> None:
    """POST /stock/openings/ создаёт остаток без кассы."""
    from apps.finance.models import CashTransaction
    from apps.warehouse.models import LotSource, MovementKind, StockLot

    part = PartFactory()
    main = service_main_warehouse()
    storekeeper = make_storekeeper(username="sk-open")
    before = CashTransaction.objects.count()

    response = api.post(
        "/api/v1/stock/openings/",
        {
            "part": part.pk,
            "warehouse": main.pk,
            "quantity": "4",
            "unit_cost": "80.00",
            "condition": "new",
            "comment": "Уже купленные",
        },
        format="json",
        **_auth(storekeeper),
    )
    assert response.status_code == 201, response.data
    assert response.data["lot_id"]
    assert response.data["movement"]["kind"] == MovementKind.OPENING_IN
    lot = StockLot.objects.get(pk=response.data["lot_id"])
    assert lot.source == LotSource.OPENING
    assert CashTransaction.objects.count() == before


@pytest.mark.django_db
def test_inventory_replay_does_not_duplicate_or_overwrite_later_count(api, warehouse_perms):
    lot = _receive_lot()
    headers = _auth(make_storekeeper())
    payload = {"warehouse": service_main_warehouse().pk}
    url = "/api/v1/inventories/"
    created = api.post(url, payload, format="json", HTTP_IDEMPOTENCY_KEY="draft", **headers)
    assert created.status_code == 201
    again = api.post(url, payload, format="json", HTTP_IDEMPOTENCY_KEY="draft", **headers)
    assert again.data["id"] == created.data["id"]
    detail = f"{url}{created.data['id']}/"
    assert api.patch(detail, {"status": "posted"}, format="json", **headers).status_code == 405

    def count(value, key):
        return api.put(
            detail + "lines/",
            [{"lot": lot.pk, "actual_quantity": value}],
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
            **headers,
        )

    assert count("8.5", "first").status_code == 200
    assert count("9", "second").status_code == 200
    assert count("8.5", "first").status_code == 200
    assert api.get(detail, **headers).data["items"][0]["actual_quantity"] == "9.000"
    applied = api.post(detail + "apply/", {}, format="json", **headers)
    assert applied.status_code == 200
    assert applied.data["movements"][0]["quantity"] == "-1.000"
