from django.db import migrations


def temperature_range(apps, schema_editor):
    definitions = apps.get_model("warehouse", "PartParameterDefinition").objects.using(
        schema_editor.connection.alias
    )
    values = apps.get_model("warehouse", "PartParameterValue").objects.using(
        schema_editor.connection.alias
    )
    template = definitions.filter(code="sc_temp", name="Диапазон температур,", kind="number")
    if not values.filter(definition__in=template).exists():
        template.update(name="Диапазон температур", kind="range")


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0011_electronics")]
    operations = [migrations.RunPython(temperature_range, migrations.RunPython.noop)]
