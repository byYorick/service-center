from __future__ import annotations

from decimal import Decimal

import pytest
from django.contrib.auth.models import Group, Permission
from rest_framework.test import APIClient

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.loaners.models import LoanerItemState
from apps.trade.models import TeardownStatus
from apps.trade.services.purchases import PurchaseItemInput
from apps.trade.services.purchases import create_draft as create_purchase
from apps.trade.services.purchases import post as post_purchase
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import LotCondition, LotSource, StockLot
from apps.warehouse.services import stock as stock_service
from tests.factories import (
    LoanerItemFactory,
    PartFactory,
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


def _grant_teardown_api_perms() -> None:
    """Права как в trade.0008_assign_teardown_permissions (+ view_cost / движения)."""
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
                ("trade", "teardown", ["view_teardown"]),
                ("trade", "teardownitem", ["view_teardownitem"]),
                ("warehouse", "stocklot", ["view_stocklot"]),
            ],
        )

    for role in ("admin", "storekeeper"):
        add_perms(
            role,
            [
                (
                    "trade",
                    "teardown",
                    ["add_teardown", "change_teardown"],
                ),
                (
                    "trade",
                    "teardownitem",
                    ["add_teardownitem", "change_teardownitem", "delete_teardownitem"],
                ),
                ("warehouse", "stocklot", ["view_cost"]),
                ("warehouse", "stockmovement", ["add_stockmovement", "change_stockmovement"]),
            ],
        )

    add_perms(
        "admin",
        [
            ("trade", "teardown", ["delete_teardown", "void_document"]),
        ],
    )


@pytest.fixture
def teardown_perms(db):
    _grant_teardown_api_perms()


def _buy_donor(
    *,
    user,
    unit_cost: str = "100.00",
    quantity: str = "1",
    part=None,
) -> StockLot:
    part = part or PartFactory()
    purchase = create_purchase(
        supplier=SupplierFactory(),
        user=user,
        items=[
            PurchaseItemInput(
                part=part,
                condition=LotCondition.USED,
                quantity=quantity,
                unit_cost=unit_cost,
                sale_price=None,
            )
        ],
    )
    posted = post_purchase(purchase=purchase, user=user)
    lot = posted.items.get().lot
    assert lot is not None
    return lot


def _create_draft(api: APIClient, user, **body) -> dict:
    response = api.post("/api/v1/teardowns/", body, format="json", **_auth(user))
    assert response.status_code == 201, response.data
    return response.data


def _add_item(api: APIClient, user, teardown_id: int, **body) -> dict:
    response = api.post(
        f"/api/v1/teardowns/{teardown_id}/items/",
        body,
        format="json",
        **_auth(user),
    )
    assert response.status_code == 201, response.data
    return response.data


