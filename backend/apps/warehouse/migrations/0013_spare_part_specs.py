from django.db import migrations

DEFINITIONS = (
    ("sc_idiam", "Внутренний диаметр", "number", "mm"),
    ("sc_section", "Сечение", "number", "mm"),
    ("sc_od", "Наружный диаметр", "number", "mm"),
    ("sc_material", "Материал", "text", ""),
    ("sc_rpm", "Обороты", "number", "rpm"),
)
MACHINE_TEMPLATE = [
    "sc_idiam",
    "sc_section",
    "sc_od",
    "sc_size",
    "sc_material",
    "sc_v",
    "sc_p",
    "sc_rpm",
]
PAYMENT_TEMPLATE = ["sc_size", "sc_material", "sc_v"]
MACHINE_CATEGORIES = ("G-250", "G-500", "G-546", "G-23", "G-826", "Jetinno", "Общие")
PAYMENT_CATEGORIES = ("Kit", "Платежные")


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    definition = apps.get_model("warehouse", "PartParameterDefinition").objects.using(alias)
    category = apps.get_model("warehouse", "PartCategory").objects.using(alias)
    for code, name, kind, unit in DEFINITIONS:
        definition.get_or_create(
            code=code,
            defaults={"name": name, "kind": kind, "unit": unit, "options": []},
        )
    for names, template in (
        (MACHINE_CATEGORIES, MACHINE_TEMPLATE),
        (PAYMENT_CATEGORIES, PAYMENT_TEMPLATE),
    ):
        category.filter(name__in=names, parent=None, template=[]).update(template=template)


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0012_temperature_range")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
