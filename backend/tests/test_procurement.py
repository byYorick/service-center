from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier

import pytest
from django.db import close_old_connections, connection
from django.utils import timezone
from rest_framework.test import APIClient

from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import CashTransaction
from apps.orders.models import OrderStatus
from apps.orders.services import requirements
from apps.trade.models import Purchase, PurchaseRequestItem, PurchaseStatus, SupplierOffer
from apps.trade.services import purchases, supply
from apps.trade.supply_selectors import compare_offers, deficit_rows, with_receipt_totals
from apps.warehouse.models import MovementKind, StockMovement, StockReservation
from tests.factories import (
    PartFactory,
    RepairOrderFactory,
    SupplierFactory,
    make_receptionist,
    make_storekeeper,
)

pytestmark = pytest.mark.django_db
BASE = "/api/v1"


def _planned(*, quantity="3", urgent=False):
    user = make_storekeeper()
    part, supplier = PartFactory(target_stock=Decimal("2")), SupplierFactory()
    order = RepairOrderFactory(
        status=OrderStatus.AWAITING_PARTS,
        urgency="urgent" if urgent else "normal",
    )
    need = requirements.create_requirement(
        order=order, part=part, quantity=quantity, comment="", user=user
    )
    request = supply.create_request(
        supplier=supplier,
        expected_on=timezone.localdate() + timedelta(days=3),
        comment="",
        items=[{"part": part, "requirement": need, "quantity": quantity}],
        user=user,
    )
    return user, part, need, request


def test_partial_receipts_only_post_stock_cash_and_reserve_once():
    user, part, need, request = _planned(urgent=True)
    assert deficit_rows([part])[0]["suggested"] == 5
    request = supply.confirm_request(request)
    row = request.items.get()
    assert row.coverage == 3
    assert deficit_rows([part])[0]["suggested"] == 2
    assert StockMovement.objects.count() == CashTransaction.objects.count() == 0
    draft = supply.create_receipt(
        request=request,
        rows=[{"item": row.pk, "quantity": "2", "unit_cost": "25.50"}],
        user=user,
    )
    assert draft.status == PurchaseStatus.DRAFT
    assert (draft.items.get().reserved_for_order_id, draft.items.get().request_item_id) == (
        need.order_id,
        row.pk,
    )
    assert StockMovement.objects.count() == CashTransaction.objects.count() == 0
    with pytest.raises(BusinessRuleViolation, match="остаток"):
        supply.create_receipt(
            request=request,
            rows=[{"item": row.pk, "quantity": "2", "unit_cost": "25.50"}],
            user=user,
        )
    posted = purchases.post(purchase=draft, user=user)
    assert posted.cash_transaction.amount == Decimal("51.00")
    assert StockMovement.objects.get().quantity == 2
    assert StockReservation.objects.get().reserved == 2
    assert StockReservation.objects.get().lot_id == posted.items.get().lot_id
    plan = deficit_rows([part])[0]
    assert (plan["expected"], plan["demand"], plan["reserved"], plan["suggested"]) == (1, 1, 2, 2)
    assert plan["physical"] == 2 and plan["available"] == 0
    last = supply.create_receipt(
        request=request,
        rows=[{"item": row.pk, "quantity": "1", "unit_cost": "25.50"}],
        user=user,
    )
    purchases.post(purchase=last, user=user)
    assert with_receipt_totals(PurchaseRequestItem.objects.filter(pk=row.pk)).get().received == 3
    assert StockMovement.objects.filter(kind=MovementKind.PURCHASE_IN).count() == 2


def test_failed_expense_rolls_back_receipt_stock_and_reservation(monkeypatch):
    user, _, _, request = _planned()
    supply.confirm_request(request)
    item = request.items.get()
    draft = supply.create_receipt(
        request=request,
        rows=[{"item": item.pk, "quantity": "3", "unit_cost": "25"}],
        user=user,
    )

    def reject_expense(**kwargs):
        raise BusinessRuleViolation("Кассовая операция отклонена", code="cash_rejected", rule="")

    with monkeypatch.context() as patch:
        patch.setattr(purchases.cash_service, "register", reject_expense)
        with pytest.raises(BusinessRuleViolation, match="Кассовая операция отклонена"):
            purchases.post(purchase=draft, user=user)
    draft.refresh_from_db()
    assert draft.status == PurchaseStatus.DRAFT
    assert draft.items.get().lot_id is None
    assert StockMovement.objects.count() == StockReservation.objects.count() == 0
    assert with_receipt_totals(request.items.all()).get().received == 0

    purchases.post(purchase=draft, user=user)
    assert StockMovement.objects.count() == StockReservation.objects.count() == 1
    assert CashTransaction.objects.count() == 1


