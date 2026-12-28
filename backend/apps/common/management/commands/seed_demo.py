"""Наполнение демо-данными для ручной проверки UI (dev).

Номенклатура — из фикстуры ZIP (`warehouse/data/zip_parts_catalog.json`).

Запуск:
  python manage.py seed_demo
  python manage.py seed_demo --force   # добавить ещё один набор поверх
"""

from __future__ import annotations

import random
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.roles import (
    ROLE_ADMIN,
    ROLE_RECEPTIONIST,
    ROLE_STOREKEEPER,
    ROLE_TECHNICIAN,
)
from apps.accounts.services.users import create_user
from apps.clients.models import Client, ClientKind, WarehouseKind
from apps.clients.services import clients as clients_service
from apps.clients.services import devices as devices_service
from apps.clients.services import warehouses as warehouses_service
from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import PaymentKind, PaymentMethod
from apps.finance.services import payments as payments_service
from apps.loaners.models import LoanerOrigin
from apps.loaners.services import fund as fund_service
from apps.loaners.services import issues as issues_service
from apps.orders.models import OrderStatus, OrderUrgency
from apps.orders.services import orders as orders_service
from apps.orders.services import parts as parts_service
from apps.orders.services import work_types as work_types_service
from apps.orders.services import works as works_service
from apps.quality.models import ResultOutcome
from apps.quality.selectors import current_templates
from apps.quality.services import protocols
from apps.trade.models import Supplier
from apps.trade.services import purchases as purchases_service
from apps.trade.services import sales as sales_service
from apps.trade.services import suppliers as suppliers_service
from apps.trade.services.purchases import PurchaseItemInput
from apps.warehouse.models import LotCondition, Part, PartCategory
from apps.warehouse.services import consignment as consignment_service
from apps.warehouse.zip_catalog import ensure_zip_catalog

SEED_TAG = "seed_demo"
_DEFAULT_PASSWORD = "password123"

_LEGACY_DEMO_CATEGORIES = (
    "Экраны",
    "Клавиатуры",
    "Аккумуляторы",
    "Шлейфы",
    "Разъёмы",
    "Кулеры",
    "SSD",
    "RAM",
    "Корпуса",
    "Термопаста",
    "Чистка",
    "Клеи",
    "Зарядки",
    "Камеры",
    "Динамики",
    "Тачпады",
    "Материнки",
    "Видеокарты",
)

_WORK_TYPES: list[tuple[str, str, str]] = [
    ("Диагностика", "Диагностика кофейного автомата", "2500.00"),
    ("Диагностика", "Диагностика платёжной системы", "1500.00"),
    ("Чистка", "Чистка УЗК / заварочного блока", "3000.00"),
    ("Чистка", "Чистка миксеров и тракта", "2200.00"),
    ("Замена", "Замена бойлера", "3500.00"),
    ("Замена", "Замена кофемолки", "2800.00"),
    ("Замена", "Замена основной платы", "4000.00"),
    ("Замена", "Замена УЗК", "4500.00"),
    ("Замена", "Замена помпы ULKA", "1800.00"),
    ("Замена", "Замена купюроприёмника", "2500.00"),
    ("Замена", "Замена монетника", "2000.00"),
    ("Замена", "Замена клапанов / блока клапанов", "2200.00"),
    ("Настройка", "Калибровка дозаторов", "1500.00"),
    ("Настройка", "Настройка KitPos / телеметрии", "2000.00"),
    ("ПО", "Обновление прошивки", "1800.00"),
    ("Прочее", "Выезд инженера", "1500.00"),
    ("Прочее", "Срочный ремонт (надбавка)", "1000.00"),
    ("Прочее", "Консервация / упаковка узла", "500.00"),
]

_DEVICE_KINDS = [
    ("Кофейный автомат", "Saeco", "G-250"),
    ("Кофейный автомат", "Saeco", "G-500"),
    ("Кофейный автомат", "Saeco", "G-546"),
    ("Кофейный автомат", "Saeco", "G-546D"),
    ("Кофейный автомат", "Saeco", "G-23"),
    ("Кофейный автомат", "Saeco", "G-826"),
    ("Кофейный автомат", "Jetinno", "JL22"),
    ("Кофейный автомат", "Jetinno", "JL300"),
    ("Платёжный терминал", "CashCode", "BT-10"),
    ("Платёжный терминал", "CashCode", "BT-11"),
]

