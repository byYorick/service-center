"""Создаёт склады сервиса: основной, подменный, обменный, зона давальческих."""

from __future__ import annotations

from django.db import migrations

SERVICE_WAREHOUSES = (
    ("service_main", "Основной склад", "MAIN"),
    ("loaner_fund", "Подменный фонд", "LOANER"),
    ("exchange_fund", "Обменный фонд", "EXCHANGE"),
    ("consignment_zone", "Зона давальческих", "CONSIGNMENT"),
)


def create_service_warehouses(apps, schema_editor) -> None:
    Warehouse = apps.get_model("clients", "Warehouse")
    for kind, name, code in SERVICE_WAREHOUSES:
        Warehouse.objects.get_or_create(
            kind=kind,
            defaults={
                "name": name,
                "code": code,
                "address": "",
                "is_active": True,
                "client": None,
            },
        )


def noop_reverse(apps, schema_editor) -> None:
    # Не удаляем склады: на них могут ссылаться движения (AR-22).
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("clients", "0001_catalogs_initial"),
    ]

    operations = [
        migrations.RunPython(create_service_warehouses, noop_reverse),
    ]