def test_cancel_expired_and_duplicate_confirmations():
    user, part, need, request = _planned(urgent=True)
    supply.confirm_request(request)
    duplicate = supply.create_request(
        supplier=request.supplier,
        expected_on=request.expected_on,
        items=[{"part": part, "requirement": need, "quantity": "3"}],
        comment="",
        user=user,
    )
    with pytest.raises(BusinessRuleViolation, match="уже покрыта"):
        supply.confirm_request(duplicate)
    request.expected_on = timezone.localdate() - timedelta(days=1)
    request.save(update_fields=["expected_on"])
    report = deficit_rows([part])[0]
    assert report["expected"] == 0 and report["urgent_shortage"] == 3
    supply.confirm_request(duplicate)
    assert deficit_rows([part])[0]["expected"] == 3
    supply.cancel_request(duplicate, "Поставщик отменил отгрузку")
    assert deficit_rows([part])[0]["expected"] == 0
    assert StockMovement.objects.count() == CashTransaction.objects.count() == 0


@pytest.mark.parametrize("status", [OrderStatus.AWAITING_PARTS, OrderStatus.ACCEPTED])
def test_supply_for_normal_order_does_not_hide_urgent_shortage(status):
    user, part, need, plan = _planned()
    need.order.status = status
    need.order.save(update_fields=["status"])
    urgent = RepairOrderFactory(status=OrderStatus.AWAITING_PARTS, urgency="urgent")
    requirements.create_requirement(order=urgent, part=part, quantity="3", comment="", user=user)
    supply.confirm_request(plan)

    report = deficit_rows([part])[0]
    assert (report["expected"], report["repair_shortage"], report["urgent_shortage"]) == (3, 3, 3)
    assert report["suggested"] == 5


def test_late_receipt_after_order_cancel_remains_free():
    user, part, need, request = _planned()
    supply.confirm_request(request)
    need = requirements.cancel_requirement(requirement=need, user=user)
    draft = supply.create_receipt(
        request=request,
        rows=[{"item": request.items.get().pk, "quantity": "3", "unit_cost": "5"}],
        user=user,
    )
    purchases.post(purchase=draft, user=user)
    report = deficit_rows([part])[0]
    assert report["available"] == 3
    assert StockReservation.objects.count() == 0
    assert CashTransaction.objects.get().amount == 15


def test_comparison_respects_pack_multiple_currency_and_unknown_availability():
    _, part, _, request = _planned()
    defaults = {
        "part": part,
        "supplier": request.supplier,
        "unit_price": "3.20",
        "pack_size": "4",
        "minimum_quantity": "5",
        "order_multiple": "6",
        "delivery_cost": "10",
        "observed_at": timezone.now() - timedelta(days=2),
        "valid_until": timezone.localdate(),
        "source": "Прайс",
    }
    SupplierOffer.objects.create(
        **defaults, vendor_sku="RUB-1", currency="RUB", available_quantity=0
    )
    SupplierOffer.objects.create(
        **defaults, vendor_sku="USD-1", currency="USD", available_quantity=None
    )
    stale = SupplierOffer.objects.create(
        **{
            **defaults,
            "valid_until": timezone.localdate() - timedelta(days=1),
            "available_quantity": 100,
        },
        vendor_sku="STALE",
    )
    results = compare_offers(part_id=part.pk, quantity=Decimal("5"))
    assert [row["availability"] for row in results] == ["shortfall", "unknown", "unknown"]
    assert results[0]["quantity"] == 12 and results[0]["total"] == Decimal("48.40")
    assert results[-1]["offer"] == stale and not results[-1]["fresh"]


