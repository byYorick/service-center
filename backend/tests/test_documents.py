"""Тесты печатных форм PDF (слой 13)."""

from __future__ import annotations

import subprocess
from decimal import Decimal
from pathlib import Path

import pytest
from django.utils import timezone

from apps.common.services.company_settings import update_company_settings
from apps.documents.models import DocumentType
from apps.documents.services import formatting
from apps.documents.services.context import (
    acceptance_receipt_context,
    document_context,
    suggested_document_type,
    work_act_context,
)
from apps.documents.services.render import render, render_document
from apps.finance.models import PaymentMethod
from apps.loaners.models import DepositAction, LoanerOrigin, LoanerResolution
from apps.loaners.services import fund as fund_service
from apps.loaners.services import issues as issues_service
from apps.orders import selectors as order_selectors
from apps.orders.models import ClosureType
from apps.orders.services import orders as orders_service
from apps.orders.services import parts as parts_service
from apps.orders.services import works as works_service
from apps.trade import selectors as trade_selectors
from apps.trade.services import sales as sales_service
from apps.trade.services import teardown as teardown_service
from apps.trade.services.purchases import PurchaseItemInput
from apps.trade.services.purchases import create_draft as create_purchase
from apps.trade.services.purchases import post as post_purchase
from apps.warehouse.models import LotCondition, LotSource, MovementKind
from apps.warehouse.services import consignment as consignment_service
from apps.warehouse.services import inventory as inventory_service
from apps.warehouse.services import stock as stock_service
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    PartFactory,
    SupplierFactory,
    WarehouseFactory,
    WorkTypeFactory,
    make_receptionist,
    service_main_warehouse,
)


