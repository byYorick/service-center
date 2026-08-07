"""Назначает права давальческого учёта слоя 07 (ClientReceipt).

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


def assign_client_stock_permissions(apps, schema_editor) -> None:
    _ensure_permissions()

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")

    for name in ("admin", "receptionist", "technician", "storekeeper"):
        Group.objects.get_or_create(name=name)

    # Приходы давальческих — admin и storekeeper.
    receipt_specs = [
        (
            "warehouse",
            "clientreceipt",
            (
                "view_clientreceipt",
                "add_clientreceipt",
                "change_clientreceipt",
            ),
        ),
        (
            "warehouse",
            "clientreceiptitem",
            (
                "view_clientreceiptitem",
                "add_clientreceiptitem",
                "change_clientreceiptitem",
            ),
        ),
    ]
    for name in ("admin", "storekeeper"):
        _add_perms(Group.objects.get(name=name), Permission, ContentType, receipt_specs)


def noop_reverse(apps, schema_editor) -> None:
    # Не снимаем права: могли быть выданы вручную (AR-22).
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0005_assign_order_permissions"),
        ("warehouse", "0004_client_receipts"),
    ]

    operations = [
        migrations.RunPython(assign_client_stock_permissions, noop_reverse),
    ]
