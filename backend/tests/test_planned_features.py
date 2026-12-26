from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.common.exceptions import BusinessRuleViolation
from apps.diagnostics.models import RepairApproval
from apps.orders.models import RepairOrder
from apps.orders.services import review
from apps.printing.services import jobs
from apps.reports.selectors.financial import purchase_expenses
from apps.trade.models import PurchaseRequest, SupplierOffer
from apps.trade.services import purchases
from apps.trade.services.charges import allocate, breakdown
from apps.trade.supply_selectors import deficit_rows
from tests.factories import RepairOrderFactory, StockLotFactory, make_admin
from tests.factories.orders import OrderPartFactory, StatusChangeFactory
from tests.factories.purchases import PurchaseFactory, PurchaseItemFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin():
    from tests.factories import service_main_warehouse

    service_main_warehouse()
    return make_admin(is_superuser=True)


@pytest.fixture
def api(admin):
    client = APIClient()
    client.force_authenticate(admin)
    return client


def test_invoice_landed_cost_and_void(admin, api):
    doc = PurchaseFactory()
    line = PurchaseItemFactory(purchase=doc, unit_cost=Decimal("16627"))
    response = api.patch(
        f"/api/v1/purchases/{doc.pk}/",
        {
            "charges": {
                "discount": "0",
                "freight": "475",
                "carrier_cost": "0",
                "payment_review": False,
            }
        },
        format="json",
    )
    assert response.status_code == 200, response.data
    assert Decimal(response.data["charges"]["supplier"]) == 17102
    posted = purchases.post(purchase=doc, user=admin)
    line.refresh_from_db()
    assert line.lot.unit_cost == posted.cash_transaction.amount == 17102
    assert purchase_expenses().total == 17102
    purchases.void(purchase=posted, user=admin, reason="Контрольный откат")
    posted.refresh_from_db()
    assert posted.voided_at
    assert purchase_expenses().total == 0


def test_unrepresentable_cost_and_separate_expense(admin):
    assert allocate(Decimal("0.02"), [1, 1, 1]) == [Decimal("0.01"), Decimal("0.01"), 0]
    doc = PurchaseFactory(freight=Decimal("0.01"))
    line = PurchaseItemFactory(purchase=doc, quantity=3)
    assert breakdown(doc)["errors"]
    for freight, carrier, review_payment in [
        (Decimal("0.01"), 0, False),
        (0, 10, False),
        (0, 0, True),
    ]:
        doc.freight, doc.carrier_cost, doc.payment_review = freight, carrier, review_payment
        doc.save()
        with pytest.raises(BusinessRuleViolation):
            purchases.post(purchase=doc, user=admin)
    line.refresh_from_db()
    assert not line.lot_id


def test_deadline_and_delivery(admin, api):
    doc = PurchaseFactory()
    line = PurchaseItemFactory(purchase=doc, quantity=4)
    purchases.post(purchase=doc, user=admin)
    order = RepairOrderFactory(
        status="awaiting_parts", promised_at=timezone.now() + timedelta(days=1)
    )
    need = order.part_requirements.create(part=line.part, quantity=12, created_by=admin)
    today = timezone.localdate()
    req = PurchaseRequest.objects.create(
        created_by=admin,
        date=today,
        expected_on=today + timedelta(days=7),
        supplier=doc.supplier,
        status="confirmed",
    )
    req.items.create(part=line.part, quantity=10, requirement=need, coverage=10)
    line.part.refresh_from_db()
    row = deficit_rows([line.part])[0]
    assert row["suggested"] == 0 and row["deadline_shortage"] == 8
    from apps.trade.supply_selectors import compare_offers

    SupplierOffer.objects.create(
        supplier=doc.supplier,
        part=line.part,
        vendor_sku="STEP5",
        unit_price=10,
        order_multiple=5,
        observed_at=timezone.now(),
        valid_until=today,
        source="manual",
    )
    proposal = compare_offers(part_id=line.part_id, quantity=row["deadline_shortage"])[0]
    assert proposal["quantity"] == 10 and proposal["goods_total"] == 100
    assert PurchaseRequest.objects.count() == 1
    response = api.get(f"/api/v1/purchase-requests/{req.pk}/forecast/")
    assert response.status_code == 200, response.data
    req.expected_on = today - timedelta(days=1)
    req.save()
    assert review.focus(RepairOrder.objects.all(), "supply").filter(pk=order.pk).exists()


