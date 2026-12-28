"""API-тесты кассы и оплат (слой 08, уровень API)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.common.models import RequestReplay
from apps.finance.models import CashDirection, CashKind, CashTransaction, Payment, PaymentMethod
from apps.finance.services import cash as cash_service
from apps.orders.models import OrderStatus, RepairOrder
from apps.orders.services import works as works_service
from tests.factories import (
    WorkTypeFactory,
    make_admin,
    make_receptionist,
    make_storekeeper,
    make_technician,
)
from tests.factories.orders import RepairOrderFactory


@pytest.fixture
def api() -> APIClient:
    return APIClient()


def _auth(user) -> dict[str, str]:
    access = str(RefreshToken.for_user(user).access_token)
    return {"HTTP_AUTHORIZATION": f"Bearer {access}"}


def _grant_finance_api_perms() -> None:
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
            ],
        )

    for role in ("admin", "receptionist"):
        add_perms(
            role,
            [
                ("orders", "repairorder", ["add_repairorder", "change_repairorder"]),
                ("orders", "statuschange", ["add_statuschange"]),
                (
                    "orders",
                    "orderwork",
                    ["add_orderwork", "change_orderwork", "delete_orderwork"],
                ),
            ],
        )

    add_perms(
        "admin",
        [
            ("accounts", "user", ["view_user", "add_user", "change_user"]),
            ("trade", "purchase", ["void_document"]),
        ],
    )

    ct = ContentType.objects.get_for_model(RepairOrder)
    close_perm = Permission.objects.get(content_type=ct, codename="close_order_with_debt")
    Group.objects.get(name="admin").permissions.add(close_perm)


@pytest.fixture
def finance_perms(db):
    _grant_finance_api_perms()


def _order_with_work(*, price: str = "1000.00", status: str = OrderStatus.READY):
    user = make_receptionist(username="rec-pay")
    order = RepairOrderFactory(status=status, closed_at=None)
    works_service.add_work(
        order=order,
        work_type=WorkTypeFactory(price=price),
        user=user,
    )
    return user, order


@pytest.mark.django_db
def test_pay_and_list_payments(api: APIClient, finance_perms) -> None:
    user, order = _order_with_work()
    create = api.post(
        f"/api/v1/orders/{order.pk}/payments/",
        {
            "amount": "400.00",
            "method": "cash",
            "kind": "advance",
            "comment": "Аванс",
        },
        format="json",
        **_auth(user),
    )
    assert create.status_code == 201
    assert create.data["amount"] == "400.00"
    assert create.data["kind"] == "advance"
    assert create.data["comment"] == "Аванс"
    assert create.data["paid"] == "400.00"
    assert create.data["debt"] == "600.00"
    assert create.data["deposit_applied"] == "0.00"
    assert create.data["cash_transaction_id"]
    assert Payment.objects.count() == 1
    assert CashTransaction.objects.count() == 1

    listing = api.get(f"/api/v1/orders/{order.pk}/payments/", **_auth(user))
    assert listing.status_code == 200
    assert listing.data["count"] == 1
    assert listing.data["results"][0]["id"] == create.data["id"]

    detail = api.get(f"/api/v1/orders/{order.pk}/", **_auth(user))
    assert detail.status_code == 200
    assert detail.data["paid"] == "400.00"
    assert detail.data["debt"] == "600.00"
    assert detail.data["deposit_applied"] == "0.00"
    assert detail.data["issued_with_debt"] is False


@pytest.mark.django_db
def test_payment_replay_preserves_one_transaction_and_checks_current_permissions(
    api: APIClient, finance_perms
) -> None:
    user, order = _order_with_work()
    url = f"/api/v1/orders/{order.pk}/payments/"
    payload = {"amount": "100.00", "method": "cash", "kind": "advance"}
    headers = {**_auth(user), "HTTP_IDEMPOTENCY_KEY": "payment-replay-1"}

    first = api.post(url, payload, format="json", **headers)
    assert first.status_code == 201, first.data
    replay = api.post(url, payload, format="json", **headers)
    assert replay.status_code == first.status_code
    assert replay.json() == first.json()

    conflict = api.post(url, {**payload, "amount": "200.00"}, format="json", **headers)
    assert conflict.status_code == 409
    assert conflict.data["code"] == "idempotency_conflict"

    other = make_receptionist()
    assert api.post(url, payload, format="json", **{**headers, **_auth(other)}).status_code == 201
    assert Payment.objects.filter(order=order).count() == 2
    assert CashTransaction.objects.count() == 2

    unrelated = Permission.objects.get(content_type__app_label="warehouse", codename="view_cost")
    user.user_permissions.add(unrelated)
    changed = api.post(url, payload, format="json", **headers)
    assert changed.status_code == 409
    assert changed.data["code"] == "idempotency_access_changed"
    user.groups.clear()
    assert api.post(url, payload, format="json", **headers).status_code == 403
    assert Payment.objects.filter(order=order).count() == 2


@pytest.mark.django_db
def test_rejected_payment_does_not_consume_replay_key(api: APIClient, finance_perms) -> None:
    user, order = _order_with_work()
    url = f"/api/v1/orders/{order.pk}/payments/"
    payload = {"amount": "100.00", "method": "cash", "kind": "advance"}
    auth = _auth(user)
    invalid = api.post(url, payload, format="json", HTTP_IDEMPOTENCY_KEY="bad key", **auth)
    assert invalid.status_code == 400
    assert invalid.data["code"] == "invalid_idempotency_key"

    headers = {**auth, "HTTP_IDEMPOTENCY_KEY": "corrected-payment"}
    rejected = api.post(url, {**payload, "amount": "2000.00"}, format="json", **headers)
    assert rejected.status_code == 400
    assert rejected.data["code"] == "order_overpay"
    assert not RequestReplay.objects.exists()

    assert api.post(url, payload, format="json", **headers).status_code == 201
    assert Payment.objects.filter(order=order).count() == 1


@pytest.mark.django_db
def test_pay_overpay_rejected(api: APIClient, finance_perms) -> None:
    user, order = _order_with_work(price="100.00")
    response = api.post(
        f"/api/v1/orders/{order.pk}/payments/",
        {"amount": "150.00", "method": "cash", "kind": "final"},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "order_overpay"
    assert Payment.objects.count() == 0


@pytest.mark.django_db
def test_pay_invalid_kind(api: APIClient, finance_perms) -> None:
    user, order = _order_with_work()
    response = api.post(
        f"/api/v1/orders/{order.pk}/payments/",
        {"amount": "10.00", "method": "cash", "kind": "refund"},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "invalid_payment_kind"


@pytest.mark.django_db
def test_refund_and_exceeds_paid(api: APIClient, finance_perms) -> None:
    user, order = _order_with_work()
    api.post(
        f"/api/v1/orders/{order.pk}/payments/",
        {"amount": "300.00", "method": "card", "kind": "advance"},
        format="json",
        **_auth(user),
    )
    refund = api.post(
        f"/api/v1/orders/{order.pk}/refund/",
        {"amount": "100.00", "method": "card", "reason": "Частичный возврат"},
        format="json",
        **_auth(user),
    )
    assert refund.status_code == 201
    assert refund.data["kind"] == "refund"
    assert refund.data["comment"] == "Частичный возврат"
    assert refund.data["paid"] == "200.00"
    assert refund.data["debt"] == "800.00"

    excess = api.post(
        f"/api/v1/orders/{order.pk}/refund/",
        {"amount": "500.00", "method": "card"},
        format="json",
        **_auth(user),
    )
    assert excess.status_code == 400
    assert excess.data["code"] == "refund_exceeds_paid"


@pytest.mark.django_db
def test_pay_forbidden_for_technician(api: APIClient, finance_perms) -> None:
    _user, order = _order_with_work()
    tech = make_technician(username="tech-pay")
    order.technician = tech
    order.save(update_fields=["technician"])
    response = api.post(
        f"/api/v1/orders/{order.pk}/payments/",
        {"amount": "10.00", "method": "cash", "kind": "advance"},
        format="json",
        **_auth(tech),
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_issue_with_debt_requires_flag_and_permission(api: APIClient, finance_perms) -> None:
    user, order = _order_with_work(price="500.00")
    # Без оплаты — долг > 0.
    blocked = api.post(
        f"/api/v1/orders/{order.pk}/transition/",
        {"to_status": OrderStatus.ISSUED},
        format="json",
        **_auth(user),
    )
    assert blocked.status_code == 400
    assert blocked.data["code"] == "outstanding_debt"

    no_comment = api.post(
        f"/api/v1/orders/{order.pk}/transition/",
        {"to_status": OrderStatus.ISSUED, "issued_with_debt": True},
        format="json",
        **_auth(user),
    )
    assert no_comment.status_code == 400
    assert no_comment.data["code"] == "validation_error"

    # Приёмщик с флагом, но без права — всё ещё outstanding_debt.
    still = api.post(
        f"/api/v1/orders/{order.pk}/transition/",
        {
            "to_status": OrderStatus.ISSUED,
            "issued_with_debt": True,
            "comment": "Клиент обещал",
        },
        format="json",
        **_auth(user),
    )
    assert still.status_code == 400
    assert still.data["code"] == "outstanding_debt"

    admin = make_admin(username="adm-debt")
    url = f"/api/v1/orders/{order.pk}/"
    detail = api.get(url, **_auth(user)).data
    assert "issued" in detail["navigation"]["blocked"]
    assert not detail["navigation"]["can_issue_with_debt"]
    assert api.get(url, **_auth(admin)).data["navigation"]["can_issue_with_debt"]
    ok = api.post(
        f"/api/v1/orders/{order.pk}/transition/",
        {
            "to_status": OrderStatus.ISSUED,
            "issued_with_debt": True,
            "comment": "Выдача с долгом по решению",
        },
        format="json",
        **_auth(admin),
    )
    assert ok.status_code == 200
    assert ok.data["status"] == OrderStatus.ISSUED
    assert ok.data["issued_with_debt"] is True
    order.refresh_from_db()
    assert order.issued_with_debt is True


@pytest.mark.django_db
def test_cash_journal_filters_and_report(api: APIClient, finance_perms) -> None:
    admin = make_admin(username="adm-cash")
    user, order = _order_with_work()
    api.post(
        f"/api/v1/orders/{order.pk}/payments/",
        {"amount": "250.00", "method": "cash", "kind": "final"},
        format="json",
        **_auth(user),
    )
    deposit = cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.DEPOSIT_IN,
        amount="100.00",
        method=PaymentMethod.CASH,
        document_ref="loaner:1",
        user=admin,
        comment="Залог",
    )

    listing = api.get("/api/v1/cash/?kind=repair_revenue", **_auth(user))
    assert listing.status_code == 200
    assert listing.data["count"] == 1
    assert listing.data["results"][0]["payment_id"] is not None
    assert listing.data["results"][0]["amount"] == "250.00"

    storekeeper = make_storekeeper(username="sk-cash")
    sk_list = api.get("/api/v1/cash/", **_auth(storekeeper))
    assert sk_list.status_code == 200

    report = api.get("/api/v1/reports/cash-shift/", **_auth(admin))
    assert report.status_code == 200
    assert report.data["revenue"] == "250.00"
    assert report.data["revenue_by_kind"]["repair_revenue"] == "250.00"
    assert report.data["deposits_on_hand"] == "100.00"
    assert Decimal(report.data["balance"]) == Decimal("350.00")
    cash_ids = {row["id"] for row in api.get("/api/v1/cash/", **_auth(admin)).data["results"]}
    assert deposit.pk in cash_ids


@pytest.mark.django_db
def test_cash_manual_and_reverse(api: APIClient, finance_perms) -> None:
    admin = make_admin(username="adm-manual")
    receptionist = make_receptionist(username="rec-manual")

    forbidden = api.post(
        "/api/v1/cash/manual/",
        {
            "direction": "in",
            "kind": "other_in",
            "amount": "50.00",
            "method": "cash",
            "comment": "Нашёл в кассе",
        },
        format="json",
        **_auth(receptionist),
    )
    assert forbidden.status_code == 403

    created = api.post(
        "/api/v1/cash/manual/",
        {
            "direction": "in",
            "kind": "other_in",
            "amount": "50.00",
            "method": "cash",
            "comment": "Нашёл в кассе",
        },
        format="json",
        **_auth(admin),
    )
    assert created.status_code == 201
    assert created.data["kind"] == "other_in"
    assert created.data["document_ref"].startswith("manual:")
    txn_id = created.data["id"]

    reverse = api.post(
        f"/api/v1/cash/{txn_id}/reverse/",
        {"reason": "Ошибка"},
        format="json",
        **_auth(admin),
    )
    assert reverse.status_code == 201
    assert reverse.data["reverses_id"] == txn_id
    assert reverse.data["direction"] == "out"

    again = api.post(
        f"/api/v1/cash/{txn_id}/reverse/",
        {"reason": "Ещё раз"},
        format="json",
        **_auth(admin),
    )
    assert again.status_code == 400
    assert again.data["code"] == "cash_already_reversed"
    original = api.get(f"/api/v1/cash/{txn_id}/", **_auth(admin))
    assert original.data["reversed_by_id"] == reverse.data["id"]
    nested = api.post(
        f"/api/v1/cash/{reverse.data['id']}/reverse/", {}, format="json", **_auth(admin)
    )
    assert nested.status_code == 409
    assert cash_service.balance() == 0

    rec_reverse = api.post(
        f"/api/v1/cash/{txn_id}/reverse/",
        {},
        format="json",
        **_auth(receptionist),
    )
    assert rec_reverse.status_code == 403


@pytest.mark.django_db
def test_br47_other_in_out_only_admin_comment_required(api: APIClient, finance_perms) -> None:
    """BR-47: other_in/other_out создаёт только admin; комментарий обязателен."""
    admin = make_admin(username="adm-br47")
    receptionist = make_receptionist(username="rec-br47")

    forbidden = api.post(
        "/api/v1/cash/manual/",
        {
            "direction": "out",
            "kind": "other_out",
            "amount": "20.00",
            "method": "cash",
            "comment": "Хознужды",
        },
        format="json",
        **_auth(receptionist),
    )
    assert forbidden.status_code == 403

    missing_comment = api.post(
        "/api/v1/cash/manual/",
        {
            "direction": "in",
            "kind": "other_in",
            "amount": "10.00",
            "method": "cash",
            "comment": "   ",
        },
        format="json",
        **_auth(admin),
    )
    assert missing_comment.status_code == 400
    assert missing_comment.data["code"] == "validation_error"
    assert "comment" in missing_comment.data.get("fields", {})

    created_in = api.post(
        "/api/v1/cash/manual/",
        {
            "direction": "in",
            "kind": "other_in",
            "amount": "30.00",
            "method": "cash",
            "comment": "Нашёл в кассе",
        },
        format="json",
        **_auth(admin),
    )
    assert created_in.status_code == 201, created_in.data
    assert created_in.data["kind"] == "other_in"

    created_out = api.post(
        "/api/v1/cash/manual/",
        {
            "direction": "out",
            "kind": "other_out",
            "amount": "5.00",
            "method": "cash",
            "comment": "Хознужды",
        },
        format="json",
        **_auth(admin),
    )
    assert created_out.status_code == 201, created_out.data
    assert created_out.data["kind"] == "other_out"

    shift = api.get("/api/v1/reports/cash-shift/", **_auth(admin))
    assert shift.status_code == 200
    assert shift.data["revenue"] == "0.00"
    assert shift.data["other_in"] == "30.00"
    assert Decimal(shift.data["balance"]) == Decimal("25.00")


@pytest.mark.django_db
def test_issue_without_debt_when_paid(api: APIClient, finance_perms) -> None:
    user, order = _order_with_work(price="200.00")
    api.post(
        f"/api/v1/orders/{order.pk}/payments/",
        {"amount": "200.00", "method": "transfer", "kind": "final"},
        format="json",
        **_auth(user),
    )
    # Переводим в issued через сервис после оплаты — долг 0.
    # Сначала заказ уже READY.
    response = api.post(
        f"/api/v1/orders/{order.pk}/transition/",
        {"to_status": OrderStatus.ISSUED},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 200
    assert response.data["issued_with_debt"] is False
    order.refresh_from_db()
    assert order.status == OrderStatus.ISSUED


@pytest.mark.django_db
def test_cash_reversal_keeps_document_managed_transactions_intact(api: APIClient) -> None:
    admin = make_admin()
    original = cash_service.register(
        user=admin,
        direction=CashDirection.OUT,
        kind=CashKind.PURCHASE_EXPENSE,
        amount="25.00",
        method=PaymentMethod.CASH,
        document_ref="purchase:1",
    )

    response = api.post(f"/api/v1/cash/{original.pk}/reverse/", {}, **_auth(admin))

    assert response.status_code == 409
    assert response.data["code"] == "cash_document_managed"
    assert not CashTransaction.objects.filter(reverses=original).exists()


@pytest.mark.django_db
def test_cash_shift_includes_entire_end_date(api: APIClient) -> None:
    from datetime import datetime, time

    admin = make_admin()
    day = timezone.localdate()
    txn = cash_service.register(
        user=admin,
        direction=CashDirection.IN,
        kind=CashKind.REPAIR_REVENUE,
        amount="25.00",
        method=PaymentMethod.CASH,
        document_ref="order:1",
    )
    CashTransaction.objects.filter(pk=txn.pk).update(
        created_at=timezone.make_aware(datetime.combine(day, time(18))),
    )
    url = "/api/v1/reports/cash-shift/"

    response = api.get(url, {"date_from": day, "date_to": day}, **_auth(admin))
    assert response.status_code == 200
    assert response.data["revenue"] == "25.00"
    response = api.get(url, {"date_to": "2026-02-31"}, **_auth(admin))
    assert response.status_code == 400
    assert "date_to" in response.data["fields"]


@pytest.mark.django_db
def test_closed_order_accepts_only_settlement_of_recorded_debt(api, finance_perms):
    user, order = _order_with_work()
    url = f"/api/v1/orders/{order.pk}/"
    headers = _auth(user)
    data = {"amount": "500.00", "method": "cash", "kind": "advance"}
    assert api.post(url + "payments/", data, format="json", **headers).status_code == 201
    closed = api.post(
        url + "transition/",
        {"to_status": "issued", "issued_with_debt": True, "comment": "Остаток позже"},
        format="json",
        **_auth(make_admin()),
    )
    assert closed.status_code == 200
    for path in ("payments/", "refund/"):
        rejected = api.post(url + path, data, format="json", **headers)
        assert rejected.status_code == 409 and rejected.data["code"] == "order_closed"
    data["kind"] = "final"
    settled = api.post(url + "payments/", data, format="json", **headers)
    assert settled.status_code == 201 and settled.data["debt"] == "0.00"
    assert api.post(url + "refund/", data, format="json", **headers).status_code == 409
    assert Payment.objects.count() == CashTransaction.objects.count() == 2
    assert cash_service.balance() == Decimal("1000.00")


@pytest.mark.django_db
def test_historical_cash_shift_includes_only_deposits_held_at_cutoff(
    api, django_assert_num_queries
):
    from datetime import timedelta

    user = make_admin()
    now = timezone.now()
    for day, kind, direction in (
        (3, CashKind.DEPOSIT_IN, CashDirection.IN),
        (2, CashKind.REPAIR_REVENUE, CashDirection.IN),
        (0, CashKind.DEPOSIT_OUT, CashDirection.OUT),
    ):
        txn = cash_service.register(
            user=user,
            direction=direction,
            kind=kind,
            method="card",
            amount="15.20",
            document_ref="journal:1",
        )
        CashTransaction.objects.filter(pk=txn.pk).update(created_at=now - timedelta(days=day))
    end = now - timedelta(days=1)
    with django_assert_num_queries(2):
        report = cash_service.shift_report(
            period=cash_service.CashPeriod(start=now - timedelta(days=2), end=end)
        )
    assert report.deposits_on_hand == report.balance == report.revenue == Decimal("15.20")
    assert report.revenue_by_method["card"] == Decimal("15.20")
    assert cash_service.deposits_on_hand() == 0
    url = "/api/v1/reports/cash-shift/"
    response = api.get(url, {"date_to": timezone.localdate(end)}, **_auth(user))
    assert response.data["deposits_on_hand"] == "15.20"
    assert response.data["balance"] == "30.40"
    assert api.get(url, {"date_from": now, "date_to": end}, **_auth(user)).status_code == 400