def test_api_supply_workflow_permissions_and_retries():
    user, part, need, plan = _planned()
    api = APIClient()
    api.force_authenticate(make_receptionist())
    assert api.get(BASE + "/procurement/deficit/").status_code == 403
    api.force_authenticate(user)
    assert api.get(BASE + "/procurement/deficit/").status_code == 200
    assert api.get(BASE + f"/procurement/needs/?part={part.pk}").data[0]["id"] == need.pk
    requests = BASE + "/purchase-requests/"
    assert api.get(requests, {"order": need.order_id}).data["count"] == 1
    assert api.get(requests, {"order": RepairOrderFactory().pk}).data["count"] == 0
    root = BASE + f"/purchase-requests/{plan.pk}/"
    result = api.post(root + "confirm/", {}, format="json")
    assert result.status_code == 200, result.data
    payload = {"items": [{"item": plan.items.get().pk, "quantity": "1.000", "unit_cost": "12.00"}]}
    first = api.post(
        root + "receipts/", payload, format="json", HTTP_IDEMPOTENCY_KEY="procurement-receipt"
    )
    second = api.post(
        root + "receipts/", payload, format="json", HTTP_IDEMPOTENCY_KEY="procurement-receipt"
    )
    assert first.status_code == 201, first.data
    assert first.data == second.data and Purchase.objects.count() == 1
    assert api.post(root + "cancel/", {"reason": "Отмена"}, format="json").status_code == 409
    draft = Purchase.objects.get()
    result = api.patch(
        BASE + f"/purchases/{draft.pk}/",
        {"items": [{"part": part.pk, "quantity": "1", "unit_cost": "10"}]},
        format="json",
    )
    assert result.status_code == 409, result.data
    posted = api.post(BASE + f"/purchases/{draft.pk}/post/", {}, format="json")
    assert posted.status_code == 200, posted.data
    assert StockReservation.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_postgresql_serializes_competing_requests_and_receipt_drafts():
    if connection.vendor != "postgresql":
        pytest.skip("Проверка блокировок строк требует PostgreSQL.")
    user, part, need, first = _planned()
    second = supply.create_request(
        supplier=first.supplier,
        expected_on=first.expected_on,
        comment="",
        items=[{"part": part, "requirement": need, "quantity": "3"}],
        user=user,
    )

    def race(action, values):
        barrier = Barrier(2, timeout=10)

        def compete(value):
            close_old_connections()
            try:
                barrier.wait()
                return action(value)
            except BusinessRuleViolation as error:
                return error
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(compete, values))

    plans = race(supply.confirm_request, [first, second])
    assert sum(isinstance(plan, BusinessRuleViolation) for plan in plans) == 1
    confirmed = next(plan for plan in plans if not isinstance(plan, BusinessRuleViolation))
    line = confirmed.items.get()
    assert line.coverage == 3

    def draft(request):
        return supply.create_receipt(
            request=request,
            rows=[{"item": line.pk, "quantity": "3", "unit_cost": "25"}],
            user=user,
        )

    drafts = race(draft, [confirmed, confirmed])
    assert sum(isinstance(result, BusinessRuleViolation) for result in drafts) == 1
    assert Purchase.objects.count() == 1
    assert StockMovement.objects.count() == CashTransaction.objects.count() == 0


def test_compare_baskets_rounds_quantities_and_counts_shipping_once(api_client):
    first, second = PartFactory.create_batch(2)
    supplier, competitor = SupplierFactory.create_batch(2)
    date = timezone.localdate() + timedelta(days=1)
    for part in (first, second):
        SupplierOffer.objects.create(
            part=part,
            supplier=supplier,
            vendor_sku=f"SKU-{part.pk}",
            currency="RUB",
            unit_price=Decimal("3.00"),
            delivery_cost=Decimal("7.50"),
            pack_size=Decimal("2"),
            order_multiple=Decimal("2"),
            minimum_quantity=Decimal("2"),
            available_quantity=Decimal("10"),
            observed_at=timezone.now(),
            valid_until=date,
            source="Контрольный прайс",
        )
    SupplierOffer.objects.create(
        part=first,
        supplier=competitor,
        vendor_sku="USD-1",
        currency="USD",
        unit_price=Decimal("20.00"),
        delivery_cost=None,
        available_quantity=Decimal("1"),
        observed_at=timezone.now(),
        valid_until=date,
        source="Контрольный прайс",
    )
    api_client.force_authenticate(make_storekeeper())
    endpoint = BASE + "/supplier-offers/compare-baskets/"
    rows = api_client.post(
        endpoint,
        {"items": [{"part": part.pk, "quantity": "3"} for part in (first, second)]},
        format="json",
    )
    assert rows.status_code == 200
    complete, incomplete = rows.data
    assert [line["quantity"] for line in complete["lines"]] == ["4.000", "4.000"]
    assert (complete["goods_total"], complete["delivery_cost"], complete["total"]) == (
        "24.00",
        "7.50",
        "31.50",
    )
    assert not complete["at_risk"]
    assert incomplete["missing"] == [second.pk] and incomplete["at_risk"]
    assert incomplete["lines"][0]["availability"] == "shortfall"
    assert incomplete["delivery_cost"] is None and incomplete["total"] is None
    assert not StockMovement.objects.exists() and not CashTransaction.objects.exists()


