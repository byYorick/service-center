from django.db import migrations


def seed_basic_template(apps, schema_editor):
    template = apps.get_model("quality", "TestTemplate")
    template.objects.using(schema_editor.connection.alias).get_or_create(
        code="basic",
        version=1,
        defaults={
            "name": "Базовая проверка ремонта",
            "items": [
                {"code": "visual", "label": "Осмотр после ремонта", "required": True},
                {"code": "functional", "label": "Функциональная проверка", "required": True},
            ],
        },
    )


class Migration(migrations.Migration):
    dependencies = [("quality", "0001_initial")]
    operations = [migrations.RunPython(seed_basic_template, migrations.RunPython.noop)]