def _post_teardown(api: APIClient, user, teardown_id: int) -> dict:
    response = api.post(
        f"/api/v1/teardowns/{teardown_id}/post/",
        {},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 200, response.data
    return response.data


@pytest.mark.django_db
def test_teardowns_require_auth(api: APIClient) -> None:
    assert api.get("/api/v1/teardowns/").status_code == 401


@pytest.mark.django_db
def test_create_list_retrieve_draft(api: APIClient, teardown_perms) -> None:
    user = make_storekeeper(username="sk-td-create")
    donor = _buy_donor(user=user, unit_cost="150.00")
    data = _create_draft(api, user, source_lot=donor.pk, comment="разбор")

    assert data["status"] == TeardownStatus.DRAFT
    assert data["source_lot"] == donor.pk
    assert data["source_loaner_item"] is None
    assert data["source_cost"] == "150.00"
    assert data["items"] == []
    assert data["comment"] == "разбор"
    assert data["source_lot_part_article"] == donor.part.article

    listing = api.get("/api/v1/teardowns/", **_auth(user))
    assert listing.status_code == 200
    row = next(r for r in listing.data["results"] if r["id"] == data["id"])
    assert row["items_count"] == 0
    assert row["source_cost"] == "150.00"
    assert donor.part.article in row["source_label"]

    detail = api.get(f"/api/v1/teardowns/{data['id']}/", **_auth(user))
    assert detail.status_code == 200
    assert detail.data["id"] == data["id"]


@pytest.mark.django_db
def test_create_requires_xor_source(api: APIClient, teardown_perms) -> None:
    user = make_storekeeper(username="sk-td-xor")
    donor = _buy_donor(user=user)
    loaner = LoanerItemFactory(state=LoanerItemState.IN_FUND)

    empty = api.post("/api/v1/teardowns/", {}, format="json", **_auth(user))
    assert empty.status_code == 400
    assert empty.data["code"] == "teardown_source_xor"

    both = api.post(
        "/api/v1/teardowns/",
        {"source_lot": donor.pk, "source_loaner_item": loaner.pk},
        format="json",
        **_auth(user),
    )
    assert both.status_code == 400
    assert both.data["code"] == "teardown_source_xor"


@pytest.mark.django_db
def test_create_from_loaner(api: APIClient, teardown_perms) -> None:
    user = make_storekeeper(username="sk-td-loaner")
    loaner = LoanerItemFactory(
        state=LoanerItemState.IN_FUND,
        acquired_cost=Decimal("2000.00"),
        invested_cost=Decimal("500.00"),
    )
    data = _create_draft(api, user, source_loaner_item=loaner.pk)
    assert data["source_loaner_item"] == loaner.pk
    assert data["source_cost"] == "2500.00"
    assert data["source_loaner_inventory_no"] == loaner.inventory_no


@pytest.mark.django_db
def test_items_crud_and_preview(api: APIClient, teardown_perms) -> None:
    user = make_storekeeper(username="sk-td-items")
    donor = _buy_donor(user=user, unit_cost="100.00")
    draft = _create_draft(api, user, source_lot=donor.pk)
    part_a = PartFactory()
    part_b = PartFactory()

    item = _add_item(
        api,
        user,
        draft["id"],
        part=part_a.pk,
        quantity="1",
        estimated_value="60.00",
    )
    assert item["part"] == part_a.pk
    assert item["estimated_value"] == "60.00"
    assert item["is_scrap"] is False
    assert item["allocated_cost"] is None

    scrap = _add_item(
        api,
        user,
        draft["id"],
        part=part_b.pk,
        quantity="1",
        estimated_value="0.00",
    )
    assert scrap["is_scrap"] is True

    patched = api.patch(
        f"/api/v1/teardowns/{draft['id']}/items/{item['id']}/",
        {"estimated_value": "40.00"},
        format="json",
        **_auth(user),
    )
    assert patched.status_code == 200, patched.data
    assert patched.data["estimated_value"] == "40.00"

    preview = api.get(
        f"/api/v1/teardowns/{draft['id']}/allocation-preview/",
        **_auth(user),
    )
    assert preview.status_code == 200, preview.data
    assert preview.data["source_cost"] == "100.00"
    assert sum(Decimal(line["allocated_cost"]) for line in preview.data["lines"]) == Decimal(
        "100.00"
    )
    scrap_line = next(line for line in preview.data["lines"] if line["item_id"] == scrap["id"])
    assert scrap_line["is_scrap"] is True
    assert scrap_line["allocated_cost"] == "0.00"

    deleted = api.delete(
        f"/api/v1/teardowns/{draft['id']}/items/{scrap['id']}/",
        **_auth(user),
    )
    assert deleted.status_code == 204


@pytest.mark.django_db
def test_patch_header_and_delete_draft(api: APIClient, teardown_perms) -> None:
    user = make_storekeeper(username="sk-td-patch")
    admin = make_admin(username="admin-td-del")
    donor = _buy_donor(user=user)
    draft = _create_draft(api, user, source_lot=donor.pk, comment="old")

    patched = api.patch(
        f"/api/v1/teardowns/{draft['id']}/",
        {"comment": "new", "date": "2026-01-15"},
        format="json",
        **_auth(user),
    )
    assert patched.status_code == 200
    assert patched.data["comment"] == "new"
    assert patched.data["date"] == "2026-01-15"

    # BR-41: storekeeper не удаляет документ.
    forbidden = api.delete(f"/api/v1/teardowns/{draft['id']}/", **_auth(user))
    assert forbidden.status_code == 403

    deleted = api.delete(f"/api/v1/teardowns/{draft['id']}/", **_auth(admin))
    assert deleted.status_code == 204
    assert api.get(f"/api/v1/teardowns/{draft['id']}/", **_auth(user)).status_code == 404


@pytest.mark.django_db
def test_br41_storekeeper_cannot_delete_teardown_draft(api: APIClient, teardown_perms) -> None:
    user = make_storekeeper(username="sk-br41-td")
    donor = _buy_donor(user=user)
    draft = _create_draft(api, user, source_lot=donor.pk)
    assert api.delete(f"/api/v1/teardowns/{draft['id']}/", **_auth(user)).status_code == 403


@pytest.mark.django_db
def test_post_creates_lots_and_lot_card_links(api: APIClient, teardown_perms) -> None:
    user = make_storekeeper(username="sk-td-post")
    donor = _buy_donor(user=user, unit_cost="90.00")
    draft = _create_draft(api, user, source_lot=donor.pk)
    part = PartFactory()
    _add_item(
        api,
        user,
        draft["id"],
        part=part.pk,
        quantity="2",
        estimated_value="90.00",
    )
    posted = _post_teardown(api, user, draft["id"])
    assert posted["status"] == TeardownStatus.POSTED
    assert len(posted["items"]) == 1
    item = posted["items"][0]
    assert item["allocated_cost"] == "90.00"
    assert item["lot"] is not None
    assert item["lot_unit_cost"] == "45.00"

    lot_resp = api.get(f"/api/v1/lots/{item['lot']}/", **_auth(user))
    assert lot_resp.status_code == 200, lot_resp.data
    assert lot_resp.data["source"] == LotSource.TEARDOWN
    assert lot_resp.data["teardown"] == draft["id"]
    assert lot_resp.data["teardown_source_lot"] == donor.pk
    assert lot_resp.data["teardown_source_loaner_item"] is None


@pytest.mark.django_db
def test_post_not_draft_and_empty(api: APIClient, teardown_perms) -> None:
    user = make_storekeeper(username="sk-td-empty")
    donor = _buy_donor(user=user)
    draft = _create_draft(api, user, source_lot=donor.pk)

    empty = api.post(
        f"/api/v1/teardowns/{draft['id']}/post/",
        {},
        format="json",
        **_auth(user),
    )
    assert empty.status_code == 400
    assert empty.data["code"] == "teardown_empty"

    _add_item(
        api,
        user,
        draft["id"],
        part=PartFactory().pk,
        quantity="1",
        estimated_value="10.00",
    )
    _post_teardown(api, user, draft["id"])
    again = api.post(
        f"/api/v1/teardowns/{draft['id']}/post/",
        {},
        format="json",
        **_auth(user),
    )
    assert again.status_code == 400
    assert again.data["code"] == "teardown_not_draft"


@pytest.mark.django_db
def test_void_by_admin_forbidden_for_storekeeper(api: APIClient, teardown_perms) -> None:
    storekeeper = make_storekeeper(username="sk-td-void")
    admin = make_admin(username="ad-td-void")
    donor = _buy_donor(user=storekeeper)
    draft = _create_draft(api, storekeeper, source_lot=donor.pk)
    _add_item(
        api,
        storekeeper,
        draft["id"],
        part=PartFactory().pk,
        quantity="1",
        estimated_value="100.00",
    )
    _post_teardown(api, storekeeper, draft["id"])

    forbidden = api.post(
        f"/api/v1/teardowns/{draft['id']}/void/",
        {"reason": "ошибка"},
        format="json",
        **_auth(storekeeper),
    )
    assert forbidden.status_code == 403

    voided = api.post(
        f"/api/v1/teardowns/{draft['id']}/void/",
        {"reason": "ошибка"},
        format="json",
        **_auth(admin),
    )
    assert voided.status_code == 200, voided.data
    assert voided.data["status"] == TeardownStatus.VOIDED


@pytest.mark.django_db
def test_void_reason_required(api: APIClient, teardown_perms) -> None:
    storekeeper = make_storekeeper(username="sk-td-reason")
    admin = make_admin(username="ad-td-reason")
    donor = _buy_donor(user=storekeeper)
    draft = _create_draft(api, storekeeper, source_lot=donor.pk)
    _add_item(
        api,
        storekeeper,
        draft["id"],
        part=PartFactory().pk,
        quantity="1",
        estimated_value="50.00",
    )
    _post_teardown(api, storekeeper, draft["id"])

    missing = api.post(
        f"/api/v1/teardowns/{draft['id']}/void/",
        {},
        format="json",
        **_auth(admin),
    )
    assert missing.status_code == 400
    assert missing.data["code"] == "teardown_void_reason_required"

    blank = api.post(
        f"/api/v1/teardowns/{draft['id']}/void/",
        {"reason": "   "},
        format="json",
        **_auth(admin),
    )
    assert blank.status_code == 400
    assert blank.data["code"] == "teardown_void_reason_required"


@pytest.mark.django_db
def test_cost_hidden_without_view_cost(api: APIClient, teardown_perms) -> None:
    storekeeper = make_storekeeper(username="sk-td-cost")
    receptionist = make_receptionist(username="rc-td-cost")
    donor = _buy_donor(user=storekeeper)
    draft = _create_draft(api, storekeeper, source_lot=donor.pk)
    _add_item(
        api,
        storekeeper,
        draft["id"],
        part=PartFactory().pk,
        quantity="1",
        estimated_value="100.00",
    )

    detail = api.get(f"/api/v1/teardowns/{draft['id']}/", **_auth(receptionist))
    assert detail.status_code == 200
    assert detail.data["source_cost"] is None

    preview = api.get(
        f"/api/v1/teardowns/{draft['id']}/allocation-preview/",
        **_auth(receptionist),
    )
    assert preview.status_code == 200
    assert preview.data["source_cost"] is None
    assert all(line["allocated_cost"] is None for line in preview.data["lines"])


@pytest.mark.django_db
def test_receptionist_can_view_not_change(api: APIClient, teardown_perms) -> None:
    storekeeper = make_storekeeper(username="sk-td-roles")
    receptionist = make_receptionist(username="rc-td-roles")
    donor = _buy_donor(user=storekeeper)
    draft = _create_draft(api, storekeeper, source_lot=donor.pk)

    listing = api.get("/api/v1/teardowns/", **_auth(receptionist))
    assert listing.status_code == 200

    create = api.post(
        "/api/v1/teardowns/",
        {"source_lot": donor.pk},
        format="json",
        **_auth(receptionist),
    )
    assert create.status_code == 403

    patch = api.patch(
        f"/api/v1/teardowns/{draft['id']}/",
        {"comment": "x"},
        format="json",
        **_auth(receptionist),
    )
    assert patch.status_code == 403


@pytest.mark.django_db
def test_technician_can_view(api: APIClient, teardown_perms) -> None:
    storekeeper = make_storekeeper(username="sk-td-tech")
    technician = make_technician(username="tech-td")
    donor = _buy_donor(user=storekeeper)
    draft = _create_draft(api, storekeeper, source_lot=donor.pk)
    detail = api.get(f"/api/v1/teardowns/{draft['id']}/", **_auth(technician))
    assert detail.status_code == 200


@pytest.mark.django_db
def test_filter_by_status_and_source(api: APIClient, teardown_perms) -> None:
    user = make_storekeeper(username="sk-td-filter")
    donor = _buy_donor(user=user)
    draft = _create_draft(api, user, source_lot=donor.pk)
    _add_item(
        api,
        user,
        draft["id"],
        part=PartFactory().pk,
        quantity="1",
        estimated_value="10.00",
    )
    _post_teardown(api, user, draft["id"])

    filtered = api.get(
        "/api/v1/teardowns/",
        {"status": TeardownStatus.POSTED, "source_lot": donor.pk},
        **_auth(user),
    )
    assert filtered.status_code == 200
    assert filtered.data["count"] >= 1
    assert all(r["status"] == TeardownStatus.POSTED for r in filtered.data["results"])
    assert all(r["source_lot"] == donor.pk for r in filtered.data["results"])


@pytest.mark.django_db
def test_source_empty_lot(api: APIClient, teardown_perms) -> None:
    user = make_storekeeper(username="sk-td-empty-lot")
    donor = _buy_donor(user=user)
    main = service_main_warehouse()
    qty = stock_selectors.lot_balance(donor, warehouse=main, owner=None)
    stock_service.write_off(
        lot=donor,
        warehouse=main,
        quantity=qty,
        reason="тест",
        document_ref=f"test:wo:{donor.pk}",
        user=user,
        owner=None,
    )
    response = api.post(
        "/api/v1/teardowns/",
        {"source_lot": donor.pk},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "teardown_source_empty"


@pytest.mark.django_db
def test_repeat_teardown_draft_and_item(api: APIClient, teardown_perms) -> None:
    user = make_storekeeper(username="repeat-td")
    donor = _buy_donor(user=user, unit_cost="100.00")

    def send(path, data, key):
        response = api.post(path, data, format="json", HTTP_IDEMPOTENCY_KEY=key, **_auth(user))
        assert response.status_code == 201, response.data
        return response.data["id"]

    root = "/api/v1/teardowns/"
    body = {"source_lot": donor.pk}
    draft = send(root, body, "draft")
    assert send(root, body, "draft") == draft
    path = f"{root}{draft}/items/"
    row = {"part": PartFactory().pk, "quantity": "1.5", "estimated_value": "20.50"}
    assert send(path, row, "row") == send(path, row, "row")
    assert len(api.get(f"{root}{draft}/", **_auth(user)).data["items"]) == 1


@pytest.mark.django_db
def test_br37_preview_and_post_reject_same_rounding_error(api: APIClient, teardown_perms) -> None:
    user = make_storekeeper()
    donor = _buy_donor(user=user, unit_cost="100.00")
    draft = _create_draft(api, user, source_lot=donor.pk)
    part = PartFactory()
    row = _add_item(api, user, draft["id"], part=part.pk, quantity="3", estimated_value="100")
    url = f"/api/v1/teardowns/{draft['id']}/"
    for response in (
        api.get(url + "allocation-preview/", **_auth(user)),
        api.post(url + "post/", {}, format="json", **_auth(user)),
    ):
        assert response.status_code == 400
        assert response.data["code"] == "teardown_unit_cost_mismatch"
        assert part.article in response.data["detail"]
    # Две строки той же детали позволяют точно учесть оставшуюся копейку.
    fixed = api.patch(
        f"{url}items/{row['id']}/",
        {"quantity": "2", "estimated_value": "66.66"},
        format="json",
        **_auth(user),
    )
    assert fixed.status_code == 200
    _add_item(api, user, draft["id"], part=part.pk, quantity="1", estimated_value="33.34")
    items = _post_teardown(api, user, draft["id"])["items"]
    assert sum(Decimal(i["lot_unit_cost"]) * Decimal(i["quantity"]) for i in items) == Decimal(
        "100.00"
    )
