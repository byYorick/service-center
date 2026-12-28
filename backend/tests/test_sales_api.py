from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group, Permission
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.finance.models import CashKind, Payment, PaymentKind
from apps.trade.models import Sale, SaleStatus
from apps.warehouse.models import LotSource, MovementKind, StockLot, StockMovement
from apps.warehouse.services import stock as stock_service
from apps.warehouse.services.consignment import receive_from_client
from tests.factories import (
    ClientFactory,
    PartFactory,
    UserFactory,
    WarehouseFactory,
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


def _grant_sale_api_perms() -> None:
    """Права как в trade.0006_assign_sale_permissions (+ view_cost для BR-39)."""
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
                ("trade", "sale", ["view_sale"]),
                ("trade", "saleitem", ["view_saleitem"]),
                ("trade", "salereturn", ["view_salereturn"]),
                ("trade", "salereturnitem", ["view_salereturnitem"]),
            ],
        )

    for role in ("admin", "receptionist"):
        add_perms(
            role,
            [
                ("trade", "sale", ["add_sale", "change_sale"]),
                (
                    "trade",
                    "saleitem",
                    ["add_saleitem", "change_saleitem", "delete_saleitem"],
                ),
                ("trade", "salereturn", ["add_salereturn", "change_salereturn"]),
                (
                    "trade",
                    "salereturnitem",
                    ["add_salereturnitem", "change_salereturnitem"],
                ),
            ],
        )

    add_perms(
        "admin",
        [
            ("trade", "sale", ["delete_sale"]),
            ("trade", "purchase", ["void_document"]),
            ("warehouse", "stocklot", ["view_cost"]),
        ],
    )


@pytest.fixture
def sale_perms(db):
    _grant_sale_api_perms()


def _receive_lot(
    *,
    part=None,
    quantity: Decimal = Decimal("10"),
    unit_cost: str = "100.00",
    sale_price: str | None = "200.00",
    user=None,
) -> StockLot:
    user = user or UserFactory()
    part = part or PartFactory(sale_price=sale_price or "200.00")
    service_main_warehouse()
    lot = stock_service.create_lot(
        part=part,
        condition="new",
        unit_cost=unit_cost,
        source=LotSource.PURCHASE,
        source_ref="purchase:test",
        sale_price=sale_price,
        received_at=timezone.now(),
    )
    stock_service.receive(
        lot=lot,
        warehouse=service_main_warehouse(),
        quantity=quantity,
        kind=MovementKind.PURCHASE_IN,
        document_ref=f"purchase:test:{lot.pk}",
        user=user,
        owner=None,
    )
    return lot


def _create_draft(api: APIClient, user, **extra) -> dict:
    body = {"comment": "тест", **extra}
    response = api.post("/api/v1/sales/", body, format="json", **_auth(user))
    assert response.status_code == 201, response.data
    return response.data


def _add_item(api: APIClient, user, sale_id: int, **body) -> dict:
    response = api.post(
        f"/api/v1/sales/{sale_id}/items/",
        body,
        format="json",
        **_auth(user),
    )
    assert response.status_code == 201, response.data
    return response.data


