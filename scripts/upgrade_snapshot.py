"""Читает сравнимые данные обновления и пилота через Django shell."""

import hashlib
import json
import os
import sys
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from django.apps import apps
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.db.models import F, Sum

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


def legacy_data():
    return {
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


def upgrade_data():
    data = legacy_data()
    if any(field.name == "sku" for field in Part._meta.fields):
        from apps.warehouse.zip_catalog import load_fixture

        zip_articles = [item["article"] for item in load_fixture()["parts"]]
        data["component_skus"] = rows(Part, "sku")
        data["zip_skus"] = list(
            Part.objects.filter(sku__in=zip_articles).values_list("sku", flat=True)
        )
    if any(field.name == "location" for field in StockMovement._meta.fields):
        from django.db.models import Q

        data["addressed_legacy_movements"] = StockMovement.objects.exclude(
            Q(location__warehouse_id=F("warehouse_id")) & Q(location__code="UNPLACED"),
        ).count()
        data["addressed_balances"] = addressed_balances()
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

        from apps.equipment.models import (
            BoardRevision,
            EquipmentModel,
            EquipmentRevision,
            FaultCode,
        )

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
    return data


def addressed_balances(*, by_location=False):
    fields = ["lot_id", "location__warehouse_id", "owner_id"]
    if by_location:
        fields.append("location_id")
    balances = (
        StockMovement.objects.values(*fields).annotate(quantity=Sum("quantity")).order_by(*fields)
    )
    return [
        {
            "warehouse_id" if key == "location__warehouse_id" else key: value
            for key, value in row.items()
        }
        for row in balances
    ]


def check_addressed_balances(stock_balances):
    if StockMovement.objects.exclude(location__warehouse_id=F("warehouse_id")).exists():
        raise SystemExit("Есть движения с ячейкой другого склада или без ячейки.")
    if addressed_balances() != stock_balances:
        raise SystemExit("Складские и адресные остатки расходятся.")


def current_data(*, mode):
    from apps.common.models import DocumentImport
    from apps.diagnostics.models import DiagnosticRevision, DiagnosticTemplate, OrderAttachment
    from apps.equipment.models import BoardComponent, BoardImage
    from apps.finance.services.cash import balance, deposits_on_hand
    from apps.knowledge.models import (
        LibraryDocument,
        RepairCase,
        RepairCaseFile,
        RepairCaseRevision,
    )
    from apps.orders.models import OrderWork, RepairPartRequirement
    from apps.quality.models import TestProtocol, TestResult
    from apps.warehouse.models import (
        Attachment,
        PartAlternative,
        RepairKit,
        RepairKitItem,
        StockReservation,
        StorageLocation,
    )

    data = legacy_data()
    data.update(
        stock_by_location=addressed_balances(by_location=True),
        movement_locations=rows(StockMovement, "location_id"),
        locations=rows(StorageLocation, "warehouse_id", "parent_id", "code", "barcode", "kind"),
        reservations=rows(
            StockReservation,
            "document_ref",
            "lot_id",
            "location_id",
            "owner_id",
            "repair_location_id",
            "quantity",
            "reserved",
            "issued",
            "used",
            "returned",
            "scrapped",
            "released",
        ),
        requirements=rows(RepairPartRequirement, "order_id", "part_id", "quantity", "cancelled_at"),
        order_works=rows(OrderWork, "order_id", "work_type_id", "quantity", "price", "discount"),
        cash_totals=[balance(), deposits_on_hand()],
        quality_protocols=rows(TestProtocol, "order_id", "template_id", "outcome", "created_at"),
        quality_results=rows(TestResult, "protocol_id", "item_code", "status"),
        component_files=rows(Attachment, "part_id", "storage_key", "sha256"),
        alternatives=rows(
            PartAlternative,
            "part_id",
            "replacement_id",
            "board_id",
            "status",
            "source",
            "conditions",
        ),
        repair_kits=rows(RepairKit, "code", "version", "name", "board_id"),
        kit_items=rows(RepairKitItem, "kit_id", "part_id", "quantity"),
        cases=rows(RepairCase, "published_revision_id", "source_order_id"),
        case_versions=rows(
            RepairCaseRevision,
            "case_id",
            "version",
            "state",
            "symptom",
            "cause",
            "action",
            "outcome",
            "source",
            "tags",
            "author_id",
            "reviewer_id",
            "published_at",
            "retired_at",
        ),
        case_files=rows(RepairCaseFile, "revision_id", "storage_key", "sha256"),
        board_photos=rows(
            BoardImage, "board_id", "version", "width", "height", "storage_key", "sha256"
        ),
        board_markers=rows(
            BoardComponent, "image_id", "position", "x", "y", "part_id", "measurement_id"
        ),
        order_files=rows(OrderAttachment, "order_id", "storage_key", "sha256"),
    )
    if mode == "import":
        # Справочник пополняется при импорте. Сверяем операции и данные заказов.
        del data["parts"]
    else:
        data["library_documents"] = rows(
            LibraryDocument,
            "title",
            "category",
            "kind",
            "source",
            "codes",
            "page_hints",
            "filename",
            "digest",
            "storage_key",
            "size",
            "search_text",
            "imported_at",
            "imported_by_id",
        )
        data["library_models"] = rows(
            LibraryDocument.equipment_models.through, "librarydocument_id", "equipmentmodel_id"
        )
        data["components"] = rows(Part, "sku", "name", "manufacturer_id", "mpn", "package", "unit")
        data["document_imports"] = rows(
            DocumentImport, "digest", "kind", "applied_by_id", "applied_at", "result"
        )
        data["work_duration"] = rows(OrderWork, "duration_minutes")
        data["used_alternatives"] = rows(OrderPart, "alternative_id")
        data["diagnostic_templates"] = rows(
            DiagnosticTemplate, "code", "version", "equipment_kind", "conditions", "reference"
        )
        data["diagnostic_versions"] = rows(
            DiagnosticRevision, "entry_id", "version", "template_id", "reference", "result"
        )
    return data


class FingerprintEncoder(DjangoJSONEncoder):
    def default(self, value):
        if isinstance(value, datetime):
            return value.isoformat(timespec="microseconds")
        return super().default(value)


def fingerprints(data):
    return {
        name: {
            "count": len(items),
            "sha256": hashlib.sha256(
                json.dumps(
                    items, cls=FingerprintEncoder, sort_keys=True, separators=(",", ":")
                ).encode()
            ).hexdigest(),
        }
        for name, items in data.items()
    }


def main():
    mode = os.environ.get("SC_PILOT_SNAPSHOT")
    if mode is None:
        json.dump(upgrade_data(), sys.stdout, cls=DjangoJSONEncoder)
        return
    if mode not in {"legacy", "import", "restore"}:
        raise SystemExit("SC_PILOT_SNAPSHOT: укажите legacy, import или restore.")
    if connection.vendor != "postgresql":
        raise SystemExit("Для сверки пилота требуется PostgreSQL.")
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        data = legacy_data() if mode == "legacy" else current_data(mode=mode)
        if any(field.name == "location" for field in StockMovement._meta.fields):
            check_addressed_balances(data["stock_balances"])
    json.dump({"mode": mode, "sections": fingerprints(data)}, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


main()
