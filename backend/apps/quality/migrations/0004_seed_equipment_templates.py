from django.db import migrations


def _item(code, label, **flags):
    return {
        "code": code,
        "label": label,
        "required": True,
        "needs_measurement": flags.get("needs_measurement", False),
        "needs_mode": flags.get("needs_mode", False),
        "needs_load": flags.get("needs_load", False),
        "needs_duration": flags.get("needs_duration", False),
    }


TEMPLATES = (
    (
        "inverter",
        "Проверка инвертора",
        "Инвертор",
        [
            _item("visual", "Осмотр после ремонта"),
            _item("no_load", "Работа без нагрузки", needs_mode=True),
            _item(
                "load",
                "Работа под нагрузкой",
                needs_load=True,
                needs_duration=True,
                needs_measurement=True,
            ),
            _item("protect", "Срабатывание защиты"),
        ],
    ),
    (
        "ups",
        "Проверка ИБП",
        "ИБП",
        [
            _item("visual", "Осмотр после ремонта"),
            _item("transfer", "Переход на батарею", needs_duration=True),
            _item(
                "battery",
                "Работа от батареи",
                needs_load=True,
                needs_duration=True,
                needs_measurement=True,
            ),
            _item("indication", "Индикация и сигналы"),
        ],
    ),
    (
        "power-station",
        "Проверка зарядной станции",
        "Зарядная станция",
        [
            _item("visual", "Осмотр после ремонта"),
            _item("charge", "Режим заряда", needs_mode=True),
            _item("outputs", "Выходы под нагрузкой", needs_measurement=True, needs_load=True),
            _item("indication", "Индикация"),
        ],
    ),
    (
        "power-supply",
        "Проверка блока питания",
        "Блок питания",
        [
            _item("visual", "Осмотр после ремонта"),
            _item("voltage", "Выходное напряжение", needs_measurement=True),
            _item("ripple", "Пульсации", needs_measurement=True),
            _item("load", "Работа под нагрузкой", needs_load=True, needs_duration=True),
        ],
    ),
)


def seed_equipment_templates(apps, schema_editor):
    template = apps.get_model("quality", "TestTemplate")
    alias = schema_editor.connection.alias
    for code, name, kind, items in TEMPLATES:
        template.objects.using(alias).get_or_create(
            code=code,
            version=1,
            defaults={"name": name, "equipment_kind": kind, "items": items},
        )


class Migration(migrations.Migration):
    dependencies = [("quality", "0003_testtemplate_equipment_kind")]
    operations = [migrations.RunPython(seed_equipment_templates, migrations.RunPython.noop)]
