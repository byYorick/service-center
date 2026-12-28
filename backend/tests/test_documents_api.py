"""API-тесты печатных форм PDF (слой 13)."""

from __future__ import annotations

import subprocess
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group, Permission
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.documents.models import DocumentType
from apps.finance.models import PaymentMethod
from apps.loaners.models import LoanerOrigin, LoanerResolution
from apps.loaners.services import fund as fund_service
from apps.loaners.services import issues as issues_service
from apps.orders.models import ClosureType
from apps.orders.services import orders as orders_service
from apps.trade.services import sales as sales_service
from apps.trade.services import teardown as teardown_service
from apps.trade.services.purchases import PurchaseItemInput
from apps.trade.services.purchases import create_draft as create_purchase
from apps.trade.services.purchases import post as post_purchase
from apps.warehouse.models import LotCondition, LotSource, MovementKind
from apps.warehouse.services import inventory as inventory_service
from apps.warehouse.services import stock as stock_service
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    PartFactory,
    SupplierFactory,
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


def _grant_documents_api_perms() -> None:
    """Права на типы документов (как в data-миграциях ролей)."""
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
                ("trade", "sale", ["view_sale"]),
                ("trade", "salereturn", ["view_salereturn"]),
                ("trade", "teardown", ["view_teardown"]),
            ],
        )

    for role in ("admin", "storekeeper", "receptionist"):
        add_perms(
            role,
            [
                ("loaners", "loanerissue", ["view_loanerissue"]),
                ("loaners", "loaneritem", ["view_loaneritem"]),
            ],
        )

    for role in ("admin", "storekeeper"):
        add_perms(
            role,
            [
                ("warehouse", "clientreceipt", ["view_clientreceipt"]),
                ("warehouse", "inventory", ["view_inventory"]),
                ("warehouse", "stocklot", ["view_cost"]),
            ],
        )


@pytest.fixture
def documents_perms(db):
    _grant_documents_api_perms()


def _create_order(*, technician=None, receptionist=None):
    receptionist = receptionist or make_receptionist(username=f"recv-{timezone.now().timestamp()}")
    client = ClientFactory()
    order = orders_service.create(
        client=client,
        device=DeviceFactory(client=client),
        defect_declared="Не включается",
        receptionist=receptionist,
    )
    if technician is not None:
        order.technician = technician
        order.save(update_fields=["technician", "updated_at"])
    return order


def _receive_lot(*, user, quantity: str = "5", unit_cost: str = "100.00"):
    part = PartFactory(sale_price="250.00")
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
        document_ref=f"purchase:doc-api:{lot.pk}",
        user=user,
        owner=None,
    )
    return lot


def _pdf_text(pdf: bytes) -> str:
    assert pdf.startswith(b"%PDF-")
    result = subprocess.run(
        ["pdftotext", "-layout", "-", "-"],
        input=pdf,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return pdf.decode("latin-1", errors="ignore")
    return result.stdout.decode("utf-8", errors="replace")


@pytest.mark.django_db
def test_acceptance_receipt_pdf_200(api: APIClient, documents_perms) -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user)
    response = api.get(
        f"/api/v1/documents/{DocumentType.ACCEPTANCE_RECEIPT}/{order.pk}.pdf",
        **_auth(user),
    )
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert "inline" in response["Content-Disposition"]
    assert f"{DocumentType.ACCEPTANCE_RECEIPT}-{order.pk}.pdf" in response["Content-Disposition"]
    assert response.content.startswith(b"%PDF-")
    assert order.number in _pdf_text(response.content)


@pytest.mark.django_db
def test_acceptance_receipt_accepts_pdf_header(api: APIClient, documents_perms) -> None:
    """Фронт шлёт Accept: application/pdf — не должно быть 406 Not Acceptable."""
    user = make_receptionist()
    order = _create_order(receptionist=user)
    response = api.get(
        f"/api/v1/documents/{DocumentType.ACCEPTANCE_RECEIPT}/{order.pk}.pdf",
        HTTP_ACCEPT="application/pdf",
        **_auth(user),
    )
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF-")


@pytest.mark.django_db
def test_acceptance_act_matches_label(api: APIClient, documents_perms) -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user)
    response = api.get(f"/api/v1/documents/acceptance_act/{order.pk}.pdf", **_auth(user))
    assert response.status_code == 200
    text = _pdf_text(response.content)
    assert "Акт приёмки оборудования" in text
    assert order.number in text
    assert order.barcode and order.barcode in text


