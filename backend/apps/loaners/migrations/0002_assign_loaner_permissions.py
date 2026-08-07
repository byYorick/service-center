"""Назначает права подменного фонда слоя 10 (LoanerItem / LoanerIssue).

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
    specs: list[tuple[str, str, tuple[str, ...]]],
) -> None:
    for app_label, model, codenames in specs:
        ct = ContentType.objects.filter(app_label=app_label, model=model).first()
        if ct is None:
            continue
        for codename in codenames:
            perm = Permission.objects.filter(content_type=ct, codename=codename).first()
            if perm is not None:
                group.permissions.add(perm)


def assign_loaner_permissions(apps, schema_editor) -> None:
    _ensure_permissions()

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")

    for name in ("admin", "receptionist", "technician", "storekeeper"):
        Group.objects.get_or_create(name=name)

    # Просмотр фонда и отчёта — admin, storekeeper, receptionist.
    view_specs = [
        (
            "loaners",
            "loaneritem",
            ("view_loaneritem",),
        ),
        (
            "loaners",
            "loanerissue",
            ("view_loanerissue",),
        ),
    ]
    for name in ("admin", "storekeeper", "receptionist"):
        _add_perms(Group.objects.get(name=name), Permission, ContentType, view_specs)

    # Постановка / списание / ремонт — admin, storekeeper.
    manage_specs = [
        (
            "loaners",
            "loaneritem",
            (
                "add_loaneritem",
                "change_loaneritem",
            ),
        ),
        (
            "loaners",
            "loanerissue",
            (
                "add_loanerissue",
                "change_loanerissue",
            ),
        ),
    ]
    for name in ("admin", "storekeeper"):
        _add_perms(Group.objects.get(name=name), Permission, ContentType, manage_specs)

    # Выдача / разрешение — через orders.change_repairorder у receptionist/admin
    # (уже назначено в accounts.0005). Дополнительно — change_loanerissue.
    issue_specs = [
        (
            "loaners",
            "loanerissue",
            (
                "add_loanerissue",
                "change_loanerissue",
            ),
        ),
    ]
    for name in ("admin", "receptionist"):
        _add_perms(Group.objects.get(name=name), Permission, ContentType, issue_specs)


def noop_reverse(apps, schema_editor) -> None:
    # Не снимаем права: могли быть выданы вручную (AR-22).
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("loaners", "0001_loaners_initial"),
        ("accounts", "0007_assign_close_order_with_debt"),
    ]

    operations = [
        migrations.RunPython(assign_loaner_permissions, noop_reverse),
    ]
