"""Разовый локальный ввод остатков по чеку 1130. Запуск из Import-1130.cmd."""

import json
import os
import re
import sys
from datetime import date
from decimal import Decimal
from getpass import getpass
from hashlib import sha256
from pathlib import Path

import windows

FP = "3813891289"
REF = "ЧИП и ДИП №1130 от 11.12.2026 ФД 62564 ФП " + FP
TOTAL = Decimal("16627.00")


def show(*values):
    sys.stdout.write(" ".join(map(str, values)) + "\n")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def load():
    data = (windows.ROOT / "imports" / "1130" / "items.json").read_bytes()
    check(
        sha256(data).hexdigest()
        == "5591571915982e1a611f70ac2c461919d49aa791d5a7108f5227e1e07913b9d5",
        "Файл товаров изменён. Распакуйте архив повторно.",
    )
    rows = json.loads(data)
    check(len(rows) == 80 and sum(r["quantity"] for r in rows) == 718, "Ошибка количества")
    check(
        all(Decimal(r["price"]) * r["quantity"] == Decimal(r["total"]) for r in rows),
        "Ошибка строки",
    )
    check(sum(Decimal(r["total"]) for r in rows) == TOTAL, "Ошибка суммы")
    return rows


def norm(s):
    return " ".join(s.casefold().split())


def match(row, parts):
    key, name, pkg = [norm(row[k]) for k in ("mpn", "name", "package")]
    candidates = []
    for p in parts:
        ids = {norm(x) for x in (p.mpn, p.article, p.sku, p.name.split(",")[0])}
        if name == norm(p.name) or (
            key
            and (
                key in ids or re.search(r"(?<![\w-])" + re.escape(key) + r"(?![\w-])", norm(p.name))
            )
        ):
            candidates.append(p)
    if not candidates:
        return None
    if len(candidates) == 1:
        p = candidates[0]
        if (
            p.is_active
            and p.unit.rstrip(".") == row["unit"]
            and (not p.package or norm(p.package) == pkg)
            and (not p.mpn or norm(p.mpn) == key)
            and (
                name == norm(p.name)
                or (key and key == norm(p.mpn) and pkg and pkg == norm(p.package))
            )
        ):
            show(f"Строка {row['no']} → {p.article} · {p.name}")
            return p
    show(f"\nСтрока {row['no']} · {row['name']} · {row['unit']}")
    choices = {}
    for p in candidates:
        allowed = p.is_active and p.unit.rstrip(".") == row["unit"]
        if allowed:
            choices[p.article] = p
        show(p.article, p.name, p.package, p.unit, "" if allowed else "(недоступно)")
    value = input(
        "Введите артикул совпавшей карточки, + для отдельной карточки или Enter для отмены: "
    ).strip()
    if value == "+":
        return None
    check(value in choices, "Совпадение не выбрано. Импорт отменён.")
    return choices[value]


def run(user, rows):
    from django.db import transaction
    from django.db.models import Q

    from apps.clients.selectors import service_main_warehouse
    from apps.trade.models import Purchase
    from apps.warehouse.models import Part, PartCategory, StockLot, StockMovement
    from apps.warehouse.services.catalog import create_part
    from apps.warehouse.services.stock import receive_opening

    check(
        user
        and user.is_active
        and user.has_perms(
            ["warehouse.add_part", "warehouse.add_stockmovement", "warehouse.view_part"]
        ),
        "Нужна активная учётная запись с правами на номенклатуру и ввод остатков.",
    )
    with transaction.atomic():
        wh = service_main_warehouse()
        wh = type(wh).objects.select_for_update().get(pk=wh.pk, is_active=True)
        if (
            StockMovement.objects.filter(document_ref__contains=FP).exists()
            or StockLot.objects.filter(source_ref__contains=FP).exists()
        ):
            show("Этот чек уже зарегистрирован. Повторный приход не выполнен.")
            return False
        check(
            not Purchase.objects.filter(
                Q(document_number__contains=FP)
                | Q(date=date(2026, 12, 11), document_number__contains="1130")
            ).exists(),
            "Найдена закупка по этому номеру. Проверьте её перед вводом остатков.",
        )
        cats = {
            name: PartCategory.objects.get(name=name, is_active=True)
            for name in {r["category"] for r in rows}
        }
        parts = list(
            Part.objects.only("sku", "article", "name", "mpn", "package", "unit", "is_active")
        )
        show("Склад:", wh.name, "· Владелец — сервис. Дата движения — сегодня.")
        show(REF, "\n80 строк · 707 деталей и 11 наборов · 16 627,00 руб.")
        show("Доставка 475 руб. вне склада. Касса и цены продажи не меняются.")
        plan = [(r, match(r, parts)) for r in rows]
        show("Новых карточек:", sum(p is None for r, p in plan), "· Партий:", len(plan))
        show(
            "Сверьте imports/1130/Check-1130.csv. Если чек уже был внесён вручную, отмените импорт."
        )
        if input("Введите 1130 для записи или Enter для отмены: ").strip() != "1130":
            show("Отменено. Изменений нет.")
            return False
        for r, p in plan:
            if p is None:
                p = create_part(
                    category=cats[r["category"]],
                    name=r["name"],
                    unit=r["unit"],
                    card={"component": {"mpn": r["mpn"], "package": r["package"]}},
                )
            receive_opening(
                part=p,
                warehouse=wh,
                quantity=str(r["quantity"]),
                unit_cost=r["price"],
                document_ref=REF,
                user=user,
                comment=f"{REF} · строка {r['no']}",
                note=r["name"],
            )
        actual = list(
            StockMovement.objects.filter(document_ref=REF, warehouse=wh, owner=None)
            .select_related("lot")
            .order_by("pk")
        )
        check(
            len(actual) == 80 and len({m.lot_id for m in actual}) == 80,
            "Ошибка числа партий",
        )
        check(
            all(
                m.quantity == r["quantity"] and m.lot.unit_cost == Decimal(r["price"])
                for m, r in zip(actual, rows, strict=True)
            ),
            "Ошибка проверки строк",
        )
        check(
            sum(m.quantity * m.lot.unit_cost for m in actual) == TOTAL,
            "Ошибка проверки себестоимости",
        )
    show("ГОТОВО. Записано 80 партий, 718 единиц на 16 627,00 руб. ФП", FP)
    return True


def main():
    rows = load()
    data = Path(os.environ["SC_DATA"]).resolve()
    port = int(os.environ["SC_DB_PORT"])
    check(1024 <= port <= 65535, "Проверьте порт базы")
    keys = windows.credentials(data, False)
    windows.backup(data)
    pg = Path(os.environ.get("PG_BIN") or data / "pgsql" / "bin").resolve()
    with windows.database(pg, data, port, keys, False):
        from django.db import connections

        try:
            windows.setup_app(data, keys, port, False)
            from django.contrib.auth import authenticate

            login = input("Логин Service Center [admin]: ").strip() or "admin"
            user = authenticate(username=login, password=getpass("Пароль Service Center: "))
            check(user is not None, "Вход не выполнен. Проверьте логин и пароль.")
            run(user, rows)
        finally:
            if os.environ.get("DJANGO_SETTINGS_MODULE") == "config.settings.windows":
                connections.close_all()


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as e:
        show(
            "Остановлено.",
            getattr(e, "detail", str(e))
            if isinstance(e, (ValueError, OSError)) or hasattr(e, "detail")
            else type(e).__name__,
        )
        sys.exit(1)