@pytest.mark.django_db
@pytest.mark.parametrize("kind", [DocumentType.ACCEPTANCE_RECEIPT, DocumentType.ACCEPTANCE_ACT])
def test_foreign_order_404_for_technician(api: APIClient, documents_perms, kind) -> None:
    tech_a = make_technician(username="tech-a-docs")
    tech_b = make_technician(username="tech-b-docs")
    order = _create_order(technician=tech_b)
    response = api.get(
        f"/api/v1/documents/{kind}/{order.pk}.pdf",
        **_auth(tech_a),
    )
    assert response.status_code == 404


@pytest.mark.django_db
def test_consignment_report_403_without_role(api: APIClient, documents_perms) -> None:
    tech = make_technician(username="tech-no-consignment")
    client = ClientFactory()
    response = api.get(
        f"/api/v1/documents/{DocumentType.CONSIGNMENT_USAGE_REPORT}/{client.pk}.pdf",
        **_auth(tech),
    )
    assert response.status_code == 403
    assert response.json()["code"] == "permission_denied"


@pytest.mark.django_db
def test_unknown_document_type_400(api: APIClient, documents_perms) -> None:
    user = make_admin()
    response = api.get("/api/v1/documents/not_a_real_type/1.pdf", **_auth(user))
    assert response.status_code == 400
    assert response.json()["code"] == "unknown_document_type"


@pytest.mark.django_db
def test_suggested_document_type_closure_mapping(api: APIClient, documents_perms) -> None:
    user = make_receptionist()
    cases = [
        (ClosureType.REPAIR, DocumentType.WORK_ACT),
        (ClosureType.EXCHANGE, DocumentType.EXCHANGE_ACT),
        (ClosureType.DECLINED, None),
        (ClosureType.IRREPARABLE, None),
        ("", None),
    ]
    for closure_type, expected in cases:
        response = api.get(
            "/api/v1/documents/suggested/",
            {"closure_type": closure_type},
            **_auth(user),
        )
        assert response.status_code == 200, closure_type
        assert response.json()["document_type"] == expected


@pytest.mark.django_db
def test_sale_receipt_pdf_200(api: APIClient, documents_perms) -> None:
    user = make_receptionist()
    lot = _receive_lot(user=user)
    sale = sales_service.create_draft(user=user, discount="0.00")
    sales_service.add_item(sale=sale, lot=lot, quantity="1", price="250.00")
    posted = sales_service.post(sale=sale, user=user, method=PaymentMethod.CASH)
    response = api.get(
        f"/api/v1/documents/{DocumentType.SALE_RECEIPT}/{posted.pk}.pdf",
        **_auth(user),
    )
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF-")
    assert posted.number in _pdf_text(response.content)
    legacy = api.get(
        f"/api/v1/sales/{posted.pk}/receipt.pdf/",
        follow=True,
        HTTP_ACCEPT="application/pdf",
        **_auth(user),
    )
    assert legacy.status_code == 200
    assert legacy.headers["Content-Type"] == "application/pdf"
    assert posted.number in _pdf_text(legacy.content)


