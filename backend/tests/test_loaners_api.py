"""API-тесты подменного фонда (слой 10)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group, Permission
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.loaners.models import LoanerItemState, LoanerOrigin, LoanerResolution
from apps.loaners.services import issues as issues_service
from apps.orders.models import ClosureType, OrderStatus
from apps.orders.services import works as works_service
from apps.warehouse.models import LotCondition, LotSource, MovementKind
from apps.warehouse.services import stock as stock_service
from tests.factories import (
    PartFactory,
    WorkTypeFactory,
    make_receptionist,
    make_storekeeper,
    make_technician,
)
from tests.factories.loaners import LoanerItemFactory
from tests.factories.orders import RepairOrderFactory
from tests.factories.warehouse import StockLotFactory, service_main_warehouse


@pytest.fixture
def api() -> APIClient:
    return APIClient()


def _auth(user) -> dict[str, str]:
    access = str(RefreshToken.for_user(user).access_token)
    return {"HTTP_AUTHORIZATION": f"Bearer {access}"}


def _grant_loaner_api_perms() -> None:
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

    for role in ("admin", "receptionist", "storekeeper"):
        add_perms(
            role,
            [
                ("loaners", "loaneritem", ["view_loaneritem"]),
                ("loaners", "loanerissue", ["view_loanerissue"]),
                ("orders", "repairorder", ["view_repairorder"]),
            ],
        )

    for role in ("admin", "storekeeper"):
        add_perms(
            role,
            [
                ("loaners", "loaneritem", ["add_loaneritem", "change_loaneritem"]),
                ("loaners", "loanerissue", ["add_loanerissue", "change_loanerissue"]),
                (
                    "loaners",
                    "loanerrepair",
                    [
                        "view_loanerrepair",
                        "add_loanerrepair",
                        "change_loanerrepair",
                        "delete_loanerrepair",
                    ],
                ),
                (
                    "loaners",
                    "loanerrepairpart",
                    [
                        "view_loanerrepairpart",
                        "add_loanerrepairpart",
                        "change_loanerrepairpart",
                        "delete_loanerrepairpart",
                    ],
                ),
                (
                    "loaners",
                    "loanerrepairwork",
                    [
                        "view_loanerrepairwork",
                        "add_loanerrepairwork",
                        "change_loanerrepairwork",
                        "delete_loanerrepairwork",
                    ],
                ),
                ("orders", "worktype", ["view_worktype"]),
                ("warehouse", "stocklot", ["view_stocklot", "view_cost"]),
                ("warehouse", "stockmovement", ["add_stockmovement", "change_stockmovement"]),
            ],
        )

    for role in ("admin", "receptionist"):
        add_perms(
            role,
            [
                ("orders", "repairorder", ["add_repairorder", "change_repairorder"]),
                ("orders", "orderwork", ["add_orderwork", "change_orderwork", "view_orderwork"]),
                ("loaners", "loanerissue", ["add_loanerissue", "change_loanerissue"]),
                ("warehouse", "stocklot", ["view_stocklot"]),
                ("warehouse", "stockmovement", ["add_stockmovement", "change_stockmovement"]),
            ],
        )


def _due(days: int = 7):
    return timezone.localdate() + timedelta(days=days)


@pytest.mark.django_db
def test_loaner_items_list_and_create(api: APIClient) -> None:
    _grant_loaner_api_perms()
    storekeeper = make_storekeeper()
    part = PartFactory()

    create = api.post(
        "/api/v1/loaner-items/",
        {
            "part_id": part.pk,
            "inventory_no": "LF-API-001",
            "exchange_price": "5000.00",
            "acquired_cost": "2000.00",
            "origin": LoanerOrigin.PURCHASE,
        },
        format="json",
        **_auth(storekeeper),
    )
    assert create.status_code == 201, create.data
    assert create.data["inventory_no"] == "LF-API-001"
    assert create.data["state"] == LoanerItemState.IN_FUND
    assert create.data["acquired_cost"] == "2000.00"
    assert create.data["barcode"].startswith("3")

    listing = api.get("/api/v1/loaner-items/", **_auth(storekeeper))
    assert listing.status_code == 200
    assert listing.data["count"] >= 1


@pytest.mark.django_db
def test_loaner_items_cost_hidden_without_view_cost(api: APIClient) -> None:
    _grant_loaner_api_perms()
    receptionist = make_receptionist()
    item = LoanerItemFactory(acquired_cost=Decimal("1500.00"), invested_cost=Decimal("100.00"))

    response = api.get(f"/api/v1/loaner-items/{item.pk}/", **_auth(receptionist))
    assert response.status_code == 200
    assert response.data["acquired_cost"] is None
    assert response.data["invested_cost"] is None


@pytest.mark.django_db
def test_technician_cannot_view_loaner_fund(api: APIClient) -> None:
    _grant_loaner_api_perms()
    tech = make_technician()
    LoanerItemFactory()

    response = api.get("/api/v1/loaner-items/", **_auth(tech))
    assert response.status_code == 403


@pytest.mark.django_db
def test_loaner_repair_api_create_post_flow(api: APIClient) -> None:
    _grant_loaner_api_perms()
    storekeeper = make_storekeeper()
    warehouse = service_main_warehouse()
    item = LoanerItemFactory(invested_cost=Decimal("0.00"))
    lot = StockLotFactory(unit_cost=Decimal("75.00"))
    stock_service.receive(
        lot=lot,
        warehouse=warehouse,
        quantity="4",
        kind=MovementKind.PURCHASE_IN,
        document_ref="seed",
        user=storekeeper,
    )
    work_type = WorkTypeFactory(price=Decimal("25.00"))

    create = api.post(
        "/api/v1/loaner-repairs/",
        {"item": item.pk, "note": "восстановление"},
        format="json",
        **_auth(storekeeper),
    )
    assert create.status_code == 201, create.data
    assert create.data["status"] == "draft"
    repair_id = create.data["id"]

    item_resp = api.get(f"/api/v1/loaner-items/{item.pk}/", **_auth(storekeeper))
    assert item_resp.data["state"] == LoanerItemState.REPAIRING

    part = api.post(
        f"/api/v1/loaner-repairs/{repair_id}/parts/",
        {"lot": lot.pk, "quantity": "1"},
        format="json",
        **_auth(storekeeper),
    )
    assert part.status_code == 201, part.data

    def submit():
        return api.post(
            f"/api/v1/loaner-repairs/{repair_id}/works/",
            {"work_type": work_type.pk},
            format="json",
            HTTP_IDEMPOTENCY_KEY="repeat-work",
            **_auth(storekeeper),
        )

    work = submit()
    assert submit().data == work.data
    assert work.status_code == 201, work.data

    posted = api.post(
        f"/api/v1/loaner-repairs/{repair_id}/post/",
        {},
        format="json",
        **_auth(storekeeper),
    )
    assert posted.status_code == 200, posted.data
    assert posted.data["status"] == "posted"
    assert posted.data["cost_total"] == "100.00"

    item.refresh_from_db()
    assert item.state == LoanerItemState.IN_FUND
    assert item.invested_cost == Decimal("100.00")


@pytest.mark.django_db
def test_legacy_send_return_repair_endpoints_removed(api: APIClient) -> None:
    _grant_loaner_api_perms()
    storekeeper = make_storekeeper()
    item = LoanerItemFactory()

    send = api.post(
        f"/api/v1/loaner-items/{item.pk}/send-to-repair/",
        {},
        format="json",
        **_auth(storekeeper),
    )
    assert send.status_code == 404

    back = api.post(
        f"/api/v1/loaner-items/{item.pk}/return-from-repair/",
        {"invested_cost": "350.00"},
        format="json",
        **_auth(storekeeper),
    )
    assert back.status_code == 404


@pytest.mark.django_db
def test_write_off_item(api: APIClient) -> None:
    _grant_loaner_api_perms()
    storekeeper = make_storekeeper()
    item = LoanerItemFactory()

    response = api.post(
        f"/api/v1/loaner-items/{item.pk}/write-off/",
        {"reason": "Не подлежит восстановлению"},
        format="json",
        **_auth(storekeeper),
    )
    assert response.status_code == 200, response.data
    assert response.data["state"] == LoanerItemState.WRITTEN_OFF


@pytest.mark.django_db
def test_write_off_at_client_rejected(api: APIClient) -> None:
    _grant_loaner_api_perms()
    storekeeper = make_storekeeper()
    receptionist = make_receptionist()
    item = LoanerItemFactory()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    issues_service.issue(
        order=order,
        item=item,
        deposit_amount="0.00",
        due_date=_due(),
        user=receptionist,
    )

    response = api.post(
        f"/api/v1/loaner-items/{item.pk}/write-off/",
        {"reason": "попытка"},
        format="json",
        **_auth(storekeeper),
    )
    assert response.status_code == 400
    assert response.data["code"] == "loaner_cannot_write_off"


@pytest.mark.django_db
def test_order_loaners_issue_and_list(api: APIClient) -> None:
    _grant_loaner_api_perms()
    receptionist = make_receptionist()
    order = RepairOrderFactory(
        status=OrderStatus.IN_REPAIR,
        closed_at=None,
        receptionist=receptionist,
    )
    item = LoanerItemFactory(exchange_price=Decimal("4000.00"))

    create = api.post(
        f"/api/v1/orders/{order.pk}/loaners/",
        {
            "item_id": item.pk,
            "deposit_amount": "1500.00",
            "due_date": _due().isoformat(),
        },
        format="json",
        **_auth(receptionist),
    )
    assert create.status_code == 201, create.data
    assert create.data["resolution"] == LoanerResolution.PENDING
    assert create.data["deposit_amount"] == "1500.00"
    assert create.data["inventory_no"] == item.inventory_no

    listing = api.get(f"/api/v1/orders/{order.pk}/loaners/", **_auth(receptionist))
    assert listing.status_code == 200
    assert listing.data["count"] == 1
    assert listing.data["results"][0]["id"] == create.data["id"]

    item.refresh_from_db()
    assert item.state == LoanerItemState.AT_CLIENT


@pytest.mark.django_db
def test_issue_rejects_item_not_in_fund(api: APIClient) -> None:
    _grant_loaner_api_perms()
    receptionist = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory(state=LoanerItemState.REPAIRING)

    response = api.post(
        f"/api/v1/orders/{order.pk}/loaners/",
        {
            "item_id": item.pk,
            "deposit_amount": "100.00",
            "due_date": _due().isoformat(),
        },
        format="json",
        **_auth(receptionist),
    )
    assert response.status_code == 400
    assert response.data["code"] == "loaner_not_in_fund"


@pytest.mark.django_db
def test_resolve_return_refund(api: APIClient) -> None:
    _grant_loaner_api_perms()
    receptionist = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory()
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="800.00",
        due_date=_due(),
        user=receptionist,
    )

    response = api.post(
        f"/api/v1/loaner-issues/{issue.pk}/return/",
        {
            "condition_on_return": LotCondition.USED,
            "deposit_action": "refund",
        },
        format="json",
        **_auth(receptionist),
    )
    assert response.status_code == 200, response.data
    assert response.data["resolution"] == LoanerResolution.RETURNED
    assert response.data["item"]["state"] == LoanerItemState.IN_FUND


@pytest.mark.django_db
def test_resolve_return_apply_returns_money_block(api: APIClient) -> None:
    _grant_loaner_api_perms()
    receptionist = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    work_type = WorkTypeFactory(price=Decimal("2000.00"))
    works_service.add_work(
        order=order,
        work_type=work_type,
        user=receptionist,
        quantity="1",
    )
    item = LoanerItemFactory()
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="500.00",
        due_date=_due(),
        user=receptionist,
    )

    response = api.post(
        f"/api/v1/loaner-issues/{issue.pk}/return/",
        {
            "condition_on_return": LotCondition.USED,
            "deposit_action": "apply",
        },
        format="json",
        **_auth(receptionist),
    )
    assert response.status_code == 200, response.data
    assert response.data["resolution"] == LoanerResolution.RETURNED
    assert response.data["deposit_applied"] == "500.00"
    assert "debt" in response.data


@pytest.mark.django_db
def test_resolve_exchange(api: APIClient) -> None:
    _grant_loaner_api_perms()
    receptionist = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory(exchange_price=Decimal("4000.00"))
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="4000.00",
        due_date=_due(),
        user=receptionist,
    )

    response = api.post(
        f"/api/v1/loaner-issues/{issue.pk}/exchange/",
        {},
        format="json",
        **_auth(receptionist),
    )
    assert response.status_code == 200, response.data
    assert response.data["resolution"] == LoanerResolution.EXCHANGED
    assert response.data["loaner_total"] == "4000.00"
    assert response.data["deposit_applied"] == "4000.00"
    assert response.data["lot_id"] is not None

    item.refresh_from_db()
    order.refresh_from_db()
    assert item.state == LoanerItemState.SOLD
    assert order.closure_type == ClosureType.EXCHANGE


@pytest.mark.django_db
def test_resolve_lost(api: APIClient) -> None:
    _grant_loaner_api_perms()
    receptionist = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory()
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="1000.00",
        due_date=_due(),
        user=receptionist,
    )

    response = api.post(
        f"/api/v1/loaner-issues/{issue.pk}/lost/",
        {"comment": "Клиент сообщил об утрате"},
        format="json",
        **_auth(receptionist),
    )
    assert response.status_code == 200, response.data
    assert response.data["resolution"] == LoanerResolution.LOST
    assert response.data["item"]["state"] == LoanerItemState.WRITTEN_OFF


@pytest.mark.django_db
def test_issue_already_resolved(api: APIClient) -> None:
    _grant_loaner_api_perms()
    receptionist = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory()
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="0.00",
        due_date=_due(),
        user=receptionist,
    )
    issues_service.resolve_lost(issue=issue, comment="утрата", user=receptionist)

    response = api.post(
        f"/api/v1/loaner-issues/{issue.pk}/return/",
        {
            "condition_on_return": LotCondition.USED,
            "deposit_action": "refund",
        },
        format="json",
        **_auth(receptionist),
    )
    assert response.status_code == 400
    assert response.data["code"] == "issue_already_resolved"


@pytest.mark.django_db
def test_transition_blocked_by_pending_loaner(api: APIClient) -> None:
    _grant_loaner_api_perms()
    receptionist = make_receptionist()
    order = RepairOrderFactory(
        status=OrderStatus.READY,
        closed_at=None,
        receptionist=receptionist,
    )
    item = LoanerItemFactory()
    issues_service.issue(
        order=order,
        item=item,
        deposit_amount="0.00",
        due_date=_due(),
        user=receptionist,
    )

    response = api.post(
        f"/api/v1/orders/{order.pk}/transition/",
        {"to_status": OrderStatus.ISSUED},
        format="json",
        **_auth(receptionist),
    )
    assert response.status_code == 400
    assert response.data["code"] == "loaner_issue_pending"


@pytest.mark.django_db
def test_order_detail_loaner_total_after_exchange(api: APIClient) -> None:
    _grant_loaner_api_perms()
    receptionist = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory(exchange_price=Decimal("2500.00"))
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="0.00",
        due_date=_due(),
        user=receptionist,
    )
    issues_service.resolve_exchange(issue=issue, user=receptionist)

    detail = api.get(f"/api/v1/orders/{order.pk}/", **_auth(receptionist))
    assert detail.status_code == 200
    assert detail.data["loaner_total"] == "2500.00"
    assert detail.data["total"] == "2500.00"


@pytest.mark.django_db
def test_loaners_on_hand_report(api: APIClient) -> None:
    _grant_loaner_api_perms()
    receptionist = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory()
    issues_service.issue(
        order=order,
        item=item,
        deposit_amount="1200.00",
        due_date=_due(-1),
        user=receptionist,
    )

    response = api.get(
        "/api/v1/reports/loaners-on-hand/?overdue=true",
        **_auth(receptionist),
    )
    assert response.status_code == 200, response.data
    assert response.data["count"] == 1
    assert response.data["deposits_total"] == "1200.00"
    assert response.data["results"][0]["overdue"] is True
    assert response.data["results"][0]["inventory_no"] == item.inventory_no


@pytest.mark.django_db
def test_create_from_own_stock(api: APIClient) -> None:
    _grant_loaner_api_perms()
    storekeeper = make_storekeeper()
    warehouse = service_main_warehouse()
    part = PartFactory()
    lot = StockLotFactory(
        part=part,
        unit_cost=Decimal("900.00"),
        condition=LotCondition.USED,
        source=LotSource.PURCHASE,
    )
    stock_service.receive(
        lot=lot,
        warehouse=warehouse,
        quantity=Decimal("1"),
        kind=MovementKind.PURCHASE_IN,
        document_ref="purchase:test",
        user=storekeeper,
    )

    response = api.post(
        "/api/v1/loaner-items/",
        {
            "part_id": part.pk,
            "inventory_no": "LF-OWN-001",
            "exchange_price": "3000.00",
            "origin": LoanerOrigin.OWN_STOCK,
            "source_lot_id": lot.pk,
            "source_warehouse_id": warehouse.pk,
        },
        format="json",
        **_auth(storekeeper),
    )
    assert response.status_code == 201, response.data
    assert response.data["origin"] == LoanerOrigin.OWN_STOCK
    assert response.data["acquired_cost"] == "900.00"


@pytest.mark.django_db
def test_receptionist_cannot_manage_fund(api: APIClient) -> None:
    _grant_loaner_api_perms()
    receptionist = make_receptionist()
    part = PartFactory()

    response = api.post(
        "/api/v1/loaner-items/",
        {
            "part_id": part.pk,
            "inventory_no": "LF-DENY",
            "exchange_price": "100.00",
            "acquired_cost": "50.00",
            "origin": LoanerOrigin.PURCHASE,
        },
        format="json",
        **_auth(receptionist),
    )
    assert response.status_code == 403