def test_stage_reentry_quote_and_callback(admin, api):
    order = RepairOrderFactory(
        accepted_at=timezone.now() - timedelta(days=5),
        status="diagnostics",
        estimate=Decimal("560"),
    )

    def get():
        return review.timed(RepairOrder.objects.all()).get(pk=order.pk)

    assert review.timing(get())["late"]
    StatusChangeFactory(order=order, to_status="diagnostics", from_status="approval")
    assert not review.timing(get())["late"]
    review.follow(order, admin, next_action="Позвонить", callback_on=timezone.localdate())
    assert review.focus(RepairOrder.objects.all(), "call").filter(pk=order.pk).exists()
    quote = RepairApproval.objects.create(
        order=order, decision="requested", amount=order.estimate, author=admin, comment="private"
    )
    assert review.focus(RepairOrder.objects.all(), "waiting").filter(pk=order.pk).exists()
    path = f"/api/v1/orders/{order.pk}/reconciliation/"
    result = api.get(path)
    assert result.status_code == 200, result.data
    assert str(quote.pk) in result.data["message"] and "private" not in result.data["message"]
    order.estimate = Decimal("561")
    order.save(update_fields=["estimate"])
    assert not api.get(path).data["message"]


def test_removed_and_warranty(admin):
    order = RepairOrderFactory()
    line = OrderPartFactory(order=order)
    data = dict(order=order, user=admin, name="Модуль", quantity=1, fate="transfer")
    with pytest.raises(BusinessRuleViolation):
        review.record_removed(**data)
    review.record_removed(**data, basis="Акт 1")
    assert review.review(order, admin)["removed"][0]["basis"] == "Акт 1"
    result = review.review(RepairOrderFactory(warranty_of=order), admin)
    assert result["original"][0]["lot"] == line.lot_id
    assert "unit_cost" not in result["original"][0]


def test_shared_and_snapshot(admin, api, monkeypatch):
    lot = StockLotFactory()
    data = dict(
        category=lot.part.category_id,
        purpose="part",
        media="15x15",
        lines=[dict(field="cell", size=22, bold=True)] * 4,
    )
    path = "/api/v1/labels/layouts/"
    response = api.put(path, data, format="json")
    assert response.status_code == 200, response.data
    assert data in api.get(path).json()
    from tests.factories import make_technician

    api.force_authenticate(make_technician())
    assert api.put(path, data, format="json").status_code == 403
    sent = []

    def send(payload):
        sent.append(payload)
        return "ошибка" if len(sent) == 1 else None

    monkeypatch.setattr(jobs.tspl_service, "send", send)
    job = jobs.print_label(template="lot", obj=lot, user=admin)
    assert job.snapshot
    monkeypatch.setattr(
        jobs.label_service, "render", lambda **kwargs: pytest.fail("Повторная отрисовка")
    )
    assert jobs.retry_job(job=job, user=admin).status == "printed"
    assert sent[0] == sent[1]


def test_three_issued_two_installed_one_returned(admin, api):
    from apps.orders.services import requirements
    from apps.warehouse.models import MovementKind
    from apps.warehouse.services import stock
    from apps.warehouse.services.storage_locations import create_location
    from tests.factories import service_main_warehouse

    warehouse = service_main_warehouse()
    cell = create_location(warehouse=warehouse, code="A-11", name="A", kind="cell", parent=None)
    doc = PurchaseFactory(status="posted")
    lot = StockLotFactory()
    PurchaseItemFactory(purchase=doc, lot=lot, part=lot.part, quantity=3)
    stock.receive(
        lot=lot,
        warehouse=warehouse,
        location=cell,
        owner=None,
        quantity="3",
        kind=MovementKind.PURCHASE_IN,
        user=admin,
        document_ref="purchase:test",
    )
    result = api.get(f"/api/v1/purchases/{doc.pk}/print-addresses/")
    assert result.status_code == 200, result.data
    assert result.data[0]["code"] == cell.code
    order = RepairOrderFactory(status="in_repair")
    need = requirements.create_requirement(
        order=order, part=lot.part, quantity="3", comment="", user=admin
    )
    row = requirements.reserve_for_requirement(
        requirement=need, lot=lot, location=cell, quantity="3", user=admin
    )[0]
    row = requirements.give_out(requirement=need, reservation=row, quantity="3", user=admin)
    row, _ = requirements.use(requirement=need, reservation=row, quantity="2", user=admin)
    requirements.resolve(
        requirement=need, reservation=row, operation="return", quantity="1", user=admin
    )
    result = review.review(order, admin)
    line = result["rows"][0]
    assert line["cell"] == cell.code
    assert [Decimal(line[k]) for k in ("used", "returned", "issued", "reserved")] == [2, 1, 0, 0]
    assert result["installed"][0]["supplier"] == doc.supplier.name
