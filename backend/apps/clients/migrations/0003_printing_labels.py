"""Добавляет barcode складам и проставляет коды существующим записям (BR-43)."""

from __future__ import annotations

from django.db import migrations, models


def backfill_warehouse_barcodes(apps, schema_editor) -> None:
    Warehouse = apps.get_model("clients", "Warehouse")
    for warehouse in Warehouse.objects.filter(barcode="").iterator():
        warehouse.barcode = f"4{warehouse.pk:011d}"
        warehouse.save(update_fields=["barcode", "updated_at"])


def noop_reverse(apps, schema_editor) -> None:
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("clients", "0002_create_service_warehouses"),
    ]

    operations = [
        migrations.AddField(
            model_name="warehouse",
            name="barcode",
            field=models.CharField(
                blank=True,
                default="",
                max_length=32,
                verbose_name="Штрихкод",
            ),
        ),
        migrations.RunPython(backfill_warehouse_barcodes, noop_reverse),
        migrations.AlterField(
            model_name="warehouse",
            name="barcode",
            field=models.CharField(
                blank=True,
                default="",
                max_length=32,
                unique=True,
                verbose_name="Штрихкод",
            ),
        ),
        migrations.AddIndex(
            model_name="warehouse",
            index=models.Index(fields=["barcode"], name="clients_wh_barcode_idx"),
        ),
    ]
