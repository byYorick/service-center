from pathlib import Path

from django.db import migrations


def seed(apps, schema_editor):
    category = apps.get_model("warehouse", "PartCategory").objects.using(
        schema_editor.connection.alias
    )
    definition = apps.get_model("warehouse", "PartParameterDefinition").objects.using(
        schema_editor.connection.alias
    )
    fields, groups = (
        Path(__file__).with_name("electronics_v1.txt").read_text(encoding="utf-8").split("\n\n")
    )
    units = {
        "Ω",
        "%",
        "W",
        "V",
        "A",
        "µF",
        "mm",
        "µH",
        "MHz",
        "ns",
        "mΩ",
        "nC",
        "mA",
        "mV",
        "°C",
        "°C/W",
    }
    for line in fields.splitlines():
        key, label = line.split(" ", 1)
        name, _, unit = label.rpartition(" ")
        numeric = unit in units
        definition.get_or_create(
            code=f"sc_{key}",
            defaults={
                "name": name if numeric else label,
                "unit": unit if numeric else "",
                "kind": "number" if numeric else "text",
            },
        )

    # В старом справочнике разрешены совпадающие названия у одного родителя.
    def add(name, parent=None, **fields):
        existing = category.filter(name=name, parent=parent).order_by("pk").first()
        return existing or category.create(name=name, parent=parent, **fields)

    root = add("Радиокомпоненты")
    for line in groups.splitlines():
        if line.startswith("#"):
            prefix, name = line[1:].split(" ", 1)
            parent = add(name, root, prefix=prefix)
        else:
            title, codes = line.split("|")
            # Слева от названия перечислены номера разделов LCSC для сверки.
            _, name = title.split(" ", 1)
            add(name, parent, prefix=prefix, template=[f"sc_{key}" for key in codes.split()])


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0010_part_card")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