def test_request_revision_rechecks_prices_and_rejects_stale_editor(api_client):
    user, part, need, request = _planned()
    api_client.force_authenticate(user)
    offer = SupplierOffer.objects.create(
        supplier=request.supplier,
        part=part,
        vendor_sku="S-1",
        unit_price=Decimal("3.10"),
        pack_size=Decimal("2"),
        observed_at=timezone.now(),
        valid_until=request.expected_on,
        source="Прайс",
    )
    root = f"{BASE}/purchase-requests/{request.pk}/"
    data = {
        "revision": api_client.get(root).data["updated_at"],
        "supplier": request.supplier_id,
        "expected_on": request.expected_on.isoformat(),
        "items": [{"part": part.pk, "quantity": "3", "requirement": need.pk, "offer": offer.pk}],
    }
    updated = api_client.post(root + "revise/", data, format="json")
    assert updated.status_code == 200, updated.data
    assert updated.data["items"][0]["quantity"] == "4.000"
    assert api_client.post(root + "revise/", data, format="json").data["code"] == "request_changed"
    stale = api_client.post(root + "confirm/", {"revision": data["revision"]}, format="json")
    assert stale.data["code"] == "request_changed"
    assert api_client.get(BASE + "/purchase-requests/", {"id": request.pk + 1}).data["count"] == 0
    offer.unit_price = Decimal("5.30")
    offer.save()
    with pytest.raises(BusinessRuleViolation) as exc:
        supply.confirm_request(request)
    assert exc.value.code == "quote_changed"
    data["revision"] = updated.data["updated_at"]
    revised = api_client.post(root + "revise/", data, format="json")
    assert revised.data["items"][0]["quoted_price"] == "5.30"
    supply.confirm_request(request)
    data["revision"] = api_client.get(root).data["updated_at"]
    assert api_client.post(root + "revise/", data, format="json").data["code"] == "request_changed"
    assert not StockMovement.objects.exists() and not CashTransaction.objects.exists()


def test_remaining_need_and_linked_receipt_history(api_client):
    user, part, need, request = _planned()
    api_client.force_authenticate(user)
    endpoint = BASE + f"/procurement/needs/?part={part.pk}"
    root = BASE + f"/purchase-requests/{request.pk}/"
    request.items.update(quantity=Decimal("2"))
    request = supply.confirm_request(request)
    assert api_client.get(endpoint).data[0]["remaining"] == "1.000"
    yesterday = timezone.localdate() - timedelta(days=1)
    draft = supply.create_receipt(
        request=request,
        rows=[{"item": request.items.get().pk, "quantity": "1", "unit_cost": "12"}],
        date=yesterday,
        document_number="Ч-1",
        user=user,
    )
    line = api_client.get(root).data["items"][0]
    assert line["drafted"] == "1.000" and line["receipts"][0]["reserved"] == "0.000"
    purchases.post(purchase=draft, user=user)
    assert api_client.get(root).data["items"][0]["receipts"] == [
        {
            "purchase_id": draft.pk,
            "status": "posted",
            "quantity": "1.000",
            "reserved": "1.000",
            "date": yesterday.isoformat(),
            "document_number": "Ч-1",
        }
    ]
    assert api_client.get(endpoint).data[0]["remaining"] == "1.000"
    supply.cancel_request(request, "Остаток не отгружен")
    assert api_client.get(endpoint).data[0]["remaining"] == "2.000"
    assert (
        api_client.get(BASE + "/purchase-requests/", {"search": need.order.number}).data["count"]
        == 1
    )
    assert (
        api_client.get(BASE + "/procurement/deficit/", {"search": part.article}).status_code == 200
    )