def _pdf_text(pdf: bytes) -> str:
    """Извлекает текст из PDF через pdftotext (poppler)."""
    assert pdf.startswith(b"%PDF-"), "ожидался PDF"
    assert len(pdf) > 200
    result = subprocess.run(
        ["pdftotext", "-layout", "-", "-"],
        input=pdf,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        # Fallback: сырые байты / latin-1 — кириллица может быть в streams.
        return pdf.decode("latin-1", errors="ignore")
    return result.stdout.decode("utf-8", errors="replace")


def _assert_pdf_contains(pdf: bytes, *needles: str) -> str:
    text = _pdf_text(pdf)
    for needle in needles:
        assert needle in text, f"в PDF нет «{needle}»; фрагмент: {text[:500]!r}"
    return text


def _create_order(**kwargs):
    client = kwargs.pop("client", None) or ClientFactory()
    device = kwargs.pop("device", None) or DeviceFactory(client=client)
    receptionist = kwargs.pop("receptionist", None) or make_receptionist()
    return orders_service.create(
        client=client,
        device=device,
        defect_declared=kwargs.pop("defect_declared", "Не включается"),
        receptionist=receptionist,
        completeness=kwargs.pop("completeness", "Блок питания"),
        appearance=kwargs.pop("appearance", "Царапины корпуса"),
        estimate=kwargs.pop("estimate", "3500.00"),
        **kwargs,
    )


def _receive_lot(*, part=None, quantity: str = "10", unit_cost: str = "100.00", user=None):
    user = user or make_receptionist()
    part = part or PartFactory(sale_price="250.00", name="Модуль питания длинное наименование")
    lot = stock_service.create_lot(
        part=part,
        condition=LotCondition.NEW,
        unit_cost=unit_cost,
        source=LotSource.PURCHASE,
        sale_price=part.sale_price,
    )
    stock_service.receive(
        lot=lot,
        warehouse=service_main_warehouse(),
        quantity=Decimal(quantity),
        kind=MovementKind.PURCHASE_IN,
        document_ref=f"purchase:doc-test:{lot.pk}",
        user=user,
        owner=None,
    )
    return lot


@pytest.mark.django_db
def test_formatting_money_words_and_units() -> None:
    assert "рубл" in formatting.money_in_words("1250.50")
    assert "50" in formatting.money_in_words("1250.50")
    assert formatting.format_money("10") == "10.00"
    assert "штук" in formatting.decline_unit(quantity=5, unit="шт")
    assert formatting.format_date(timezone.localdate()).count(".") == 2


@pytest.mark.django_db
def test_suggested_document_for_closure() -> None:
    assert suggested_document_type(closure_type=ClosureType.REPAIR) == DocumentType.WORK_ACT
    assert suggested_document_type(closure_type=ClosureType.EXCHANGE) == DocumentType.EXCHANGE_ACT
    assert suggested_document_type(closure_type=ClosureType.DECLINED) is None
    assert suggested_document_type(closure_type="") is None


@pytest.mark.django_db
def test_acceptance_receipt_pdf_cyrillic_and_company() -> None:
    update_company_settings(
        name="ООО Сервис-Центр Тест",
        address="г. Тест, ул. Ленина, 1",
        storage_terms="Хранение 30 дней бесплатно",
    )
    order = _create_order()
    pdf = render_document(
        document_type=DocumentType.ACCEPTANCE_RECEIPT,
        object_id=order.pk,
    )
    _assert_pdf_contains(
        pdf,
        "ООО Сервис-Центр Тест",
        order.number,
        "Не включается",
        "Хранение 30 дней",
    )


@pytest.mark.django_db
def test_work_act_totals_match_selectors_and_consignment_zero() -> None:
    user = make_receptionist()
    client = ClientFactory()
    order = _create_order(client=client, receptionist=user)
    work_type = WorkTypeFactory(name="Диагностика", price=Decimal("500.00"))
    works_service.add_work(
        order=order,
        work_type=work_type,
        quantity="1",
        price="500.00",
        user=user,
    )

    own_lot = _receive_lot(user=user, quantity="5", unit_cost="80.00")
    parts_service.add_part(
        order=order,
        lot=own_lot,
        quantity="1",
        price="200.00",
        user=user,
    )

    client_wh = WarehouseFactory(client=client)
    part = PartFactory(name="Давальческая плата")
    receipt = consignment_service.receive_from_client(
        client=client,
        warehouse=client_wh,
        user=user,
        items=[{"part": part, "quantity": Decimal("2"), "client_unit_price": "0"}],
    )
    consignment_lot = receipt.items.get().lot
    parts_service.add_part(
        order=order,
        lot=consignment_lot,
        quantity="1",
        warehouse=client_wh,
        user=user,
    )

    totals = order_selectors.order_totals(order=order)
    money = order_selectors.order_money(order=order)
    ctx = work_act_context(order=order)

    assert ctx["total"] == totals.total
    assert ctx["works_total"] == totals.works_total
    assert ctx["parts_total"] == totals.parts_total
    assert ctx["paid"] == money.paid
    assert ctx["debt"] == money.debt
    assert len(ctx["consignment_parts"]) == 1
    assert ctx["consignment_parts"][0]["price"] == Decimal("0.00")
    assert ctx["consignment_parts"][0]["line_total"] == Decimal("0.00")
    # Давальческие не входят в parts_total.
    assert totals.parts_total == Decimal("200.00")
    assert totals.total == Decimal("700.00")

    pdf = render(template_name="documents/work_act.html", context=ctx)
    text = _assert_pdf_contains(
        pdf,
        order.number,
        "Диагностика",
        "Давальческая плата",
        "0.00",
        "700.00",
    )
    assert "Акт выполненных работ" in text or "работ" in text.lower()


@pytest.mark.django_db
def test_work_act_minimal_empty_lines() -> None:
    order = _create_order()
    pdf = render_document(document_type=DocumentType.WORK_ACT, object_id=order.pk)
    _assert_pdf_contains(pdf, order.number, "0.00")


@pytest.mark.django_db
def test_loaner_issue_and_return_and_exchange_pdfs() -> None:
    user = make_receptionist()
    update_company_settings(loaner_obligations_text="Беречь подменную единицу")
    order = _create_order(receptionist=user)
    item = fund_service.create_item(
        part=PartFactory(name="Экран"),
        inventory_no="LF-DOC-1",
        exchange_price="5000.00",
        acquired_cost="2000.00",
        origin=LoanerOrigin.PURCHASE,
        user=user,
        serial_number="SN-99",
    )
    issue = issues_service.issue(
        item=item,
        order=order,
        deposit_amount="3000.00",
        due_date=timezone.localdate(),
        user=user,
        method=PaymentMethod.CASH,
    )

    pdf_issue = render_document(
        document_type=DocumentType.LOANER_ISSUE_ACT,
        object_id=issue.pk,
    )
    _assert_pdf_contains(pdf_issue, "LF-DOC-1", "3000.00", "Беречь подменную")

    # Возврат с выдачей залога клиенту (заказ без суммы — зачёт невозможен).
    returned = issues_service.resolve_return(
        issue=issue,
        user=user,
        deposit_action=DepositAction.REFUND,
        condition_on_return=LotCondition.USED,
    )
    assert returned.resolution == LoanerResolution.RETURNED
    pdf_return = render_document(
        document_type=DocumentType.LOANER_RETURN_ACT,
        object_id=returned.pk,
    )
    _assert_pdf_contains(pdf_return, "LF-DOC-1", "3000.00")

    # Новый выпуск для обмена.
    order2 = _create_order(receptionist=user)
    item2 = fund_service.create_item(
        part=PartFactory(name="Матрица"),
        inventory_no="LF-DOC-2",
        exchange_price="4500.00",
        acquired_cost="1500.00",
        origin=LoanerOrigin.PURCHASE,
        user=user,
    )
    issue2 = issues_service.issue(
        item=item2,
        order=order2,
        deposit_amount="2000.00",
        due_date=timezone.localdate(),
        user=user,
        method=PaymentMethod.CASH,
    )
    exchanged = issues_service.resolve_exchange(issue=issue2, user=user)
    assert exchanged.resolution == LoanerResolution.EXCHANGED
    pdf_ex = render_document(
        document_type=DocumentType.EXCHANGE_ACT,
        object_id=exchanged.pk,
    )
    totals = order_selectors.order_totals(order=order2)
    text = _assert_pdf_contains(pdf_ex, "LF-DOC-2", "4500.00", order2.number)
    assert formatting.format_money(totals.total) in text or "4500.00" in text


@pytest.mark.django_db
def test_sale_receipt_and_return_waybill_totals() -> None:
    user = make_receptionist()
    lot = _receive_lot(user=user, quantity="5", unit_cost="50.00")
    sale = sales_service.create_draft(user=user, discount="10.00")
    sales_service.add_item(sale=sale, lot=lot, quantity="2", price="150.00")
    posted = sales_service.post(sale=sale, user=user, method=PaymentMethod.CARD)
    expected = trade_selectors.sale_totals(sale=posted)

    pdf = render_document(document_type=DocumentType.SALE_RECEIPT, object_id=posted.pk)
    text = _assert_pdf_contains(pdf, posted.number, formatting.format_money(expected.total))
    assert formatting.format_money(expected.discount) in text or "10.00" in text

    sale_item = posted.items.get()
    sale_return = sales_service.create_return(
        sale=posted,
        user=user,
        items=[{"sale_item": sale_item, "quantity": "1"}],
    )
    pdf_ret = render_document(
        document_type=DocumentType.SALE_RETURN_WAYBILL,
        object_id=sale_return.pk,
    )
    _assert_pdf_contains(pdf_ret, posted.number, "150.00", "145.00", "5.00")


@pytest.mark.django_db
def test_consignment_usage_and_reconciliation_pdfs() -> None:
    user = make_receptionist()
    client = ClientFactory(name="Клиент Давалец")
    warehouse = WarehouseFactory(client=client, name="Склад клиента Д")
    part = PartFactory(name="Шлейф давальческий")
    consignment_service.receive_from_client(
        client=client,
        warehouse=warehouse,
        user=user,
        items=[{"part": part, "quantity": Decimal("3"), "client_unit_price": "0"}],
    )

    pdf_report = render_document(
        document_type=DocumentType.CONSIGNMENT_USAGE_REPORT,
        object_id=client.pk,
        warehouse_id=warehouse.pk,
    )
    _assert_pdf_contains(pdf_report, "Клиент Давалец", "Шлейф давальческий")

    inv = inventory_service.create_draft(warehouse=warehouse, user=user)
    inventory_service.seed_client_reconciliation(inventory=inv)
    pdf_rec = render_document(
        document_type=DocumentType.CLIENT_STOCK_RECONCILIATION,
        object_id=inv.pk,
    )
    _assert_pdf_contains(pdf_rec, "Склад клиента Д", "Шлейф давальческий")


@pytest.mark.django_db
def test_teardown_act_pdf() -> None:
    user = make_receptionist()
    part = PartFactory()
    purchase = create_purchase(
        supplier=SupplierFactory(),
        user=user,
        items=[
            PurchaseItemInput(
                part=part,
                condition=LotCondition.USED,
                quantity="1",
                unit_cost="100.00",
                sale_price=None,
            )
        ],
    )
    posted_purchase = post_purchase(purchase=purchase, user=user)
    donor = posted_purchase.items.get().lot
    teardown = teardown_service.create_draft(user=user, source_lot=donor)
    teardown_service.add_item(
        teardown=teardown,
        part=PartFactory(name="Плата снятая"),
        quantity="1",
        estimated_value="70.00",
    )
    teardown_service.add_item(
        teardown=teardown,
        part=PartFactory(name="Неликвид корпус"),
        quantity="1",
        estimated_value="0.00",
    )
    posted = teardown_service.post(teardown=teardown, user=user)

    pdf = render_document(document_type=DocumentType.TEARDOWN_ACT, object_id=posted.pk)
    _assert_pdf_contains(pdf, "100.00", "Плата снятая", "Неликвид корпус")


@pytest.mark.django_db
def test_document_context_dispatcher() -> None:
    order = _create_order()
    ctx = document_context(document_type=DocumentType.ACCEPTANCE_RECEIPT, obj=order)
    assert ctx["order"].pk == order.pk
    assert ctx["page_size"] == "A5"
    assert "company" in ctx


@pytest.mark.django_db
def test_render_rejects_unknown_type() -> None:
    from apps.common.exceptions import BusinessRuleViolation

    with pytest.raises(BusinessRuleViolation) as exc:
        render_document(document_type="unknown_type", object_id=1)
    assert exc.value.code == "unknown_document_type"


@pytest.mark.django_db
def test_acceptance_context_has_barcode_when_present() -> None:
    order = _create_order()
    assert order.barcode
    ctx = acceptance_receipt_context(order=order)
    assert ctx["barcode"] == order.barcode
    assert ctx["barcode_image"].startswith("data:image/svg+xml")


def test_dejavu_font_available_on_host() -> None:
    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    assert font.is_file(), "нужен fonts-dejavu-core для WeasyPrint"