_FIRST_NAMES = [
    "Иван",
    "Мария",
    "Алексей",
    "Елена",
    "Дмитрий",
    "Ольга",
    "Сергей",
    "Анна",
    "Павел",
    "Наталья",
    "Андрей",
    "Екатерина",
    "Никита",
    "Юлия",
    "Роман",
]
_LAST_NAMES = [
    "Иванов",
    "Петрова",
    "Сидоров",
    "Козлова",
    "Смирнов",
    "Васильева",
    "Морозов",
    "Новикова",
    "Фёдоров",
    "Волкова",
    "Алексеев",
    "Лебедева",
    "Семёнов",
    "Егорова",
    "Павлов",
]
_ORGS = [
    "ООО Вендинг Плюс",
    "АО КофеТочка",
    "ИП Орлов",
    "ООО АвтоматСервис",
    "ООО Сnack&Coffee",
    "АО РитейлНапитки",
    "ООО Склад-24",
    "ИП Кузнецов",
]


class Command(BaseCommand):
    help = "Создаёт демо-данные на номенклатуре ZIP (каталог, склад, заказы, оплаты)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--force",
            action="store_true",
            help="Создать данные даже если маркер seed_demo уже есть",
        )
        parser.add_argument(
            "--clients",
            type=int,
            default=40,
            help="Сколько клиентов создать (по умолчанию 40)",
        )
        parser.add_argument(
            "--orders",
            type=int,
            default=50,
            help="Сколько заказ-нарядов создать (по умолчанию 50)",
        )
        parser.add_argument(
            "--fixture",
            type=Path,
            default=None,
            help="Путь к JSON-фикстуре ZIP (по умолчанию встроенная)",
        )

    def handle(self, *args, **options) -> None:
        force: bool = options["force"]
        n_clients: int = max(5, options["clients"])
        n_orders: int = max(10, options["orders"])
        fixture: Path | None = options["fixture"]

        if Supplier.objects.filter(note=SEED_TAG).exists() and not force:
            self.stdout.write(
                self.style.WARNING(
                    "Демо-данные уже есть (поставщики с пометкой seed_demo). "
                    "Передайте --force, чтобы добавить ещё один набор."
                )
            )
            return

        rng = random.Random(42 if not force else timezone.now().timestamp())
        suffix = "" if not force else f"-{timezone.now().strftime('%H%M%S')}"

        with transaction.atomic():
            deactivated = self._deactivate_legacy_demo_catalog()
            if deactivated:
                self.stdout.write(f"  деактивировано устаревших DEMO-позиций: {deactivated}")

            users = self._ensure_users()
            admin = users["admin"]
            receptionist = users["receptionist"]
            storekeeper = users["storekeeper"]
            technicians = users["technicians"]

            categories, parts = self._seed_catalog(fixture=fixture)
            work_types = self._seed_work_types(suffix=suffix)
            suppliers = self._seed_suppliers(suffix=suffix)
            self._seed_purchases(
                suppliers=suppliers,
                parts=parts,
                user=storekeeper,
                rng=rng,
                suffix=suffix,
            )
            clients = self._seed_clients(
                n=n_clients,
                parts=parts,
                user=storekeeper,
                rng=rng,
                suffix=suffix,
            )
            orders = self._seed_orders(
                n=n_orders,
                clients=clients,
                parts=parts,
                work_types=work_types,
                technicians=technicians,
                receptionist=receptionist,
                admin=admin,
                rng=rng,
            )
            loaners = self._seed_loaners(parts=parts, user=storekeeper, suffix=suffix)
            self._seed_loaner_issues(
                orders=orders,
                loaners=loaners,
                user=receptionist,
                rng=rng,
            )
            self._seed_sales(
                clients=clients,
                parts=parts,
                user=storekeeper,
                rng=rng,
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Готово: "
                f"категорий={len(categories)}, номенклатура={len(parts)}, "
                f"виды работ={len(work_types)}, клиенты={len(clients)}, "
                f"заказы≈{n_orders}, подмены={len(loaners)}. "
                f"Логины: admin / receptionist / technician / storekeeper "
                f"(пароль {_DEFAULT_PASSWORD})."
            )
        )

    def _deactivate_legacy_demo_catalog(self) -> int:
        """Старые ноутбучные DEMO-* нельзя удалить из‑за партий — только деактивируем."""
        qs = Part.objects.filter(article__startswith="DEMO-", is_active=True)
        count = qs.count()
        if count:
            qs.update(is_active=False)
        PartCategory.objects.filter(name__in=_LEGACY_DEMO_CATEGORIES, is_active=True).update(
            is_active=False
        )
        return count

    def _ensure_users(self) -> dict:
        specs = [
            ("admin", ROLE_ADMIN, "Администратор"),
            ("receptionist", ROLE_RECEPTIONIST, "Приёмщик Демо"),
            ("storekeeper", ROLE_STOREKEEPER, "Кладовщик Демо"),
            ("technician", ROLE_TECHNICIAN, "Мастер Иванов"),
            ("technician2", ROLE_TECHNICIAN, "Мастер Петров"),
            ("technician3", ROLE_TECHNICIAN, "Мастер Сидорова"),
        ]
        by_name: dict[str, User] = {}
        for username, role, full_name in specs:
            user = User.objects.filter(username=username).first()
            if user is None:
                user = create_user(
                    username=username,
                    password=_DEFAULT_PASSWORD,
                    full_name=full_name,
                    phone=f"+7900{abs(hash(username)) % 10_000_000:07d}"[:12],
                    role=role,
                )
                self.stdout.write(f"  + пользователь: {username}")
            by_name[username] = user
        return {
            "admin": by_name["admin"],
            "receptionist": by_name["receptionist"],
            "storekeeper": by_name["storekeeper"],
            "technicians": [
                by_name["technician"],
                by_name["technician2"],
                by_name["technician3"],
            ],
        }

    def _seed_catalog(self, *, fixture: Path | None) -> tuple[dict[str, PartCategory], list[Part]]:
        categories, parts, stats = ensure_zip_catalog(
            fixture_path=fixture,
            # Проставляем демо-цены и мин. остаток для закупок/UI.
            update_existing=True,
            update_price_and_min_stock=True,
            sale_price=None,
            min_stock="2",
        )
        self.stdout.write(
            "  каталог ZIP: "
            f"{len(parts)} позиций "
            f"(создано={stats['created_parts']}, обновлено={stats['updated_parts']})"
        )
        return categories, parts

    def _seed_work_types(self, *, suffix: str) -> list:
        from apps.orders.models import WorkType

        created = []
        for category, name, price in _WORK_TYPES:
            label = f"{name}{suffix}" if suffix else name
            wt = WorkType.objects.filter(name=label).first()
            if wt is None:
                wt = work_types_service.create_work_type(
                    name=label,
                    price=price,
                    default_duration=60,
                    category=category,
                )
            created.append(wt)
        self.stdout.write(f"  виды работ: {len(created)}")
        return created

    def _seed_suppliers(self, *, suffix: str) -> list[Supplier]:
        names = [
            f"ООО ЗИП-Поставка{suffix}",
            f"ИП АвтоматДеталь{suffix}",
            f"АО ВендингОпт{suffix}",
            f"ООО КофеЗапчасть{suffix}",
            f"JetParts Supply{suffix}",
        ]
        result: list[Supplier] = []
        for i, name in enumerate(names):
            existing = Supplier.objects.filter(name=name).first()
            if existing is not None:
                result.append(existing)
                continue
            result.append(
                suppliers_service.create_supplier(
                    name=name,
                    phone=f"+7903111{i:04d}",
                    contact_person=f"Менеджер {i + 1}",
                    note=SEED_TAG,
                )
            )
        self.stdout.write(f"  поставщики: {len(result)}")
        return result

    def _seed_purchases(
        self,
        *,
        suppliers: list[Supplier],
        parts: list[Part],
        user: User,
        rng: random.Random,
        suffix: str,
    ) -> None:
        # Несколько приходов, чтобы покрыть большую часть каталога остатками.
        batch_size = 40
        batches = max(3, (len(parts) + batch_size - 1) // batch_size)
        posted = 0
        for batch in range(batches):
            chunk = parts[batch * batch_size : (batch + 1) * batch_size]
            if not chunk:
                break
            items = [
                PurchaseItemInput(
                    part=part,
                    condition=LotCondition.NEW,
                    quantity=str(rng.randint(3, 20)),
                    unit_cost=str(
                        (Decimal(part.sale_price) * Decimal("0.55")).quantize(Decimal("0.01"))
                    ),
                    sale_price=str(part.sale_price),
                )
                for part in chunk
            ]
            purchase = purchases_service.create_draft(
                supplier=suppliers[batch % len(suppliers)],
                user=user,
                items=items,
                document_number=f"ПН-ZIP-{batch + 1}{suffix}",
                comment=SEED_TAG,
            )
            purchases_service.post(purchase=purchase, user=user)
            posted += 1
        self.stdout.write(f"  приходы от поставщиков: {posted} проведено")

    def _seed_clients(
        self,
        *,
        n: int,
        parts: list[Part],
        user: User,
        rng: random.Random,
        suffix: str,
    ) -> list[Client]:
        clients: list[Client] = []
        for i in range(n):
            if i % 5 == 0:
                name = f"{_ORGS[i % len(_ORGS)]}{suffix} #{i + 1}"
                client = clients_service.create_client(
                    kind=ClientKind.ORGANIZATION,
                    name=name,
                    phone=f"+7905{1000000 + i:07d}"[:12],
                    email=f"org{i}{suffix.replace('-', '')}@example.com",
                    inn=f"{7700000000 + i:010d}",
                    legal_address=f"г. Москва, ул. Примерная, д. {i + 1}",
                    note=SEED_TAG,
                )
            else:
                fn = _FIRST_NAMES[i % len(_FIRST_NAMES)]
                ln = _LAST_NAMES[(i * 3) % len(_LAST_NAMES)]
                client = clients_service.create_client(
                    kind=ClientKind.PERSON,
                    name=f"{ln} {fn}{suffix}",
                    phone=f"+7906{2000000 + i:07d}"[:12],
                    social=f"@client{i}{suffix.replace('-', '')}" if i % 2 else "",
                    email=f"client{i}{suffix.replace('-', '')}@mail.test",
                    note=SEED_TAG,
                )
            wh = warehouses_service.create_warehouse(
                kind=WarehouseKind.CLIENT,
                name="Точка / склад клиента",
                client=client,
                code=f"C{client.pk}",
                address="по адресу клиента",
            )
            for d in range(rng.randint(1, 3)):
                kind, brand, model = _DEVICE_KINDS[(i + d) % len(_DEVICE_KINDS)]
                devices_service.create_device(
                    client=client,
                    kind=kind,
                    brand=brand,
                    model=model,
                    serial_number=f"SN{client.pk:04d}{d}",
                    site=wh if d == 0 else None,
                    note=SEED_TAG,
                )
            if i % 4 == 0:
                sample = rng.sample(parts, k=min(3, len(parts)))
                consignment_service.receive_from_client(
                    client=client,
                    warehouse=wh,
                    user=user,
                    document_number=f"ДАВ-{client.pk}",
                    comment=SEED_TAG,
                    items=[
                        {
                            "part": p,
                            "quantity": str(rng.randint(1, 3)),
                            "client_unit_price": str(p.sale_price),
                            "condition": LotCondition.USED,
                        }
                        for p in sample
                    ],
                )
            clients.append(client)
        self.stdout.write(f"  клиенты: {len(clients)} (+склады/устройства/давальческие)")
        return clients

    def _seed_orders(
        self,
        *,
        n: int,
        clients: list[Client],
        parts: list[Part],
        work_types: list,
        technicians: list[User],
        receptionist: User,
        admin: User,
        rng: random.Random,
    ) -> list:
        defects = [
            "Не готовит кофе / ошибка заваривания",
            "Нет нагрева бойлера",
            "Не принимает купюры",
            "Не принимает монеты",
            "Ошибка УЗК / поршень",
            "Утечка воды",
            "Не выдаёт стакан",
            "Нет связи / телеметрия",
            "Шум / скрежет кофемолки",
            "Ошибка миксера / растворимых",
        ]
        status_paths: list[list[str]] = [
            [],
            [OrderStatus.DIAGNOSTICS],
            [OrderStatus.DIAGNOSTICS, OrderStatus.APPROVAL],
            [
                OrderStatus.DIAGNOSTICS,
                OrderStatus.APPROVAL,
                OrderStatus.AWAITING_PARTS,
            ],
            [
                OrderStatus.DIAGNOSTICS,
                OrderStatus.APPROVAL,
                OrderStatus.IN_REPAIR,
            ],
            [
                OrderStatus.DIAGNOSTICS,
                OrderStatus.APPROVAL,
                OrderStatus.IN_REPAIR,
                OrderStatus.QUALITY_CHECK,
                OrderStatus.READY,
            ],
            [
                OrderStatus.DIAGNOSTICS,
                OrderStatus.APPROVAL,
                OrderStatus.IN_REPAIR,
                OrderStatus.QUALITY_CHECK,
                OrderStatus.READY,
                OrderStatus.ISSUED,
            ],
            [OrderStatus.DIAGNOSTICS, OrderStatus.IRREPARABLE],
            [OrderStatus.DECLINED],
        ]
        orders = []
        quality_template = current_templates().get(code="basic")
        for i in range(n):
            client = clients[i % len(clients)]
            device = client.devices.filter(is_active=True).order_by("id").first()
            if device is None:
                continue
            tech = technicians[i % len(technicians)]
            order = orders_service.create(
                client=client,
                device=device,
                defect_declared=defects[i % len(defects)],
                receptionist=receptionist,
                completeness="ключи, инструкция" if i % 2 == 0 else "без комплекта",
                appearance="следы эксплуатации",
                urgency=OrderUrgency.URGENT if i % 7 == 0 else OrderUrgency.NORMAL,
                promised_at=timezone.now() + timedelta(days=rng.randint(1, 10)),
                estimate=str(Decimal(rng.randint(30, 120) * 100)),
                technician=tech,
                diagnosis="требуется разборка узла" if i % 3 == 0 else "",
            )
            wt_sample = rng.sample(work_types, k=min(rng.randint(1, 3), len(work_types)))
            for wt in wt_sample:
                works_service.add_work(
                    order=order,
                    work_type=wt,
                    user=tech,
                    quantity="1",
                )
            if i % 2 == 0 and parts:
                part = parts[i % len(parts)]
                try:
                    parts_service.add_part(
                        order=order,
                        part=part,
                        quantity="1",
                        user=tech,
                        price=str(part.sale_price),
                    )
                except BusinessRuleViolation:
                    pass

            path = status_paths[i % len(status_paths)]
            for to_status in path:
                if to_status == OrderStatus.ISSUED:
                    from apps.orders import selectors as order_selectors

                    money = order_selectors.order_money(order=order)
                    if money.debt > 0 and i % 11 != 0:
                        payments_service.pay_order(
                            order=order,
                            amount=str(money.debt),
                            method=PaymentMethod.CASH if i % 2 == 0 else PaymentMethod.CARD,
                            kind=PaymentKind.FINAL,
                            user=receptionist,
                            comment=SEED_TAG,
                        )
                        orders_service.transition(
                            order=order,
                            to_status=to_status,
                            user=receptionist,
                            comment="Демо-выдача",
                        )
                    elif money.debt > 0 and i % 11 == 0:
                        payments_service.pay_order(
                            order=order,
                            amount=str((money.debt / 2).quantize(Decimal("0.01"))),
                            method=PaymentMethod.CASH,
                            kind=PaymentKind.ADVANCE,
                            user=receptionist,
                            comment=SEED_TAG,
                        )
                        try:
                            orders_service.transition(
                                order=order,
                                to_status=to_status,
                                user=admin,
                                comment="Демо выдача с долгом",
                                issued_with_debt=True,
                            )
                        except BusinessRuleViolation:
                            pass
                    else:
                        orders_service.transition(
                            order=order,
                            to_status=to_status,
                            user=receptionist,
                            comment="Демо-выдача",
                        )
                else:
                    orders_service.transition(
                        order=order,
                        to_status=to_status,
                        user=tech if to_status != OrderStatus.DECLINED else receptionist,
                        comment=f"Демо → {to_status}",
                    )
                order.refresh_from_db()
                if to_status == OrderStatus.QUALITY_CHECK:
                    protocols.record_protocol(
                        order=order,
                        user=tech,
                        template=quality_template,
                        results=[
                            {"item_code": item["code"], "status": ResultOutcome.PASS}
                            for item in quality_template.items
                        ],
                    )

            if order.status not in (OrderStatus.ISSUED, OrderStatus.DECLINED) and i % 5 == 0:
                from apps.orders import selectors as order_selectors

                money = order_selectors.order_money(order=order)
                if money.debt > Decimal("500"):
                    try:
                        payments_service.pay_order(
                            order=order,
                            amount="500.00",
                            method=PaymentMethod.CASH,
                            kind=PaymentKind.ADVANCE,
                            user=receptionist,
                            comment=SEED_TAG,
                        )
                    except BusinessRuleViolation:
                        pass

            orders.append(order)
        self.stdout.write(f"  заказы: {len(orders)}")
        return orders

    def _seed_loaners(self, *, parts: list[Part], user: User, suffix: str) -> list:
        created = []
        for i, part in enumerate(parts[:12]):
            item = fund_service.create_item(
                part=part,
                inventory_no=f"ПФ-{i + 1:03d}{suffix}",
                exchange_price=str(Decimal(part.sale_price) * 2),
                acquired_cost=str(
                    (Decimal(part.sale_price) * Decimal("0.4")).quantize(Decimal("0.01"))
                ),
                origin=LoanerOrigin.PURCHASE,
                user=user,
                serial_number=f"LN{i + 1:05d}",
                condition=LotCondition.USED if i % 2 else LotCondition.NEW,
            )
            created.append(item)
        self.stdout.write(f"  подменный фонд: {len(created)}")
        return created

    def _seed_loaner_issues(
        self,
        *,
        orders: list,
        loaners: list,
        user: User,
        rng: random.Random,
    ) -> None:
        if not loaners:
            return
        open_orders = [
            o
            for o in orders
            if o.status
            in (
                OrderStatus.IN_REPAIR,
                OrderStatus.AWAITING_PARTS,
                OrderStatus.APPROVAL,
                OrderStatus.READY,
            )
        ]
        issued = 0
        for order, item in zip(open_orders[:6], loaners, strict=False):
            try:
                issues_service.issue(
                    order=order,
                    item=item,
                    deposit_amount="0.00" if issued % 2 == 0 else "3000.00",
                    due_date=(timezone.now() + timedelta(days=rng.randint(3, 14))).date(),
                    user=user,
                    method=PaymentMethod.CASH,
                )
                issued += 1
            except BusinessRuleViolation:
                continue
        self.stdout.write(f"  выдачи подмен: {issued}")

    def _seed_sales(
        self,
        *,
        clients: list[Client],
        parts: list[Part],
        user: User,
        rng: random.Random,
    ) -> None:
        posted = 0
        for i in range(8):
            sale = sales_service.create_draft(
                user=user,
                client=clients[i % len(clients)],
                comment=SEED_TAG,
            )
            for part in rng.sample(parts, k=min(2, len(parts))):
                try:
                    sales_service.add_item(
                        sale=sale,
                        part=part,
                        quantity="1",
                        price=str(part.sale_price),
                    )
                except BusinessRuleViolation:
                    continue
            if sale.items.exists():
                try:
                    sales_service.post(sale=sale, user=user)
                    posted += 1
                except BusinessRuleViolation:
                    pass
        self.stdout.write(f"  продажи: {posted} проведено")
