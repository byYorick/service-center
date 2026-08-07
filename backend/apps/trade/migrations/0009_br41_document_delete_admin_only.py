"""BR-41: удаление документов (закупка/продажа/разборка) — только admin.

Снимает delete_* с групп storekeeper и receptionist; admin сохраняет права.
Отмена проведённого по-прежнему через void_document (только admin).
"""

from __future__ import annotations

from django.db import migrations

# Модель документа → codename удаления документа (не позиций).
DOCUMENT_DELETE = (
    ("purchase", "delete_purchase"),
    ("sale", "delete_sale"),
    ("teardown", "delete_teardown"),
)


def restrict_document_delete_to_admin(apps, schema_editor) -> None:
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")

    for model, codename in DOCUMENT_DELETE:
        ct = ContentType.objects.filter(app_label="trade", model=model).first()
        if ct is None:
            continue
        perm = Permission.objects.filter(content_type=ct, codename=codename).first()
        if perm is None:
            continue
        for role in ("storekeeper", "receptionist", "technician"):
            group = Group.objects.filter(name=role).first()
            if group is not None:
                group.permissions.remove(perm)


def noop_reverse(apps, schema_editor) -> None:
    # Не возвращаем права автоматически: могли быть выданы вручную иначе (AR-22).
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("trade", "0008_assign_teardown_permissions"),
    ]

    operations = [
        migrations.RunPython(restrict_document_delete_to_admin, noop_reverse),
    ]