def _post_sale(api: APIClient, user, sale_id: int, *, method: str = "cash") -> dict:
    response = api.post(
        f"/api/v1/sales/{sale_id}/post/",
        {"method": method},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 200, response.data
    return response.data


@pytest.mark.django_db
def test_sales_require_auth(api: APIClient) -> None:
    assert api.get("/api/v1/sales/").status_code == 401


@pytest.mark.django_db
def test_create_draft_list_and_retrieve(api: APIClient, sale_perms) -> None:
    user = make_receptionist(username="rc-sale-create")
    client = ClientFactory(name="Иванов", phone="+79990001122")
    data = _create_draft(api, user, client=client.pk, discount="0.00")

    assert data["status"] == SaleStatus.DRAFT
    assert data["client"] == client.pk
    assert data["client_name"] == "Иванов"
    assert data["discount"] == "0.00"
    assert data["total"] == "0.00"
    assert data["items"] == []
    assert data["payments"] == []
    assert data["returns"] == []
    assert data["cost_total"] is None
    assert data["margin"] is None

    listing = api.get("/api/v1/sales/", **_auth(user))
    assert listing.status_code == 200
    assert listing.data["count"] >= 1
    row = next(r for r in listing.data["results"] if r["id"] == data["id"])
    assert row["items_count"] == 0
    assert "cost_total" in row
    assert row["cost_total"] is None

    detail = api.get(f"/api/v1/sales/{data['id']}/", **_auth(user))
    assert detail.status_code == 200
    assert detail.data["number"] == data["number"]


@pytest.mark.django_db
def test_technician_cannot_create_sale(api: APIClient, sale_perms) -> None:
    user = make_technician(username="tech-sale")
    response = api.post("/api/v1/sales/", {}, format="json", **_auth(user))
    assert response.status_code == 403


@pytest.mark.django_db
def test_add_item_by_lot_and_post(api: APIClient, sale_perms) -> None:
    user = make_receptionist(username="rc-sale-post")
    admin = make_admin(username="admin-sale-view-cost")
    lot = _receive_lot(quantity=Decimal("5"), unit_cost="40.00", sale_price="120.00", user=admin)
    draft = _create_draft(api, user)
    item = _add_item(api, user, draft["id"], lot=lot.pk, quantity="2")

    assert item["lot"] == lot.pk
    assert item["price"] == "120.00"
    assert item["unit_cost"] is None
    assert item["line_total"] == "240.00"

    posted = _post_sale(api, user, draft["id"], method="card")
    assert posted["status"] == SaleStatus.POSTED
    assert posted["total"] == "240.00"
    assert posted["cost_total"] is None
    assert posted["margin"] is None
    assert len(posted["payments"]) == 1
    assert posted["payments"][0]["kind"] == PaymentKind.FINAL
    assert posted["payments"][0]["method"] == "card"

    payment = Payment.objects.get(sale_id=draft["id"])
    assert payment.cash_transaction.kind == CashKind.SALE_REVENUE
    assert StockMovement.objects.filter(
        kind=MovementKind.SALE_OUT,
        document_ref=f"sale:{draft['id']}",
    ).exists()

    admin_detail = api.get(f"/api/v1/sales/{draft['id']}/", **_auth(admin))
    assert admin_detail.status_code == 200
    assert admin_detail.data["cost_total"] == "80.00"
    assert admin_detail.data["margin"] == "160.00"
    assert admin_detail.data["items"][0]["unit_cost"] == "40.00"
    assert admin_detail.data["items"][0]["line_cost"] == "80.00"
    assert admin_detail.data["items"][0]["line_margin"] == "160.00"


@pytest.mark.django_db
def test_add_item_fifo_by_part(api: APIClient, sale_perms) -> None:
    user = make_receptionist(username="rc-fifo")
    admin = make_admin(username="admin-fifo")
    part = PartFactory(sale_price="150.00")
    older = _receive_lot(
        part=part,
        quantity=Decimal("2"),
        unit_cost="40.00",
        sale_price="150.00",
        user=admin,
    )
    newer = _receive_lot(
        part=part,
        quantity=Decimal("5"),
        unit_cost="60.00",
        sale_price="150.00",
        user=admin,
    )
    older.received_at = timezone.now() - timedelta(days=2)
    older.save(update_fields=["received_at", "updated_at"])
    newer.received_at = timezone.now()
    newer.save(update_fields=["received_at", "updated_at"])

    draft = _create_draft(api, user)
    payload = _add_item(api, user, draft["id"], part=part.pk, quantity="3")
    assert payload["count"] == 2
    assert payload["results"][0]["lot"] == older.pk
    assert payload["results"][0]["quantity"] == "2.000"
    assert payload["results"][1]["lot"] == newer.pk
    assert payload["results"][1]["quantity"] == "1.000"


@pytest.mark.django_db
def test_consignment_not_sellable_via_api(api: APIClient, sale_perms) -> None:
    user = make_receptionist(username="rc-consign")
    client = ClientFactory()
    warehouse = WarehouseFactory(client=client)
    receipt = receive_from_client(
        client=client,
        warehouse=warehouse,
        user=user,
        items=[{"part": PartFactory(), "quantity": Decimal("1"), "client_unit_price": "0"}],
    )
    lot = receipt.items.get().lot
    draft = _create_draft(api, user)

    response = api.post(
        f"/api/v1/sales/{draft['id']}/items/",
        {"lot": lot.pk, "quantity": "1"},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "consignment_not_sellable"


@pytest.mark.django_db
def test_update_and_delete_draft(api: APIClient, sale_perms) -> None:
    user = make_receptionist(username="rc-edit")
    admin = make_admin(username="admin-del-sale")
    client = ClientFactory()
    draft = _create_draft(api, user)
    patched = api.patch(
        f"/api/v1/sales/{draft['id']}/",
        {"client": client.pk, "discount": "5.00", "comment": "обновлено"},
        format="json",
        **_auth(user),
    )
    assert patched.status_code == 200
    assert patched.data["client"] == client.pk
    assert patched.data["discount"] == "5.00"
    assert patched.data["comment"] == "обновлено"

    # BR-41: приёмщик не удаляет документ.
    forbidden = api.delete(f"/api/v1/sales/{draft['id']}/", **_auth(user))
    assert forbidden.status_code == 403

    deleted = api.delete(f"/api/v1/sales/{draft['id']}/", **_auth(admin))
    assert deleted.status_code == 204
    assert not Sale.objects.filter(pk=draft["id"]).exists()


@pytest.mark.django_db
def test_br41_receptionist_cannot_delete_sale_draft(api: APIClient, sale_perms) -> None:
    user = make_receptionist(username="rc-br41-del")
    draft = _create_draft(api, user)
    assert api.delete(f"/api/v1/sales/{draft['id']}/", **_auth(user)).status_code == 403


@pytest.mark.django_db
def test_delete_item_from_draft(api: APIClient, sale_perms) -> None:
    user = make_receptionist(username="rc-del-item")
    admin = make_admin(username="admin-del-item")
    lot = _receive_lot(user=admin)
    draft = _create_draft(api, user)
    item = _add_item(api, user, draft["id"], lot=lot.pk, quantity="1")

    deleted = api.delete(
        f"/api/v1/sales/{draft['id']}/items/{item['id']}/",
        **_auth(user),
    )
    assert deleted.status_code == 204
    detail = api.get(f"/api/v1/sales/{draft['id']}/", **_auth(user))
    assert detail.data["items"] == []


@pytest.mark.django_db
def test_post_empty_sale_rejected(api: APIClient, sale_perms) -> None:
    user = make_receptionist(username="rc-empty")
    draft = _create_draft(api, user)
    response = api.post(
        f"/api/v1/sales/{draft['id']}/post/",
        {"method": "cash"},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "sale_empty"


@pytest.mark.django_db
def test_posted_sale_immutable(api: APIClient, sale_perms) -> None:
    user = make_receptionist(username="rc-immutable")
    admin = make_admin(username="admin-immutable")
    lot = _receive_lot(quantity=Decimal("3"), user=admin)
    draft = _create_draft(api, user)
    _add_item(api, user, draft["id"], lot=lot.pk, quantity="1")
    _post_sale(api, user, draft["id"])

    patch = api.patch(
        f"/api/v1/sales/{draft['id']}/",
        {"comment": "нет"},
        format="json",
        **_auth(user),
    )
    assert patch.status_code == 400
    assert patch.data["code"] == "sale_not_draft"

    add = api.post(
        f"/api/v1/sales/{draft['id']}/items/",
        {"lot": lot.pk, "quantity": "1"},
        format="json",
        **_auth(user),
    )
    assert add.status_code == 400
    assert add.data["code"] == "sale_not_draft"


@pytest.mark.django_db
def test_void_requires_admin(api: APIClient, sale_perms) -> None:
    receptionist = make_receptionist(username="rc-void")
    admin = make_admin(username="admin-void")
    lot = _receive_lot(quantity=Decimal("4"), unit_cost="25.00", sale_price="80.00", user=admin)
    draft = _create_draft(api, receptionist)
    _add_item(api, receptionist, draft["id"], lot=lot.pk, quantity="2")
    _post_sale(api, receptionist, draft["id"])

    forbidden = api.post(
        f"/api/v1/sales/{draft['id']}/void/",
        {"reason": "ошибка"},
        format="json",
        **_auth(receptionist),
    )
    assert forbidden.status_code == 403

    voided = api.post(
        f"/api/v1/sales/{draft['id']}/void/",
        {"reason": "ошибка кассира"},
        format="json",
        **_auth(admin),
    )
    assert voided.status_code == 200
    assert voided.data["status"] == SaleStatus.VOIDED


@pytest.mark.django_db
def test_return_via_api(api: APIClient, sale_perms) -> None:
    user = make_receptionist(username="rc-return")
    admin = make_admin(username="admin-return")
    lot = _receive_lot(quantity=Decimal("5"), unit_cost="40.00", sale_price="100.00", user=admin)
    draft = _create_draft(api, user)
    item = _add_item(api, user, draft["id"], lot=lot.pk, quantity="2", price="100.00")
    _post_sale(api, user, draft["id"])

    response = api.post(
        f"/api/v1/sales/{draft['id']}/returns/",
        {
            "method": "cash",
            "comment": "брак",
            "items": [{"sale_item": item["id"], "quantity": "1"}],
        },
        format="json",
        **_auth(user),
    )
    assert response.status_code == 201, response.data
    assert response.data["sale"] == draft["id"]
    assert len(response.data["items"]) == 1
    assert response.data["items"][0]["quantity"] == "1.000"
    assert response.data["items"][0]["unit_cost"] is None

    admin_return = api.get(f"/api/v1/sales/{draft['id']}/", **_auth(admin))
    assert admin_return.data["paid"] == admin_return.data["refunded"] == "100.00"
    assert admin_return.data["returns"][0]["items"][0]["unit_cost"] == "40.00"
    assert Payment.objects.filter(sale_id=draft["id"], kind=PaymentKind.REFUND).exists()


@pytest.mark.django_db
def test_legacy_receipt_pdf_redirects_to_document(api: APIClient, sale_perms) -> None:
    user = make_receptionist(username="rc-pdf")
    draft = _create_draft(api, user)
    response = api.get(f"/api/v1/sales/{draft['id']}/receipt.pdf/", **_auth(user))
    assert response.status_code == 302
    assert response.url == f"/api/v1/documents/sale_receipt/{draft['id']}.pdf"


@pytest.mark.django_db
def test_list_period_totals_use_filtered_sales_across_pages(api: APIClient, sale_perms) -> None:
    user = make_admin()
    lot = _receive_lot(user=user)
    for _ in range(2):
        draft = _create_draft(api, user, discount="10.00")
        _add_item(api, user, draft["id"], lot=lot.pk, quantity="1", price="50.00")
        _post_sale(api, user, draft["id"])
    _create_draft(api, user)
    url = "/api/v1/sales/?status=posted&page_size=1"

    result = api.get(url, **_auth(user))
    assert result.status_code == 200
    assert result.data["count"] == 2
    assert len(result.data["results"]) == 1
    assert result.data["period_total"] == "80.00"
    expected_margin = Decimal(result.data["results"][0]["margin"]) * 2
    assert Decimal(result.data["period_margin"]) == expected_margin

    receptionist = api.get(url, **_auth(make_receptionist()))
    assert receptionist.status_code == 200
    assert receptionist.data["period_total"] == "80.00"
    assert receptionist.data["period_margin"] is None


@pytest.mark.django_db
def test_storekeeper_can_view_but_not_change(api: APIClient, sale_perms) -> None:
    receptionist = make_receptionist(username="rc-sk-view")
    storekeeper = make_storekeeper(username="sk-sale-view")
    draft = _create_draft(api, receptionist)

    listing = api.get("/api/v1/sales/", **_auth(storekeeper))
    assert listing.status_code == 200

    create = api.post("/api/v1/sales/", {}, format="json", **_auth(storekeeper))
    assert create.status_code == 403

    patch = api.patch(
        f"/api/v1/sales/{draft['id']}/",
        {"comment": "нет"},
        format="json",
        **_auth(storekeeper),
    )
    assert patch.status_code == 403


@pytest.mark.django_db
def test_list_filters(api: APIClient, sale_perms) -> None:
    user = make_receptionist(username="rc-filter")
    client = ClientFactory()
    draft = _create_draft(api, user, client=client.pk)

    by_client = api.get(f"/api/v1/sales/?client={client.pk}", **_auth(user))
    assert by_client.status_code == 200
    assert all(r["client"] == client.pk for r in by_client.data["results"])

    by_status = api.get("/api/v1/sales/?status=draft", **_auth(user))
    assert by_status.status_code == 200
    assert any(r["id"] == draft["id"] for r in by_status.data["results"])

    search = api.get(f"/api/v1/sales/?search={draft['number']}", **_auth(user))
    assert search.status_code == 200
    assert any(r["id"] == draft["id"] for r in search.data["results"])


@pytest.mark.django_db
def test_br34_manual_lots_replay_and_stale_post(api: APIClient, sale_perms) -> None:
    user = make_receptionist()
    first = _receive_lot(quantity=Decimal("1"))
    second = _receive_lot(part=first.part, quantity=Decimal("1"))
    draft = _create_draft(api, user)
    path = f"/api/v1/sales/{draft['id']}/"
    headers = _auth(user)
    body = {
        "part": first.part_id,
        "quantity": "3",
        "allocations": [{"lot": first.pk, "quantity": "1"}, {"lot": second.pk, "quantity": "2"}],
    }
    invalid = api.post(path + "items/", body, format="json", **headers)
    assert invalid.data["code"] == "stock_unavailable"
    assert not Sale.objects.get(pk=draft["id"]).items.exists()
    body["quantity"] = "2"
    body["allocations"][1]["quantity"] = "1"
    for _ in range(2):
        result = api.post(
            path + "items/", body, format="json", HTTP_IDEMPOTENCY_KEY="manual-two", **headers
        )
        assert result.status_code == 201
        assert result.data["count"] == 2
    current = api.get(path, **headers).data
    assert len(current["items"]) == 2
    assert current["items_total"] == "400.00"
    stale = {"expected_updated_at": draft["updated_at"]}
    for response in [
        api.patch(path, {**stale, "discount": "100"}, format="json", **headers),
        api.post(path + "post/", {**stale, "method": "cash"}, format="json", **headers),
    ]:
        assert response.status_code == 409
        assert response.data["code"] == "sale_changed"
    assert not Payment.objects.exists()
    assert not StockMovement.objects.filter(kind=MovementKind.SALE_OUT).exists()
    posted = api.post(
        path + "post/",
        {"method": "card", "expected_updated_at": current["updated_at"]},
        format="json",
        **headers,
    )
    assert posted.data["paid"] == "400.00"
    assert posted.data["refunded"] == "0.00"
    voided = api.post(path + "void/", {}, format="json", **_auth(make_admin()))
    assert voided.data["paid"] == voided.data["refunded"] == "0.00"
