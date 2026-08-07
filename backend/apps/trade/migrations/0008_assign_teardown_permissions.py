"""Назначает права разборок: просмотр всем, запись кладовщику/админу, void — admin.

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
    group,
    Permission,
    ContentType,
    specs: list[tuple[str, tuple[str, ...]]],
) -> None:
    for model, codenames in specs:
        ct = ContentType.objects.filter(app_label="trade", model=model).first()
        if ct is None:
            continue
        for codename in codenames:
            perm = Permission.objects.filter(content_type=ct, codename=codename).first()
            if perm is not None:
                group.permissions.add(perm)


def assign_teardown_permissions(apps, schema_editor) -> None:
    _ensure_permissions()

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")

    for name in ("admin", "receptionist", "technician", "storekeeper"):
        Group.objects.get_or_create(name=name)

    view_specs = [
        ("teardown", ("view_teardown",)),
        ("teardownitem", ("view_teardownitem",)),
    ]
    for name in ("admin", "receptionist", "technician", "storekeeper"):
        _add_perms(Group.objects.get(name=name), Permission, ContentType, view_specs)

    write_specs = [
        (
            "teardown",
            ("add_teardown", "change_teardown", "delete_teardown"),
        ),
        (
            "teardownitem",
            ("add_teardownitem", "change_teardownitem", "delete_teardownitem"),
        ),
    ]
    for name in ("admin", "storekeeper"):
        _add_perms(Group.objects.get(name=name), Permission, ContentType, write_specs)

    # Отмена проведённого — только администратор (void_document).
    _add_perms(
        Group.objects.get(name="admin"),
        Permission,
        ContentType,
        [("teardown", ("void_document",))],
    )


def noop_reverse(apps, schema_editor) -> None:
    # Не снимаем права: могли быть выданы вручную (AR-22).
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_create_role_groups"),
        ("trade", "0007_teardowns"),
    ]

    operations = [
        migrations.RunPython(assign_teardown_permissions, noop_reverse),
    ]
