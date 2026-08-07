"""Проставляет barcode существующим заказам, партиям и подменам (BR-43)."""

from __future__ import annotations

from django.db import migrations


def backfill_barcodes(apps, schema_editor) -> None:
    RepairOrder = apps.get_model("orders", "RepairOrder")
    StockLot = apps.get_model("warehouse", "StockLot")
    LoanerItem = apps.get_model("loaners", "LoanerItem")

    for order in RepairOrder.objects.filter(barcode="").iterator():
        order.barcode = f"1{order.pk:011d}"
        order.save(update_fields=["barcode", "updated_at"])

    for lot in StockLot.objects.filter(barcode="").iterator():
        lot.barcode = f"2{lot.pk:011d}"
        lot.save(update_fields=["barcode", "updated_at"])

    for item in LoanerItem.objects.filter(barcode="").iterator():
        item.barcode = f"3{item.pk:011d}"
        item.save(update_fields=["barcode", "updated_at"])


def noop_reverse(apps, schema_editor) -> None:
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("printing", "0001_printing_labels"),
        ("clients", "0003_printing_labels"),
        ("orders", "0003_finance_cash_payment"),
        ("warehouse", "0004_client_receipts"),
        ("loaners", "0002_assign_loaner_permissions"),
    ]

    operations = [
        migrations.RunPython(backfill_barcodes, noop_reverse),
    ]
