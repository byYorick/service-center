"""Читает сравнимые данные на обеих ревизиях. Запускается через Django shell."""

import json
import sys
from decimal import ROUND_HALF_UP, Decimal

from django.apps import apps
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Sum

from apps.clients.models import Device, Warehouse
from apps.finance.models import CashTransaction, Payment
from apps.loaners.models import LoanerIssue
from apps.orders.models import OrderPart, RepairOrder, StatusChange
from apps.orders.selectors import order_money
from apps.trade.models import Purchase, PurchaseItem, Sale
from apps.warehouse.models import Part, StockLot, StockMovement


def rows(model, *columns):
    return list(model.objects.order_by("pk").values_list("pk", *columns))


def order_amounts(order):
    money = order_money(order=order)
    # До аудита итог мог содержать доли копейки. Сравниваем расчёты по CS-14.
    total = money.total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return (
        order.pk,
        total,
        money.paid,
        money.deposit_applied,
        total - money.paid - money.deposit_applied,
    )


data = {
    "parts": rows(Part, "article", "category_id", "sale_price", "min_stock"),
    "devices": rows(Device, "client_id", "site_id", "kind", "brand", "model", "serial_number"),
    "warehouses": rows(Warehouse, "code", "client_id", "kind"),
    "lots": rows(StockLot, "part_id", "barcode", "condition", "unit_cost", "source_ref"),
    "stock_balances": list(
        StockMovement.objects.values("lot_id", "warehouse_id", "owner_id")
        .annotate(quantity=Sum("quantity"))
        .order_by("lot_id", "warehouse_id", "owner_id")
    ),
    "stock_movements": rows(
        StockMovement,
        "lot_id",
        "warehouse_id",
        "owner_id",
        "kind",
        "quantity",
        "document_ref",
    ),
    "orders": rows(
        RepairOrder, "number", "barcode", "client_id", "device_id", "status", "discount"
    ),
    "order_technical_fields": rows(RepairOrder, "defect_declared", "diagnosis", "estimate"),
    "order_money": [order_amounts(order) for order in RepairOrder.objects.order_by("pk")],
    "order_parts": rows(OrderPart, "order_id", "lot_id", "quantity", "price", "unit_cost"),
    "order_history": rows(StatusChange, "order_id", "from_status", "to_status", "created_at"),
    "payments": rows(Payment, "order_id", "sale_id", "cash_transaction_id", "amount", "kind"),
    "cash": rows(CashTransaction, "direction", "kind", "amount", "method", "document_ref"),
    "purchases": rows(Purchase, "document_number", "status", "cash_transaction_id"),
    "purchase_items": rows(
        PurchaseItem,
        "purchase_id",
        "part_id",
        "lot_id",
        "quantity",
        "unit_cost",
        "reserved_for_order_id",
    ),
    "sales": rows(Sale, "number", "status", "discount"),
    "loaners": rows(LoanerIssue, "order_id", "item_id", "resolution", "deposit_amount"),
}
if any(field.name == "sku" for field in Part._meta.fields):
    from apps.warehouse.zip_catalog import load_fixture

    zip_articles = [item["article"] for item in load_fixture()["parts"]]
    data["component_skus"] = rows(Part, "sku")
    data["zip_skus"] = list(Part.objects.filter(sku__in=zip_articles).values_list("sku", flat=True))
if any(field.name == "location" for field in StockMovement._meta.fields):
    from django.db.models import F, Q

    data["addressed_legacy_movements"] = StockMovement.objects.exclude(
        Q(location__warehouse_id=F("warehouse_id")) & Q(location__code="UNPLACED"),
    ).count()
    data["addressed_balances"] = list(
        StockMovement.objects.values("lot_id", "location__warehouse_id", "owner_id")
        .annotate(quantity=Sum("quantity"))
        .order_by("lot_id", "location__warehouse_id", "owner_id")
    )
    for row in data["addressed_balances"]:
        row["warehouse_id"] = row.pop("location__warehouse_id")
if any(field.name == "reservation" for field in OrderPart._meta.fields):
    from apps.orders.models import RepairPartRequirement
    from apps.warehouse.models import StockReservation

    data["reservation_records"] = StockReservation.objects.count()
    data["requirement_records"] = RepairPartRequirement.objects.count()
    data["rewritten_order_parts"] = OrderPart.objects.filter(reservation__isnull=False).count()
if any(field.name == "request_item" for field in PurchaseItem._meta.fields):
    from apps.trade.models import PurchaseRequest, SupplierOffer

    data["purchase_requests"] = PurchaseRequest.objects.count()
    data["supplier_offers"] = SupplierOffer.objects.count()
    data["rewritten_purchase_items"] = PurchaseItem.objects.filter(
        request_item__isnull=False
    ).count()
if any(field.name == "equipment_model" for field in Device._meta.fields):
    from django.db.models import Q

    from apps.equipment.models import BoardRevision, EquipmentModel, EquipmentRevision, FaultCode

    data["equipment_catalog_records"] = sum(
        model.objects.count()
        for model in (
            EquipmentModel,
            EquipmentRevision,
            BoardRevision,
            FaultCode,
        )
    )
    data["classified_legacy_devices"] = Device.objects.filter(
        Q(equipment_model__isnull=False) | Q(equipment_revision__isnull=False)
    ).count()
    data["classified_legacy_orders"] = RepairOrder.objects.filter(
        Q(equipment_model__isnull=False)
        | Q(equipment_revision__isnull=False)
        | Q(board_revision__isnull=False)
        | Q(fault_code__isnull=False)
        | Q(device_location__isnull=False)
    ).count()
if apps.is_installed("apps.diagnostics"):
    from apps.diagnostics.models import (
        DiagnosticEntry,
        DiagnosticRevision,
        Measurement,
        OrderAttachment,
        RepairApproval,
    )

    data["diagnostic_records"] = sum(
        model.objects.count()
        for model in (
            DiagnosticEntry,
            DiagnosticRevision,
            Measurement,
            OrderAttachment,
            RepairApproval,
        )
    )
if apps.is_installed("apps.quality"):
    from apps.knowledge.models import RepairCase
    from apps.quality.models import TestProtocol, TestResult, TestTemplate

    data["quality_records"] = sum(
        model.objects.count() for model in (TestProtocol, TestResult, RepairCase)
    )
    data["quality_templates"] = list(TestTemplate.objects.values_list("code", "version"))
json.dump(data, sys.stdout, cls=DjangoJSONEncoder)
