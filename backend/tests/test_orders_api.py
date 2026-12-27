from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group, Permission
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.orders.models import OrderStatus, RepairOrder
from apps.orders.services import orders as orders_service
from apps.warehouse.models import LotCondition, LotSource, MovementKind
from apps.warehouse.services import stock as stock_service
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    PartFactory,
    WorkTypeFactory,
    make_admin,
    make_receptionist,
    make_storekeeper,
    make_technician,
    service_main_warehouse,
)
from tests.factories.orders import RepairOrderFactory, record_passed_quality


@pytest.fixture
def api() -> APIClient:
    return APIClient()


def _auth(user) -> dict[str, str]:
    access = str(RefreshToken.for_user(user).access_token)
    return {"HTTP_AUTHORIZATION": f"Bearer {access}"}


def _grant_order_api_perms() -> None:
    """Права как в data-миграциях 0003/0004/0005."""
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
                ("orders", "repairorder", ["view_repairorder"]),
                ("orders", "statuschange", ["view_statuschange"]),
                ("orders", "orderwork", ["view_orderwork"]),
                ("orders", "orderpart", ["view_orderpart"]),
                ("warehouse", "stocklot", ["view_stocklot"]),
                ("warehouse", "stockmovement", ["view_stockmovement"]),
            ],
        )

    for role in ("admin", "receptionist"):
        add_perms(
            role,
            [
                ("orders", "repairorder", ["add_repairorder", "change_repairorder"]),
                (
                    "orders",
                    "orderwork",
                    ["add_orderwork", "change_orderwork", "delete_orderwork"],
                ),
                (
                    "orders",
                    "orderpart",
                    ["add_orderpart", "change_orderpart", "delete_orderpart"],
                ),
                ("orders", "statuschange", ["add_statuschange"]),
            ],
        )

    add_perms(
        "technician",
        [
            ("orders", "repairorder", ["change_repairorder"]),
            (
                "orders",
                "orderwork",
                ["add_orderwork", "change_orderwork", "delete_orderwork"],
            ),
            (
                "orders",
                "orderpart",
                ["add_orderpart", "change_orderpart", "delete_orderpart"],
            ),
            ("orders", "statuschange", ["add_statuschange"]),
        ],
    )

    add_perms(
        "storekeeper",
        [
            (
                "orders",
                "orderpart",
                ["add_orderpart", "change_orderpart", "delete_orderpart"],
            ),
            ("warehouse", "stocklot", ["view_cost"]),
            ("warehouse", "stockmovement", ["add_stockmovement", "change_stockmovement"]),
        ],
    )

    add_perms(
        "admin",
        [
            ("orders", "repairorder", ["delete_repairorder"]),
            ("warehouse", "stocklot", ["view_cost"]),
            ("warehouse", "stockmovement", ["add_stockmovement", "change_stockmovement"]),
        ],
    )


@pytest.fixture
def order_perms(db):
    _grant_order_api_perms()


def _receive_lot(
    *,
    part=None,
    quantity: Decimal = Decimal("10"),
    unit_cost: Decimal | str = "50.00",
    sale_price: Decimal | str = "200.00",
    user=None,
):
    wh = service_main_warehouse()
    usr = user or make_storekeeper()
    lot = stock_service.create_lot(
        part=part or PartFactory(sale_price=sale_price),
        condition=LotCondition.NEW,
        unit_cost=unit_cost,
        source=LotSource.PURCHASE,
        source_ref="purchase:api-order",
        sale_price=sale_price,
    )
    stock_service.receive(
        lot=lot,
        warehouse=wh,
        quantity=quantity,
        kind=MovementKind.PURCHASE_IN,
        document_ref="purchase:api-order",
        user=usr,
    )
    return lot


def _create_via_service(**kwargs):
    receptionist = kwargs.pop("receptionist", None) or make_receptionist()
    client = kwargs.pop("client", None) or ClientFactory()
    device = kwargs.pop("device", None) or DeviceFactory(client=client)
    return orders_service.create(
        client=client,
        device=device,
        defect_declared=kwargs.pop("defect_declared", "Не включается"),
        receptionist=receptionist,
        **kwargs,
    )


@pytest.mark.django_db
def test_orders_require_auth(api: APIClient) -> None:
    assert api.get("/api/v1/orders/").status_code == 401


