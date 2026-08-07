"""Назначает права склада слоя 04: view_cost и операции инвентаризации/движений.

Идемпотентно: add() не дублирует. Не удаляет ранее выданные права (AR-22).
"""

from __future__ import annotations

from django.apps import apps as django_apps
from django.contrib.auth.management import create_permissions
from django.db import migrations


def _ensure_permissions() -> None:
    for app_config in django_apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, verbosity=0)
        app_config.models_module = None


def _add_perms(
    group, Permission, ContentType, specs: list[tuple[str, str, tuple[str, ...]]]
) -> None:
    for app_label, model, codenames in specs:
        ct = ContentType.objects.filter(app_label=app_label, model=model).first()
        if ct is None:
            continue
        for codename in codenames:
            perm = Permission.objects.filter(content_type=ct, codename=codename).first()
            if perm is not None:
                group.permissions.add(perm)


def assign_warehouse_permissions(apps, schema_editor) -> None:
    _ensure_permissions()

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")

    for name in ("admin", "receptionist", "technician", "storekeeper"):
        Group.objects.get_or_create(name=name)

    # Чтение партий — все роли (эндпоинты lots/stock под IsAuthenticated).
    view_specs = [
        ("warehouse", "stocklot", ("view_stocklot",)),
        ("warehouse", "stockmovement", ("view_stockmovement",)),
    ]
    for name in ("admin", "receptionist", "technician", "storekeeper"):
        _add_perms(Group.objects.get(name=name), Permission, ContentType, view_specs)

    # Операции склада, инвентаризация и себестоимость — admin и storekeeper (BR-39).
    operator_specs = [
        ("warehouse", "stocklot", ("view_cost",)),
        (
            "warehouse",
            "stockmovement",
            ("add_stockmovement", "change_stockmovement"),
        ),
        (
            "warehouse",
            "inventory",
            ("view_inventory", "add_inventory", "change_inventory"),
        ),
        (
            "warehouse",
            "inventoryitem",
            ("view_inventoryitem", "add_inventoryitem", "change_inventoryitem"),
        ),
    ]
    for name in ("admin", "storekeeper"):
        _add_perms(Group.objects.get(name=name), Permission, ContentType, operator_specs)


def noop_reverse(apps, schema_editor) -> None:
    # Не снимаем права: могли быть выданы вручную (AR-22).
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_assign_catalog_permissions"),
        ("warehouse", "0003_stocklot_view_cost"),
    ]

    operations = [
        migrations.RunPython(assign_warehouse_permissions, noop_reverse),
    ]