@pytest.mark.django_db
def test_loaner_return_invalid_state_400(api: APIClient, documents_perms) -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user)
    item = fund_service.create_item(
        part=PartFactory(),
        inventory_no=f"LF-API-{timezone.now().timestamp()}",
        exchange_price="5000.00",
        acquired_cost="2000.00",
        origin=LoanerOrigin.PURCHASE,
        user=user,
    )
    issue = issues_service.issue(
        item=item,
        order=order,
        deposit_amount="1000.00",
        due_date=timezone.localdate(),
        user=user,
        method=PaymentMethod.CASH,
    )
    assert issue.resolution == LoanerResolution.PENDING
    response = api.get(
        f"/api/v1/documents/{DocumentType.LOANER_RETURN_ACT}/{issue.pk}.pdf",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_document_state"


@pytest.mark.django_db
def test_teardown_cost_masked_without_view_cost(api: APIClient, documents_perms) -> None:
    storekeeper = make_storekeeper()
    receptionist = make_receptionist()
    donor_cost = Decimal("1234.56")
    part = PartFactory(sale_price="100.00")
    purchase = create_purchase(
        supplier=SupplierFactory(),
        user=storekeeper,
        items=[
            PurchaseItemInput(
                part=part,
                quantity=Decimal("1"),
                unit_cost=donor_cost,
                sale_price=Decimal("100.00"),
                condition=LotCondition.USED,
            )
        ],
    )
    posted_purchase = post_purchase(purchase=purchase, user=storekeeper)
    lot = posted_purchase.items.get().lot
    teardown = teardown_service.create_draft(user=storekeeper, source_lot=lot)
    teardown_service.add_item(
        teardown=teardown,
        part=PartFactory(name="Плата API"),
        quantity="1",
        estimated_value="500.00",
    )
    assert teardown.source_cost == donor_cost

    with_cost = api.get(
        f"/api/v1/documents/{DocumentType.TEARDOWN_ACT}/{teardown.pk}.pdf",
        **_auth(storekeeper),
    )
    assert with_cost.status_code == 200
    assert "1234.56" in _pdf_text(with_cost.content)

    without_cost = api.get(
        f"/api/v1/documents/{DocumentType.TEARDOWN_ACT}/{teardown.pk}.pdf",
        **_auth(receptionist),
    )
    assert without_cost.status_code == 200
    text = _pdf_text(without_cost.content)
    assert "1234.56" not in text
    assert "—" in text or "Себестоимость" in text


@pytest.mark.django_db
def test_client_stock_reconciliation_not_client_warehouse_400(
    api: APIClient,
    documents_perms,
) -> None:
    user = make_storekeeper()
    inv = inventory_service.create_draft(warehouse=service_main_warehouse(), user=user)
    response = api.get(
        f"/api/v1/documents/{DocumentType.CLIENT_STOCK_RECONCILIATION}/{inv.pk}.pdf",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.json()["code"] == "not_client_warehouse"


@pytest.mark.django_db
def test_consignment_usage_report_with_query(api: APIClient, documents_perms) -> None:
    user = make_storekeeper()
    client = ClientFactory(name="Клиент API Docs")
    warehouse = WarehouseFactory(client=client)
    response = api.get(
        f"/api/v1/documents/{DocumentType.CONSIGNMENT_USAGE_REPORT}/{client.pk}.pdf",
        {
            "warehouse": warehouse.pk,
            "date_from": "2020-01-01T00:00:00Z",
            "date_to": "2030-01-01T00:00:00Z",
        },
        **_auth(user),
    )
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF-")
    assert "Клиент API Docs" in _pdf_text(response.content)


@pytest.mark.django_db
def test_missing_object_404(api: APIClient, documents_perms) -> None:
    user = make_admin()
    response = api.get(
        f"/api/v1/documents/{DocumentType.ACCEPTANCE_RECEIPT}/999999.pdf",
        **_auth(user),
    )
    assert response.status_code == 404


@pytest.mark.django_db
def test_direct_document_print_permissions_and_duplicates(
    api, documents_perms, settings, tmp_path, monkeypatch
):
    from unittest.mock import Mock
    from uuid import uuid4

    from apps.printing.services import document_printer

    settings.LABEL_PRINTER_FILE = tmp_path / "label-printer.json"
    printer = tmp_path / "document-printer.json"
    user = make_receptionist()
    order = _create_order(receptionist=user, technician=make_technician(username="assigned"))
    url = f"/api/v1/documents/acceptance_receipt/{order.pk}/print/"
    printer.write_text('"Офис"', encoding="utf-8")
    spool = Mock()
    monkeypatch.setattr(document_printer, "_spool", spool)
    payload = {"queue": "Офис"}
    assert (
        api.post(
            url, payload, format="json", **_auth(make_technician(username="other"))
        ).status_code
        == 404
    )
    assert api.post(url, {"queue": "Чужой"}, format="json", **_auth(user)).status_code == 409
    spool.assert_not_called()
    key = str(uuid4())
    for _ in range(2):
        result = api.post(url, payload, format="json", HTTP_IDEMPOTENCY_KEY=key, **_auth(user))
        assert result.data == {"device": "Офис", "ok": True}
    spool.assert_called_once()
    assert order.number in _pdf_text(spool.call_args.args[1])
    spool.side_effect = subprocess.TimeoutExpired("printer", 90)
    result = api.post(url, payload, format="json", **_auth(user))
    assert not result.data["ok"] and "очередь" in result.data["detail"]
    printer.write_text('""')
    assert api.post(url, payload, format="json", **_auth(user)).status_code == 409
    assert spool.call_count == 2