@pytest.mark.django_db
def test_create_order_returns_card(api: APIClient, order_perms) -> None:
    user = make_receptionist(username="rec-create")
    client = ClientFactory()
    device = DeviceFactory(client=client)
    response = api.post(
        "/api/v1/orders/",
        {
            "client": client.pk,
            "device": device.pk,
            "defect_declared": "Греется",
            "completeness": "БП",
        },
        format="json",
        **_auth(user),
    )
    assert response.status_code == 201
    assert response.data["status"] == OrderStatus.ACCEPTED
    assert response.data["number"]
    assert response.data["barcode"].startswith("1")
    found = api.get("/api/v1/orders/", {"search": response.data["barcode"]}, **_auth(user))
    assert found.status_code == 200
    assert [row["id"] for row in found.data["results"]] == [response.data["id"]]
    assert response.data["defect_declared"] == "Греется"
    assert response.data["available_transitions"]
    assert response.data["is_readonly"] is False
    assert response.data["paid"] == "0.00"
    assert response.data["loaner_total"] == "0.00"


@pytest.mark.django_db
def test_create_order_without_defect(api: APIClient, order_perms) -> None:
    user = make_receptionist(username="rec-no-defect")
    client = ClientFactory()
    device = DeviceFactory(client=client)
    response = api.post(
        "/api/v1/orders/",
        {"client": client.pk, "device": device.pk},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 201
    assert response.data["defect_declared"] == ""


@pytest.mark.django_db
def test_bulk_create_orders(api: APIClient, order_perms) -> None:
    user = make_receptionist(username="rec-bulk-create")
    client = ClientFactory()
    device_a = DeviceFactory(client=client)
    device_b = DeviceFactory(client=client)
    response = api.post(
        "/api/v1/orders/",
        {
            "client": client.pk,
            "items": [
                {"device": device_a.pk, "defect_declared": "Не включается"},
                {"device": device_b.pk},
            ],
        },
        format="json",
        **_auth(user),
    )
    assert response.status_code == 201
    assert len(response.data["items"]) == 2
    assert response.data["items"][0]["defect_declared"] == "Не включается"
    assert response.data["items"][1]["defect_declared"] == ""
    assert response.data["items"][0]["number"] != response.data["items"][1]["number"]


@pytest.mark.django_db
def test_bulk_create_duplicate_device(api: APIClient, order_perms) -> None:
    user = make_receptionist(username="rec-bulk-dup")
    client = ClientFactory()
    device = DeviceFactory(client=client)
    response = api.post(
        "/api/v1/orders/",
        {
            "client": client.pk,
            "items": [{"device": device.pk}, {"device": device.pk}],
        },
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "duplicate_device"


@pytest.mark.django_db
def test_create_device_client_mismatch(api: APIClient, order_perms) -> None:
    user = make_receptionist(username="rec-mismatch")
    client = ClientFactory()
    other = ClientFactory()
    device = DeviceFactory(client=other)
    response = api.post(
        "/api/v1/orders/",
        {"client": client.pk, "device": device.pk, "defect_declared": "Сломан"},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "device_client_mismatch"


@pytest.mark.django_db
def test_technician_cannot_create_order(api: APIClient, order_perms) -> None:
    tech = make_technician(username="tech-create")
    client = ClientFactory()
    device = DeviceFactory(client=client)
    response = api.post(
        "/api/v1/orders/",
        {"client": client.pk, "device": device.pk, "defect_declared": "Сломан"},
        format="json",
        **_auth(tech),
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_br40_technician_list_and_retrieve(api: APIClient, order_perms) -> None:
    tech_a = make_technician(username="tech-a")
    tech_b = make_technician(username="tech-b")
    mine = RepairOrderFactory(technician=tech_a)
    other = RepairOrderFactory(technician=tech_b)

    headers = _auth(tech_a)
    listing = api.get("/api/v1/orders/", **headers)
    assert listing.status_code == 200
    ids = {row["id"] for row in listing.data["results"]}
    assert mine.pk in ids
    assert other.pk not in ids

    assert api.get(f"/api/v1/orders/{mine.pk}/", **headers).status_code == 200
    assert api.get(f"/api/v1/orders/{other.pk}/", **headers).status_code == 404


@pytest.mark.django_db
def test_br39_hides_cost_without_view_cost(api: APIClient, order_perms) -> None:
    order = _create_via_service()
    lot = _receive_lot(unit_cost="40.00")
    receptionist = make_receptionist(username="rec-cost")
    parts_service_add = api.post(
        f"/api/v1/orders/{order.pk}/parts/",
        {"lot": lot.pk, "quantity": "1"},
        format="json",
        **_auth(receptionist),
    )
    assert parts_service_add.status_code == 201
    assert parts_service_add.data["unit_cost"] is None

    detail = api.get(f"/api/v1/orders/{order.pk}/", **_auth(receptionist))
    assert detail.status_code == 200
    assert detail.data["cost_total"] is None
    assert detail.data["margin"] is None
    assert detail.data["parts"][0]["unit_cost"] is None

    admin = make_admin(username="adm-cost")
    admin_detail = api.get(f"/api/v1/orders/{order.pk}/", **_auth(admin))
    assert admin_detail.data["cost_total"] == "40.00"
    assert admin_detail.data["parts"][0]["unit_cost"] == "40.00"


@pytest.mark.django_db
def test_transition_invalid(api: APIClient, order_perms) -> None:
    order = _create_via_service()
    user = make_receptionist(username="rec-tr")
    response = api.post(
        f"/api/v1/orders/{order.pk}/transition/",
        {"to_status": OrderStatus.READY},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "invalid_transition"


@pytest.mark.django_db
def test_transition_ok_and_history(api: APIClient, order_perms) -> None:
    order = _create_via_service()
    user = make_receptionist(username="rec-tr-ok")
    response = api.post(
        f"/api/v1/orders/{order.pk}/transition/",
        {"to_status": OrderStatus.DIAGNOSTICS, "comment": "На диагностику"},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 200
    assert response.data["status"] == OrderStatus.DIAGNOSTICS
    assert response.data["status_change"]["to_status"] == OrderStatus.DIAGNOSTICS
    assert response.data["status_change"]["comment"] == "На диагностику"

    history = api.get(f"/api/v1/orders/{order.pk}/history/", **_auth(user))
    assert history.status_code == 200
    assert history.data["count"] >= 2
    assert history.data["results"][-1]["to_status"] == OrderStatus.DIAGNOSTICS


@pytest.mark.django_db
def test_br20_closed_order_reject_patch_and_works(api: APIClient, order_perms) -> None:
    order = _create_via_service()
    user = make_receptionist(username="rec-closed")
    # Доводим до issued через сервис.
    path = [
        OrderStatus.DIAGNOSTICS,
        OrderStatus.APPROVAL,
        OrderStatus.IN_REPAIR,
        OrderStatus.QUALITY_CHECK,
    ]
    for to_status in path:
        orders_service.transition(order=order, to_status=to_status, user=user)
    record_passed_quality(order)
    orders_service.transition(order=order, to_status=OrderStatus.READY, user=user)
    orders_service.transition(order=order, to_status=OrderStatus.ISSUED, user=user)

    patch = api.patch(
        f"/api/v1/orders/{order.pk}/",
        {"diagnosis": "Поздно"},
        format="json",
        **_auth(user),
    )
    assert patch.status_code == 400
    assert patch.data["code"] == "order_closed"

    wt = WorkTypeFactory()
    works = api.post(
        f"/api/v1/orders/{order.pk}/works/",
        {"work_type": wt.pk},
        format="json",
        **_auth(user),
    )
    assert works.status_code == 400
    assert works.data["code"] == "order_closed"


@pytest.mark.django_db
def test_works_add_and_delete(api: APIClient, order_perms) -> None:
    order = _create_via_service()
    user = make_receptionist(username="rec-works")
    wt = WorkTypeFactory(price=Decimal("500.00"))
    created = api.post(
        f"/api/v1/orders/{order.pk}/works/",
        {"work_type": wt.pk, "quantity": "2", "discount": "50.00"},
        format="json",
        **_auth(user),
    )
    assert created.status_code == 201
    assert created.data["line_total"] == "950.00"
    work_id = created.data["id"]

    listing = api.get(f"/api/v1/orders/{order.pk}/works/", **_auth(user))
    assert listing.data["count"] == 1

    deleted = api.delete(f"/api/v1/orders/{order.pk}/works/{work_id}/", **_auth(user))
    assert deleted.status_code == 204
    assert api.get(f"/api/v1/orders/{order.pk}/works/", **_auth(user)).data["count"] == 0


@pytest.mark.django_db
def test_parts_add_and_delete_restocks(api: APIClient, order_perms) -> None:
    from apps.warehouse import selectors as stock_selectors

    order = _create_via_service()
    lot = _receive_lot(quantity=Decimal("5"), unit_cost="30.00", sale_price="100.00")
    user = make_receptionist(username="rec-parts")
    created = api.post(
        f"/api/v1/orders/{order.pk}/parts/",
        {"lot": lot.pk, "quantity": "2"},
        format="json",
        **_auth(user),
    )
    assert created.status_code == 201
    assert created.data["line_total"] == "200.00"
    part_id = created.data["id"]
    assert stock_selectors.lot_balance(lot) == Decimal("3")

    deleted = api.delete(f"/api/v1/orders/{order.pk}/parts/{part_id}/", **_auth(user))
    assert deleted.status_code == 204
    assert stock_selectors.lot_balance(lot) == Decimal("5")


@pytest.mark.django_db
def test_assign_technician(api: APIClient, order_perms) -> None:
    order = _create_via_service()
    tech = make_technician(username="tech-assign")
    user = make_receptionist(username="rec-assign")
    response = api.post(
        f"/api/v1/orders/{order.pk}/assign-technician/",
        {"technician": tech.pk},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 200
    assert response.data["technician"] == tech.pk
    assert response.data["technician_name"] == tech.full_name


@pytest.mark.django_db
def test_list_technicians_for_receptionist(api: APIClient, order_perms) -> None:
    """Приёмщик не видит /users/, но получает список мастеров для назначения."""
    tech = make_technician(username="tech-list", full_name="Мастер Список")
    inactive = make_technician(username="tech-off", full_name="Выключен")
    inactive.is_active = False
    inactive.save(update_fields=["is_active"])
    make_receptionist(username="rec-other")

    receptionist = make_receptionist(username="rec-tech-list")
    headers = _auth(receptionist)

    denied = api.get("/api/v1/users/", **headers)
    assert denied.status_code == 403

    response = api.get("/api/v1/orders/technicians/", **headers)
    assert response.status_code == 200
    ids = {row["id"] for row in response.data}
    assert tech.pk in ids
    assert inactive.pk not in ids
    assert all("username" in row and "full_name" in row for row in response.data)


@pytest.mark.django_db
def test_patch_diagnosis(api: APIClient, order_perms) -> None:
    order = _create_via_service()
    user = make_receptionist(username="rec-patch")
    response = api.patch(
        f"/api/v1/orders/{order.pk}/",
        {"diagnosis": "Нужна замена платы", "discount": "100.00"},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 200
    assert response.data["diagnosis"] == "Нужна замена платы"
    assert response.data["discount"] == "100.00"


@pytest.mark.django_db
def test_board_groups_by_status(api: APIClient, order_perms) -> None:
    tech = make_technician(username="tech-board")
    RepairOrderFactory(technician=tech, status=OrderStatus.ACCEPTED)
    RepairOrderFactory(
        technician=tech,
        status=OrderStatus.IN_REPAIR,
        promised_at=timezone.now() - timedelta(days=1),
    )
    user = make_admin(username="adm-board")
    response = api.get("/api/v1/orders/board/", **_auth(user))
    assert response.status_code == 200
    columns = {col["status"]: col for col in response.data["columns"]}
    assert len(columns[OrderStatus.ACCEPTED]["orders"]) >= 1
    assert len(columns[OrderStatus.IN_REPAIR]["orders"]) >= 1
    overdue = columns[OrderStatus.IN_REPAIR]["orders"]
    assert any(row["is_overdue"] for row in overdue)


@pytest.mark.django_db
def test_status_group_open_filters_list_and_board(api: APIClient, order_perms) -> None:
    """status_group=open исключает issued/declined/irreparable, как dashboard."""
    open_order = RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    ready = RepairOrderFactory(status=OrderStatus.READY)
    issued = RepairOrderFactory(status=OrderStatus.ISSUED)
    declined = RepairOrderFactory(status=OrderStatus.DECLINED)
    irreparable = RepairOrderFactory(status=OrderStatus.IRREPARABLE)

    user = make_admin(username="adm-open")
    headers = _auth(user)

    listing = api.get("/api/v1/orders/?status_group=open&page_size=100", **headers)
    assert listing.status_code == 200
    ids = {row["id"] for row in listing.data["results"]}
    assert open_order.pk in ids
    assert ready.pk in ids
    assert issued.pk not in ids
    assert declined.pk not in ids
    assert irreparable.pk not in ids

    board = api.get("/api/v1/orders/board/?status_group=open", **headers)
    assert board.status_code == 200
    board_ids = {order["id"] for column in board.data["columns"] for order in column["orders"]}
    assert open_order.pk in board_ids
    assert ready.pk in board_ids
    assert issued.pk not in board_ids
    assert declined.pk not in board_ids
    assert irreparable.pk not in board_ids


@pytest.mark.django_db
def test_br40_status_group_open_board_for_technician(api: APIClient, order_perms) -> None:
    tech_a = make_technician(username="tech-open-a")
    tech_b = make_technician(username="tech-open-b")
    mine = RepairOrderFactory(technician=tech_a, status=OrderStatus.DIAGNOSTICS)
    other = RepairOrderFactory(technician=tech_b, status=OrderStatus.DIAGNOSTICS)
    RepairOrderFactory(technician=tech_a, status=OrderStatus.ISSUED)

    response = api.get("/api/v1/orders/board/?status_group=open", **_auth(tech_a))
    assert response.status_code == 200
    ids = {order["id"] for column in response.data["columns"] for order in column["orders"]}
    assert mine.pk in ids
    assert other.pk not in ids


@pytest.mark.django_db
def test_list_filters_overdue_and_search(api: APIClient, order_perms) -> None:
    client = ClientFactory(name="Иванов Пётр", phone="+79990001122")
    device = DeviceFactory(client=client, serial_number="SN-XYZ-99")
    overdue = RepairOrderFactory(
        client=client,
        device=device,
        promised_at=timezone.now() - timedelta(hours=2),
        status=OrderStatus.DIAGNOSTICS,
    )
    RepairOrderFactory(
        promised_at=timezone.now() + timedelta(days=3),
        status=OrderStatus.ACCEPTED,
    )
    user = make_admin(username="adm-list")
    headers = _auth(user)

    overdue_list = api.get("/api/v1/orders/?overdue=true", **headers)
    assert overdue_list.status_code == 200
    assert overdue.pk in {row["id"] for row in overdue_list.data["results"]}

    search = api.get("/api/v1/orders/?search=SN-XYZ-99", **headers)
    assert search.status_code == 200
    assert search.data["count"] >= 1
    assert search.data["results"][0]["id"] == overdue.pk


@pytest.mark.django_db
def test_list_includes_paid_and_debt(api: APIClient, order_perms) -> None:
    """Список отдаёт paid/debt для окна выдачи (BR-19), без N+1 пересчёта на клиенте."""
    from apps.finance.models import PaymentKind, PaymentMethod
    from apps.finance.services import payments as payments_service
    from apps.orders.services import works as works_service

    user = make_receptionist(username="rec-list-debt")
    order = RepairOrderFactory(status=OrderStatus.READY, receptionist=user)
    wt = WorkTypeFactory(price=Decimal("1000.00"))
    works_service.add_work(
        order=order,
        work_type=wt,
        user=user,
        quantity=Decimal("1"),
        price=Decimal("1000.00"),
        discount=Decimal("0.00"),
    )
    payments_service.pay_order(
        order=order,
        amount=Decimal("400.00"),
        method=PaymentMethod.CASH,
        kind=PaymentKind.ADVANCE,
        user=user,
        comment="Аванс",
    )

    response = api.get(f"/api/v1/orders/?status=ready&search={order.number}", **_auth(user))
    assert response.status_code == 200
    row = next(item for item in response.data["results"] if item["id"] == order.pk)
    assert row["total"] == "1000.00"
    assert row["paid"] == "400.00"
    assert row["debt"] == "600.00"


@pytest.mark.django_db
def test_work_types_still_available(api: APIClient, order_perms) -> None:
    """WorkType API слоя 03 не сломан."""
    from django.contrib.auth.models import Permission

    wt = WorkTypeFactory()
    user = make_receptionist(username="rec-wt")
    # view_worktype из catalog perms
    group = Group.objects.get(name="receptionist")
    perm = Permission.objects.get(codename="view_worktype", content_type__app_label="orders")
    group.permissions.add(perm)
    response = api.get("/api/v1/work-types/", **_auth(user))
    assert response.status_code == 200
    assert any(row["id"] == wt.pk for row in response.data["results"])


@pytest.mark.django_db
def test_open_warranty_return_api(api: APIClient, order_perms) -> None:
    from apps.orders.models import ClosureType

    user = make_receptionist(username="rec-warranty")
    source = RepairOrderFactory(
        status=OrderStatus.ISSUED,
        closed_at=timezone.now() - timedelta(days=3),
        closure_type=ClosureType.REPAIR,
        warranty_days=30,
        receptionist=user,
    )
    response = api.post(
        f"/api/v1/orders/{source.pk}/open-warranty-return/",
        {"defect_declared": "Снова греется", "comment": "Гарантия"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="warranty-retry",
        **_auth(user),
    )
    assert response.status_code == 201
    replay = api.post(
        f"/api/v1/orders/{source.pk}/open-warranty-return/",
        {"defect_declared": "Снова греется", "comment": "Гарантия"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="warranty-retry",
        **_auth(user),
    )
    assert replay.status_code == 201 and replay.data["id"] == response.data["id"]
    assert response.data["status"] == OrderStatus.ACCEPTED
    assert response.data["warranty_of"] == source.pk
    assert response.data["warranty_of_number"] == source.number
    assert response.data["id"] != source.pk

    source.refresh_from_db()
    assert source.status == OrderStatus.ISSUED
    assert source.closed_at is not None

    detail = api.get(f"/api/v1/orders/{source.pk}/", **_auth(user))
    assert detail.status_code == 200
    assert detail.data["warranty_children_count"] == 1


@pytest.mark.django_db
def test_open_warranty_return_api_expired(api: APIClient, order_perms) -> None:
    from apps.orders.models import ClosureType

    user = make_receptionist(username="rec-warranty-exp")
    source = RepairOrderFactory(
        status=OrderStatus.ISSUED,
        closed_at=timezone.now() - timedelta(days=60),
        closure_type=ClosureType.REPAIR,
        warranty_days=14,
    )
    response = api.post(
        f"/api/v1/orders/{source.pk}/open-warranty-return/",
        {"defect_declared": "Поздно"},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "warranty_expired"


@pytest.mark.django_db
def test_works_bulk_items(api: APIClient, order_perms) -> None:
    order = _create_via_service()
    user = make_receptionist(username="rec-works-bulk")
    wt1 = WorkTypeFactory(price=Decimal("100.00"))
    wt2 = WorkTypeFactory(price=Decimal("250.00"))
    response = api.post(
        f"/api/v1/orders/{order.pk}/works/",
        {
            "items": [
                {"work_type": wt1.pk, "quantity": "1"},
                {"work_type": wt2.pk, "quantity": "2", "discount": "50.00"},
            ]
        },
        format="json",
        **_auth(user),
    )
    assert response.status_code == 201
    assert len(response.data["items"]) == 2
    assert response.data["order"]["works_total"] == "550.00"


@pytest.mark.django_db
def test_parts_bulk_items_atomic_rollback(api: APIClient, order_perms) -> None:
    from apps.warehouse import selectors as stock_selectors

    order = _create_via_service()
    lot_ok = _receive_lot(quantity=Decimal("5"), sale_price="100.00")
    lot_short = _receive_lot(quantity=Decimal("1"), sale_price="50.00")
    user = make_receptionist(username="rec-parts-bulk")
    response = api.post(
        f"/api/v1/orders/{order.pk}/parts/",
        {
            "items": [
                {"lot": lot_ok.pk, "quantity": "2"},
                {"lot": lot_short.pk, "quantity": "2"},
            ]
        },
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "insufficient_stock"
    assert order.parts.count() == 0
    assert stock_selectors.lot_balance(lot_ok) == Decimal("5")
    assert stock_selectors.lot_balance(lot_short) == Decimal("1")


@pytest.mark.django_db
def test_bulk_transition_ready_to_issued(api: APIClient, order_perms) -> None:
    user = make_receptionist(username="rec-bulk-issue")
    a = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    b = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)

    def submit():
        return api.post(
            "/api/v1/orders/bulk-transition/",
            {"order_ids": [a.pk, b.pk], "to_status": OrderStatus.ISSUED, "comment": "Выдача"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="repeat-issue",
            **_auth(user),
        )

    response = submit()
    assert submit().data == response.data
    assert response.status_code == 200
    assert set(response.data["succeeded"]) == {a.pk, b.pk}
    assert response.data["failed"] == []
    a.refresh_from_db()
    b.refresh_from_db()
    assert a.status == OrderStatus.ISSUED
    assert b.status == OrderStatus.ISSUED


@pytest.mark.django_db
def test_bulk_transition_partial_loaner_and_br40(api: APIClient, order_perms) -> None:
    from apps.loaners.services import issues as issues_service
    from tests.factories.loaners import LoanerItemFactory

    receptionist = make_receptionist(username="rec-bulk-partial")
    tech = make_technician(username="tech-bulk-br40")
    ok_order = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    blocked = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    invisible = RepairOrderFactory(status=OrderStatus.READY, closed_at=None, technician=None)

    item = LoanerItemFactory()
    issues_service.issue(
        order=blocked,
        item=item,
        deposit_amount="0.00",
        due_date=(timezone.now() + timedelta(days=2)).date(),
        user=receptionist,
    )

    partial = api.post(
        "/api/v1/orders/bulk-transition/",
        {"order_ids": [ok_order.pk, blocked.pk], "to_status": OrderStatus.ISSUED},
        format="json",
        **_auth(receptionist),
    )
    assert partial.status_code == 200
    assert partial.data["succeeded"] == [ok_order.pk]
    assert partial.data["failed"][0]["id"] == blocked.pk
    assert partial.data["failed"][0]["code"] == "loaner_issue_pending"

    # Мастер не видит чужой заказ — id уходит в failed (BR-40).
    tech_resp = api.post(
        "/api/v1/orders/bulk-transition/",
        {"order_ids": [invisible.pk], "to_status": OrderStatus.ISSUED},
        format="json",
        **_auth(tech),
    )
    assert tech_resp.status_code == 200
    assert tech_resp.data["succeeded"] == []
    assert tech_resp.data["failed"][0]["id"] == invisible.pk
    assert tech_resp.data["failed"][0]["code"] == "not_found"
    assert tech_resp.data["failed"][0]["rule"] == "BR-40"


@pytest.mark.django_db
def test_br18_order_issue_list_includes_exchange_price(api: APIClient, order_perms) -> None:
    from apps.loaners.models import LoanerResolution
    from tests.factories.loaners import LoanerIssueFactory, LoanerItemFactory

    user = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.READY)
    LoanerIssueFactory(
        order=order,
        item=LoanerItemFactory(exchange_price="100.00"),
        deposit_amount="0.00",
        resolution=LoanerResolution.EXCHANGED,
    )
    members = _auth(user)
    response = api.get("/api/v1/orders/", {"status": "ready"}, **members)
    assert response.status_code == 200
    row = next(item for item in response.data["results"] if item["id"] == order.pk)
    detail = api.get(f"/api/v1/orders/{order.pk}/", **members)
    assert detail.status_code == 200
    assert row["total"] == detail.data["total"] == "100.00"
    assert row["debt"] == detail.data["debt"] == "100.00"


@pytest.mark.django_db
def test_dashboard_filters_match_list_and_board(api: APIClient, order_perms) -> None:
    headers = _auth(make_admin(username="adm-queue"))
    urgent = RepairOrderFactory(urgency="urgent")
    debt = RepairOrderFactory(status=OrderStatus.ISSUED, issued_with_debt=True)
    RepairOrderFactory(status=OrderStatus.ISSUED)
    for filters, expected in [
        ("urgency=urgent&status_group=open", urgent.pk),
        ("issued_with_debt=true", debt.pk),
    ]:
        listing = api.get(f"/api/v1/orders/?{filters}", **headers)
        board = api.get(f"/api/v1/orders/board/?{filters}", **headers)
        assert [row["id"] for row in listing.data["results"]] == [expected]
        assert [o["id"] for c in board.data["columns"] for o in c["orders"]] == [expected]


@pytest.mark.django_db
def test_outdated_confirmation_blocks_only_the_changed_order(api, order_perms):
    user = make_admin()
    a = RepairOrderFactory(status=OrderStatus.READY)
    b = RepairOrderFactory(status=OrderStatus.READY)

    def confirmation(order):
        return {"client": order.client_id, "status": "ready", "debt": "0.00", "total": "0.00"}

    url = f"/api/v1/orders/{a.pk}/"
    stale = {**confirmation(a), "debt": "15.00"}
    response = api.post(
        url + "transition/",
        {"to_status": "issued", "expected": stale, "issued_with_debt": True, "comment": "В долг"},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 409 and response.data["code"] == "order_confirmation_stale"
    bulk = {"order_ids": [a.pk, b.pk], "to_status": "issued", "expected": {str(a.pk): stale}}
    path = "/api/v1/orders/bulk-transition/"
    assert api.post(path, bulk, format="json", **_auth(user)).status_code == 400
    bulk["expected"][str(b.pk)] = confirmation(b)
    result = api.post(path, bulk, format="json", **_auth(user))
    assert result.data["succeeded"] == [b.pk]
    assert result.data["failed"][0]["code"] == "order_confirmation_stale"
    a.refresh_from_db()
    assert a.status == OrderStatus.READY and not a.status_changes.exists()


@pytest.mark.django_db
def test_order_detail_uses_one_money_snapshot(api, order_perms, monkeypatch):
    from apps.orders import selectors

    user = make_admin()
    order = RepairOrderFactory(status=OrderStatus.READY)
    original = selectors.order_totals
    calls = []

    def count(*, order):
        calls.append(order.pk)
        return original(order=order)

    monkeypatch.setattr(selectors, "order_totals", count)
    response = api.get(f"/api/v1/orders/{order.pk}/", **_auth(user))
    assert response.status_code == 200
    assert calls == [order.pk]


@pytest.mark.django_db
def test_order_list_and_board_load_only_required_fields(django_assert_num_queries):
    from apps.orders import selectors
    from apps.orders.serializers import RepairOrderListSerializer

    user = make_admin()
    technician = make_technician()
    first = RepairOrderFactory(technician=technician)
    last = RepairOrderFactory(accepted_at=first.accepted_at, technician=None)
    rows = selectors.orders_for_list(selectors.orders_visible_to(user=user))
    board = selectors.orders_for_board(user=user)
    with django_assert_num_queries(1):
        data = RepairOrderListSerializer(rows, many=True).data
        assert [row["id"] for row in data] == [last.pk, first.pk]
        assert data[1]["technician_name"] == technician.full_name
        assert all("diagnosis" in order.get_deferred_fields() for order in rows)
    with django_assert_num_queries(1):
        for order in board:
            assert "diagnosis" in order.get_deferred_fields()
            assert order.client.name
            if order.technician_id:
                assert order.technician.full_name == technician.full_name


@pytest.mark.django_db
def test_intake_correction_preserves_diagnosis_and_rejects_closed(api, order_perms):
    client = ClientFactory()
    device = DeviceFactory(client=client)
    api.force_authenticate(make_receptionist())
    payload = {
        "client": client.pk,
        "device": device.pk,
        "defect_declared": "Шум",
        "diagnosis": "Проверка",
    }
    created = api.post("/api/v1/orders/", payload, format="json")
    assert created.status_code == 201
    url = f"/api/v1/orders/{created.data['id']}/"
    changes = {"defect_declared": "  Сильный шум  ", "appearance": "Скол"}
    result = api.patch(url, changes, format="json")
    assert result.status_code == 200, result.data
    assert result.data["defect_declared"] == "Сильный шум"
    assert result.data["diagnosis"] == "Проверка"
    from apps.orders.models import RepairOrder

    RepairOrder.objects.filter(pk=result.data["id"]).update(closed_at=timezone.now())
    assert api.patch(url, changes, format="json").data["code"] == "order_closed"
    device.is_active = False
    device.save(update_fields=["is_active"])
    assert api.post("/api/v1/orders/", payload, format="json").status_code >= 400


@pytest.mark.django_db
def test_admin_as_technician_and_individual_intake_terms(api: APIClient, order_perms) -> None:
    admin = make_admin(username="owner")
    other = make_technician(username="other")
    client = ClientFactory()
    devices = [DeviceFactory(client=client) for _ in range(3)]
    headers = _auth(admin)
    choices = api.get("/api/v1/orders/technicians/", **headers)
    assert admin.pk in {row["id"] for row in choices.data}
    deadline = timezone.now() + timedelta(days=2)
    later = deadline + timedelta(days=1)
    response = api.post(
        "/api/v1/orders/",
        {
            "client": client.pk,
            "technician": admin.pk,
            "promised_at": deadline.isoformat(),
            "estimate": "135.50",
            "items": [
                {"device": devices[0].pk},
                {
                    "device": devices[1].pk,
                    "technician": other.pk,
                    "estimate": "0.00",
                    "promised_at": later.isoformat(),
                },
                {
                    "device": devices[2].pk,
                    "technician": None,
                    "estimate": None,
                    "promised_at": None,
                },
            ],
        },
        format="json",
        **headers,
    )
    assert response.status_code == 201, response.data
    orders = list(RepairOrder.objects.filter(client=client).order_by("pk"))
    assert [row.technician for row in orders] == [admin, other, None]
    assert [row.promised_at for row in orders] == [deadline, later, None]
    assert [row.estimate for row in orders] == [Decimal("135.50"), Decimal("0.00"), None]
    assigned = orders_service.assign_technician(order=orders[2], user=admin, technician=admin)
    assert assigned.technician == admin


@pytest.mark.django_db
def test_invalid_intake_assignee_rolls_back_whole_group(api: APIClient, order_perms) -> None:
    admin = make_admin(username="owner")
    client = ClientFactory()
    first, second = DeviceFactory(client=client), DeviceFactory(client=client)
    inactive = make_technician(username="disabled")
    inactive.is_active = False
    inactive.save(update_fields=["is_active"])
    for invalid in [inactive, make_receptionist(username="desk")]:
        response = api.post(
            "/api/v1/orders/",
            {
                "client": client.pk,
                "items": [
                    {"device": first.pk},
                    {"device": second.pk, "technician": invalid.pk},
                ],
            },
            format="json",
            **_auth(admin),
        )
        assert response.status_code == 400
        assert response.data["code"] == "invalid_technician"
        assert not RepairOrder.objects.filter(client=client).exists()


@pytest.mark.django_db
def test_br40_today_and_priority_before_pagination(api: APIClient, order_perms) -> None:
    from unittest.mock import patch

    tech = make_technician()
    headers = _auth(tech)
    midnight = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    today = midnight.date()
    late = RepairOrderFactory(technician=tech, promised_at=midnight, callback_on=today)
    later = RepairOrderFactory(technician=tech, promised_at=midnight + timedelta(hours=23))
    call = RepairOrderFactory(technician=tech, callback_on=today)
    RepairOrderFactory(technician=tech, promised_at=midnight + timedelta(days=1))
    RepairOrderFactory(technician=tech, promised_at=midnight - timedelta(seconds=1))
    RepairOrderFactory(
        technician=tech, promised_at=midnight, closed_at=midnight, status=OrderStatus.ISSUED
    )
    RepairOrderFactory(promised_at=midnight)
    RepairOrderFactory.create_batch(9, technician=tech)
    with patch("django.utils.timezone.now", return_value=midnight + timedelta(hours=12)):
        url = "/api/v1/orders/"
        page = api.get(url + "?status_group=open&page_size=8", **headers).json()
        assert page["count"] == 14
        assert [row["id"] for row in page["results"]][1:4] == [late.id, call.id, later.id]
        rows = api.get(url + "?focus=today", **headers).json()["results"]
        assert [row["id"] for row in rows] == [late.id, later.id]
        assert rows[0]["is_overdue"] and rows[0]["timing"]["callback_due"]
        board = api.get(url + "board/?focus=today", **headers).json()
        assert [r["id"] for c in board["columns"] for r in c["orders"]] == [late.id, later.id]
