from __future__ import annotations

from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Group, Permission
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.finance.services import cash as cash_service
from apps.trade.models import PurchaseStatus
from apps.warehouse.models import LotCondition, MovementKind, StockLot, StockMovement
from apps.warehouse.services import stock as stock_service
from tests.factories import (
    PartFactory,
    RepairOrderFactory,
    SupplierFactory,
    make_admin,
    make_receptionist,
    make_storekeeper,
    make_technician,
    service_main_warehouse,
)


@pytest.fixture
def api() -> APIClient:
    return APIClient()


def _auth(user) -> dict[str, str]:
    access = str(RefreshToken.for_user(user).access_token)
    return {"HTTP_AUTHORIZATION": f"Bearer {access}"}


def _grant_purchase_api_perms() -> None:
    """Права как в trade.0003_assign_purchase_permissions (+ view_cost для BR-39)."""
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
                ("trade", "purchase", ["view_purchase"]),
                ("trade", "purchaseitem", ["view_purchaseitem"]),
                ("orders", "repairorder", ["view_repairorder"]),
            ],
        )

    for role in ("admin", "storekeeper"):
        add_perms(
            role,
            [
                (
                    "trade",
                    "purchase",
                    ["add_purchase", "change_purchase"],
                ),
                (
                    "trade",
                    "purchaseitem",
                    ["add_purchaseitem", "change_purchaseitem", "delete_purchaseitem"],
                ),
                ("warehouse", "stocklot", ["view_cost"]),
                ("warehouse", "stockmovement", ["add_stockmovement", "change_stockmovement"]),
            ],
        )

    add_perms(
        "admin",
        [
            ("trade", "purchase", ["delete_purchase", "void_document"]),
        ],
    )


@pytest.fixture
def purchase_perms(db):
    _grant_purchase_api_perms()


def _item_payload(
    *,
    part=None,
    quantity: str = "2",
    unit_cost: str = "100.00",
    condition: str = LotCondition.NEW,
    sale_price: str | None = None,
    reserved_for_order: int | None = None,
) -> dict:
    part = part or PartFactory()
    payload: dict = {
        "part": part.pk,
        "condition": condition,
        "quantity": quantity,
        "unit_cost": unit_cost,
    }
    if sale_price is not None:
        payload["sale_price"] = sale_price
    if reserved_for_order is not None:
        payload["reserved_for_order"] = reserved_for_order
    return payload


def _create_draft_via_api(api: APIClient, user, *, items=None, **extra) -> dict:
    supplier = SupplierFactory()
    body = {
        "supplier": supplier.pk,
        "document_number": "INV-1",
        "comment": "тест",
        "items": items or [_item_payload()],
        **extra,
    }
    response = api.post("/api/v1/purchases/", body, format="json", **_auth(user))
    assert response.status_code == 201, response.data
    return response.data


@pytest.mark.django_db
def test_purchases_require_auth(api: APIClient) -> None:
    assert api.get("/api/v1/purchases/").status_code == 401


@pytest.mark.django_db
def test_create_draft_and_list(api: APIClient, purchase_perms) -> None:
    user = make_storekeeper(username="sk-create")
    service_main_warehouse()
    part = PartFactory()
    data = _create_draft_via_api(
        api,
        user,
        items=[_item_payload(part=part, quantity="3", unit_cost="50.00")],
    )
    assert data["status"] == PurchaseStatus.DRAFT
    assert data["total"] == "150.00"
    assert len(data["items"]) == 1
    assert data["items"][0]["unit_cost"] == "50.00"
    assert data["cash_transaction_id"] is None
    assert StockMovement.objects.count() == 0

    listed = api.get("/api/v1/purchases/", **_auth(user))
    assert listed.status_code == 200
    assert listed.data["count"] >= 1
    row = next(r for r in listed.data["results"] if r["id"] == data["id"])
    assert row["items_count"] == 1
    assert row["total"] == "150.00"
    assert row["supplier_name"]


@pytest.mark.django_db
def test_list_purchase_totals_do_not_query_each_purchase(api: APIClient, purchase_perms) -> None:
    user = make_storekeeper()
    part = PartFactory()
    headers = _auth(user)
    url = "/api/v1/purchases/?page_size=2"

    _create_draft_via_api(
        api, user, items=[_item_payload(part=part, quantity="1", unit_cost="50.00")]
    )
    with CaptureQueriesContext(connection) as one_row:
        assert api.get(url, **headers).status_code == 200

    for _ in range(3):
        _create_draft_via_api(
            api, user, items=[_item_payload(part=part, quantity="1", unit_cost="50.00")]
        )
    with CaptureQueriesContext(connection) as four_rows:
        result = api.get(url, **headers)

    assert result.status_code == 200
    assert result.data["count"] == 4
    assert len(result.data["results"]) == 2
    assert result.data["period_total"] == "200.00"
    assert {row["total"] for row in result.data["results"]} == {"50.00"}
    assert len(four_rows) == len(one_row)


