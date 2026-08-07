"""Назначает admin право close_order_with_debt (BR-17).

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


def assign_close_order_with_debt(apps, schema_editor) -> None:
    _ensure_permissions()

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")

    Group.objects.get_or_create(name="admin")
    ct = ContentType.objects.filter(app_label="orders", model="repairorder").first()
    if ct is None:
        return
    perm = Permission.objects.filter(
        content_type=ct,
        codename="close_order_with_debt",
    ).first()
    if perm is None:
        return
    Group.objects.get(name="admin").permissions.add(perm)


def noop_reverse(apps, schema_editor) -> None:
    # Не снимаем права: могли быть выданы вручную (AR-22).
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0006_assign_client_stock_permissions"),
        ("orders", "0003_finance_cash_payment"),
    ]

    operations = [
        migrations.RunPython(assign_close_order_with_debt, noop_reverse),
    ]