@pytest.mark.django_db
def test_br39_hides_cost_without_view_cost(api: APIClient, purchase_perms) -> None:
    storekeeper = make_storekeeper(username="sk-cost")
    service_main_warehouse()
    created = _create_draft_via_api(
        api,
        storekeeper,
        items=[_item_payload(quantity="2", unit_cost="75.00")],
    )

    receptionist = make_receptionist(username="rec-cost")
    detail = api.get(f"/api/v1/purchases/{created['id']}/", **_auth(receptionist))
    assert detail.status_code == 200
    assert detail.data["total"] is None
    assert detail.data["items"][0]["unit_cost"] is None
    assert detail.data["items"][0]["line_total"] is None

    listed = api.get("/api/v1/purchases/", **_auth(receptionist))
    row = next(r for r in listed.data["results"] if r["id"] == created["id"])
    assert row["total"] is None


@pytest.mark.django_db
def test_receptionist_cannot_create(api: APIClient, purchase_perms) -> None:
    user = make_receptionist(username="rec-no-add")
    supplier = SupplierFactory()
    response = api.post(
        "/api/v1/purchases/",
        {"supplier": supplier.pk, "items": [_item_payload()]},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_patch_and_delete_draft(api: APIClient, purchase_perms) -> None:
    user = make_storekeeper(username="sk-patch")
    admin = make_admin(username="admin-del-purchase")
    service_main_warehouse()
    created = _create_draft_via_api(api, user)
    part = PartFactory()

    patched = api.patch(
        f"/api/v1/purchases/{created['id']}/",
        {
            "comment": "обновлено",
            "items": [_item_payload(part=part, quantity="1", unit_cost="10.00")],
        },
        format="json",
        **_auth(user),
    )
    assert patched.status_code == 200
    assert patched.data["comment"] == "обновлено"
    assert patched.data["total"] == "10.00"
    assert len(patched.data["items"]) == 1

    # BR-41: storekeeper не удаляет документ.
    forbidden = api.delete(f"/api/v1/purchases/{created['id']}/", **_auth(user))
    assert forbidden.status_code == 403

    deleted = api.delete(f"/api/v1/purchases/{created['id']}/", **_auth(admin))
    assert deleted.status_code == 204
    assert api.get(f"/api/v1/purchases/{created['id']}/", **_auth(user)).status_code == 404


@pytest.mark.django_db
def test_br41_storekeeper_cannot_delete_purchase_draft(api: APIClient, purchase_perms) -> None:
    user = make_storekeeper(username="sk-br41-del")
    service_main_warehouse()
    created = _create_draft_via_api(api, user)
    response = api.delete(f"/api/v1/purchases/{created['id']}/", **_auth(user))
    assert response.status_code == 403


@pytest.mark.django_db
def test_br41_admin_deletes_draft_voids_posted(api: APIClient, purchase_perms) -> None:
    admin = make_admin(username="admin-br41")
    service_main_warehouse()
    draft = _create_draft_via_api(api, admin)
    assert api.delete(f"/api/v1/purchases/{draft['id']}/", **_auth(admin)).status_code == 204

    posted = _create_draft_via_api(api, admin)
    api.post(f"/api/v1/purchases/{posted['id']}/post/", format="json", **_auth(admin))
    assert api.delete(f"/api/v1/purchases/{posted['id']}/", **_auth(admin)).status_code == 400
    voided = api.post(
        f"/api/v1/purchases/{posted['id']}/void/",
        {"reason": "ошибка"},
        format="json",
        **_auth(admin),
    )
    assert voided.status_code == 200
    assert voided.data["status"] == "voided"


@pytest.mark.django_db
def test_post_creates_lots_and_cash(api: APIClient, purchase_perms) -> None:
    user = make_storekeeper(username="sk-post")
    main = service_main_warehouse()
    part_new = PartFactory()
    part_used = PartFactory()
    created = _create_draft_via_api(
        api,
        user,
        items=[
            _item_payload(part=part_new, quantity="3", unit_cost="100.00"),
            _item_payload(
                part=part_used,
                quantity="1",
                unit_cost="40.00",
                condition=LotCondition.USED,
                sale_price="90.00",
            ),
        ],
    )

    with patch.object(cash_service, "register", wraps=cash_service.register) as mocked:
        response = api.post(
            f"/api/v1/purchases/{created['id']}/post/",
            {},
            format="json",
            **_auth(user),
        )

    assert response.status_code == 200, response.data
    assert response.data["status"] == PurchaseStatus.POSTED
    assert response.data["posted_at"] is not None
    assert response.data["cash_transaction_id"] is not None
    assert response.data["total"] == "340.00"
    assert all(item["lot"] is not None for item in response.data["items"])
    used_item = next(i for i in response.data["items"] if i["condition"] == LotCondition.USED)
    assert used_item["sale_price"] == "90.00"

    mocked.assert_called_once()
    assert mocked.call_args.kwargs["kind"] == "purchase_expense"
    assert mocked.call_args.kwargs["amount"] == Decimal("340.00")
    assert StockMovement.objects.filter(kind=MovementKind.PURCHASE_IN).count() == 2
    assert StockLot.objects.count() == 2
    assert main.pk


@pytest.mark.django_db
def test_posted_immutable_and_not_deletable(api: APIClient, purchase_perms) -> None:
    user = make_storekeeper(username="sk-imm")
    admin = make_admin(username="admin-imm")
    service_main_warehouse()
    created = _create_draft_via_api(api, user)
    posted = api.post(
        f"/api/v1/purchases/{created['id']}/post/",
        {},
        format="json",
        **_auth(user),
    )
    assert posted.status_code == 200

    patch_resp = api.patch(
        f"/api/v1/purchases/{created['id']}/",
        {"comment": "нельзя"},
        format="json",
        **_auth(user),
    )
    assert patch_resp.status_code == 400
    assert patch_resp.data["code"] == "purchase_not_draft"

    # BR-41: без delete_purchase — 403; у admin проведённый всё равно не удаляется.
    del_forbidden = api.delete(f"/api/v1/purchases/{created['id']}/", **_auth(user))
    assert del_forbidden.status_code == 403

    del_resp = api.delete(f"/api/v1/purchases/{created['id']}/", **_auth(admin))
    assert del_resp.status_code == 400
    assert del_resp.data["code"] == "purchase_not_draft"


@pytest.mark.django_db
def test_void_by_admin_and_forbidden_for_storekeeper(api: APIClient, purchase_perms) -> None:
    storekeeper = make_storekeeper(username="sk-void")
    admin = make_admin(username="adm-void")
    main = service_main_warehouse()
    created = _create_draft_via_api(
        api,
        storekeeper,
        items=[_item_payload(quantity="4", unit_cost="10.00")],
    )
    posted = api.post(
        f"/api/v1/purchases/{created['id']}/post/",
        {},
        format="json",
        **_auth(storekeeper),
    )
    assert posted.status_code == 200
    cash_id = posted.data["cash_transaction_id"]
    lot_id = posted.data["items"][0]["lot"]

    denied = api.post(
        f"/api/v1/purchases/{created['id']}/void/",
        {"reason": "ошибка"},
        format="json",
        **_auth(storekeeper),
    )
    assert denied.status_code == 403

    with patch.object(cash_service, "reverse", wraps=cash_service.reverse) as mocked:
        voided = api.post(
            f"/api/v1/purchases/{created['id']}/void/",
            {"reason": "ошибка"},
            format="json",
            **_auth(admin),
        )

    assert voided.status_code == 200, voided.data
    assert voided.data["status"] == PurchaseStatus.VOIDED
    assert voided.data["voided_at"] is not None
    mocked.assert_called_once()
    assert mocked.call_args.kwargs["transaction"].pk == cash_id
    from apps.warehouse import selectors as stock_selectors

    lot = StockLot.objects.get(pk=lot_id)
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("0")


@pytest.mark.django_db
def test_void_forbidden_when_lot_consumed(api: APIClient, purchase_perms) -> None:
    storekeeper = make_storekeeper(username="sk-consumed")
    admin = make_admin(username="adm-consumed")
    main = service_main_warehouse()
    created = _create_draft_via_api(
        api,
        storekeeper,
        items=[_item_payload(quantity="5", unit_cost="20.00")],
    )
    posted = api.post(
        f"/api/v1/purchases/{created['id']}/post/",
        {},
        format="json",
        **_auth(storekeeper),
    )
    lot = StockLot.objects.get(pk=posted.data["items"][0]["lot"])
    stock_service.issue(
        lot=lot,
        warehouse=main,
        quantity=Decimal("2"),
        kind=MovementKind.WRITE_OFF,
        document_ref="writeoff:api",
        user=storekeeper,
        comment="частичный расход",
    )

    response = api.post(
        f"/api/v1/purchases/{created['id']}/void/",
        {},
        format="json",
        **_auth(admin),
    )
    assert response.status_code == 400
    assert response.data["code"] == "purchase_lot_consumed"


@pytest.mark.django_db
def test_print_labels_posted_purchase(api: APIClient, purchase_perms, settings, tmp_path) -> None:
    from pathlib import Path

    from apps.printing.models import PrintJobStatus

    device = Path(tmp_path) / "lp-purchase"
    device.write_bytes(b"")
    settings.LABEL_PRINTER_DEVICE = str(device)
    settings.LABEL_PRINTER_TIMEOUT = 5.0

    user = make_storekeeper(username="sk-labels")
    service_main_warehouse()
    created = _create_draft_via_api(
        api,
        user,
        items=[
            _item_payload(quantity="1", unit_cost="10.00"),
            _item_payload(quantity="2", unit_cost="20.00"),
        ],
    )
    posted = api.post(
        f"/api/v1/purchases/{created['id']}/post/",
        {},
        format="json",
        **_auth(user),
    )
    assert posted.status_code == 200, posted.data
    lot_ids = [item["lot"] for item in posted.data["items"]]
    assert all(lot_ids)

    # Черновик — нельзя печатать.
    draft = _create_draft_via_api(api, user)
    draft_resp = api.post(
        f"/api/v1/purchases/{draft['id']}/print-labels/",
        {},
        format="json",
        **_auth(user),
    )
    assert draft_resp.status_code == 400
    assert draft_resp.data["code"] == "purchase_not_posted"

    response = api.post(
        f"/api/v1/purchases/{created['id']}/print-labels/",
        {},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 201, response.data
    assert response.data["count"] == 2
    assert len(response.data["results"]) == 2
    assert {row["object_ref"] for row in response.data["results"]} == {
        f"lot:{lot_ids[0]}",
        f"lot:{lot_ids[1]}",
    }
    assert all(row["status"] == PrintJobStatus.PRINTED for row in response.data["results"])


@pytest.mark.django_db
def test_pending_for_order(api: APIClient, purchase_perms) -> None:
    user = make_storekeeper(username="sk-pending")
    service_main_warehouse()
    order = RepairOrderFactory()
    other = RepairOrderFactory()
    created = _create_draft_via_api(
        api,
        user,
        items=[
            _item_payload(quantity="1", unit_cost="15.00", reserved_for_order=order.pk),
            _item_payload(quantity="1", unit_cost="5.00", reserved_for_order=other.pk),
        ],
    )
    assert created["items"][0]["reserved_for_order"] == order.pk
    assert created["items"][0]["reserved_for_order_number"] == order.number

    response = api.get(
        f"/api/v1/purchases/pending-for-order/{order.pk}/",
        **_auth(user),
    )
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert response.data["results"][0]["reserved_for_order"] == order.pk
    assert response.data["results"][0]["unit_cost"] == "15.00"

    tech = make_technician(username="tech-pending")
    # Мастер без назначения на заказ не видит заказ (BR-40) → 404.
    hidden = api.get(
        f"/api/v1/purchases/pending-for-order/{order.pk}/",
        **_auth(tech),
    )
    assert hidden.status_code == 404


@pytest.mark.django_db
def test_filters_by_status_and_supplier(api: APIClient, purchase_perms) -> None:
    user = make_storekeeper(username="sk-filter")
    service_main_warehouse()
    supplier_a = SupplierFactory(name="Альфа Поставка")
    supplier_b = SupplierFactory(name="Бета Поставка")
    draft_a = api.post(
        "/api/v1/purchases/",
        {
            "supplier": supplier_a.pk,
            "document_number": "A-100",
            "items": [_item_payload()],
        },
        format="json",
        **_auth(user),
    ).data
    draft_b = api.post(
        "/api/v1/purchases/",
        {
            "supplier": supplier_b.pk,
            "document_number": "B-200",
            "items": [_item_payload()],
        },
        format="json",
        **_auth(user),
    ).data
    api.post(
        f"/api/v1/purchases/{draft_b['id']}/post/",
        {},
        format="json",
        **_auth(user),
    )

    by_supplier = api.get(
        f"/api/v1/purchases/?supplier={supplier_a.pk}",
        **_auth(user),
    )
    assert by_supplier.status_code == 200
    assert all(r["supplier"] == supplier_a.pk for r in by_supplier.data["results"])

    by_status = api.get("/api/v1/purchases/?status=posted", **_auth(user))
    assert by_status.status_code == 200
    ids = {r["id"] for r in by_status.data["results"]}
    assert draft_b["id"] in ids
    assert draft_a["id"] not in ids

    search = api.get("/api/v1/purchases/?search=Альфа", **_auth(user))
    assert search.status_code == 200
    assert any(r["id"] == draft_a["id"] for r in search.data["results"])


@pytest.mark.django_db
def test_purchase_document_number_matches_within_supplier(api: APIClient, purchase_perms) -> None:
    user = make_storekeeper()
    service_main_warehouse()
    supplier = SupplierFactory()
    first = _create_draft_via_api(api, user, supplier=supplier.pk, document_number=" INV-010 ")
    second = _create_draft_via_api(api, user, supplier=supplier.pk, document_number="inv-010")
    _create_draft_via_api(api, user, supplier=supplier.pk, document_number="INV-0100")
    _create_draft_via_api(api, user, supplier=supplier.pk, document_number="")
    _create_draft_via_api(api, user, document_number="INV-010")
    params = {"supplier": supplier.pk, "document_number": " inv-010 "}
    response = api.get("/api/v1/purchases/", params, **_auth(user))
    assert response.status_code == 200
    assert {row["id"] for row in response.data["results"]} == {first["id"], second["id"]}
    params["exclude_id"] = first["id"]
    response = api.get("/api/v1/purchases/", params, **_auth(user))
    assert [row["id"] for row in response.data["results"]] == [second["id"]]
    assert not StockMovement.objects.exists()


@pytest.mark.django_db
def test_purchase_packs_across_suppliers_and_void_reason(api: APIClient, purchase_perms) -> None:
    admin = make_admin()
    service_main_warehouse()
    part = PartFactory(unit="шт")
    root = "/api/v1/purchases/"
    posted = []
    for cost in ("2.40", "3.20"):
        line = {**_item_payload(part=part, quantity="100", unit_cost=cost), "pack_size": "50"}
        draft = _create_draft_via_api(api, admin, items=[line])
        url = f"{root}{draft['id']}/"
        for size in ("0", "-1", "30"):
            invalid = api.patch(
                url, {"items": [{**line, "pack_size": size}]}, format="json", **_auth(admin)
            )
            assert invalid.status_code == 400
        saved = api.get(url, **_auth(admin)).data
        assert saved["items"][0]["pack_size"] == "50.000"
        assert saved["items"][0]["part_unit"] == "шт"
        result = api.post(url + "post/", {}, format="json", **_auth(admin))
        assert result.status_code == 200
        assert Decimal(result.data["total"]) == Decimal(cost) * 100
        assert result.data["items"][0]["part"] == part.pk
        posted.append(result.data)
    first, second = posted
    assert first["supplier"] != second["supplier"]
    assert first["items"][0]["lot"] != second["items"][0]["lot"]
    assert first["cash_transaction_id"] != second["cash_transaction_id"]
    url = f"{root}{second['id']}/"
    assert (
        api.post(url + "void/", {"reason": "  "}, format="json", **_auth(admin)).status_code == 400
    )
    assert api.get(url, **_auth(admin)).data["status"] == "posted"
    assert (
        api.post(url + "void/", {"reason": " Дубль "}, format="json", **_auth(admin)).status_code
        == 200
    )
    assert api.get(url, **_auth(admin)).data["void_reason"] == "Дубль"
    assert api.get(f"{root}{first['id']}/", **_auth(admin)).data["status"] == "posted"


@pytest.mark.django_db
def test_purchase_zero_cost_keeps_void_reason(api: APIClient, purchase_perms) -> None:
    admin = make_admin()
    service_main_warehouse()
    draft = _create_draft_via_api(api, admin, items=[_item_payload(unit_cost="0")])
    url = f"/api/v1/purchases/{draft['id']}/"
    posted = api.post(url + "post/", {}, format="json", **_auth(admin))
    assert posted.data["cash_transaction_id"] is None
    voided = api.post(url + "void/", {"reason": "Лишняя строка"}, format="json", **_auth(admin))
    assert voided.data["void_reason"] == "Лишняя строка"


@pytest.mark.django_db
def test_same_purchase_request_can_be_retried(api: APIClient, purchase_perms) -> None:
    user = make_storekeeper()
    payload = {"supplier": SupplierFactory().pk, "items": [_item_payload()]}
    headers = {**_auth(user), "HTTP_IDEMPOTENCY_KEY": "purchase-draft-retry"}
    first = api.post("/api/v1/purchases/", payload, format="json", **headers)
    retry = api.post("/api/v1/purchases/", payload, format="json", **headers)
    assert first.status_code == retry.status_code == 201
    assert retry.data["id"] == first.data["id"]
    assert api.get("/api/v1/purchases/", **_auth(user)).data["count"] == 1
