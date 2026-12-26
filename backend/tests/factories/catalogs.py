import factory

from apps.clients.models import Client, ClientKind, Device, Warehouse, WarehouseKind
from apps.orders.models import WorkType
from apps.trade.models import Supplier
from apps.warehouse.models import Part, PartCategory


class ClientFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Client

    kind = ClientKind.PERSON
    name = factory.Sequence(lambda n: f"Клиент {n}")
    phone = factory.Sequence(lambda n: f"+7900123{n:04d}")
    social = ""
    email = ""
    inn = ""
    legal_address = ""
    note = ""
    skip_approval = False
    is_active = True


class OrganizationFactory(ClientFactory):
    kind = ClientKind.ORGANIZATION
    name = factory.Sequence(lambda n: f"ООО Организация {n}")
    inn = factory.Sequence(lambda n: f"{7700000000 + n:010d}")


class WarehouseFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Warehouse
        skip_postgeneration_save = True

    kind = WarehouseKind.CLIENT
    client = factory.SubFactory(ClientFactory)
    name = factory.Sequence(lambda n: f"Склад клиента {n}")
    code = factory.Sequence(lambda n: f"CL{n}")
    address = ""
    is_active = True
    barcode = ""

    @factory.post_generation
    def assign_barcode(self, create, extracted, **kwargs):
        if not create:
            return
        if not self.barcode:
            self.barcode = f"4{self.pk:011d}"
            self.save(update_fields=["barcode", "updated_at"])


class DeviceFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Device

    client = factory.SubFactory(ClientFactory)
    site = None
    kind = "Ноутбук"
    brand = "Lenovo"
    model = factory.Sequence(lambda n: f"T{n}")
    serial_number = factory.Sequence(lambda n: f"SN{n:06d}")
    note = ""
    is_active = True


class PartCategoryFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = PartCategory

    name = factory.Sequence(lambda n: f"Категория {n}")
    parent = None
    is_active = True


class PartFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Part

    category = factory.SubFactory(PartCategoryFactory)
    article = factory.Sequence(lambda n: f"ART-{n:05d}")
    name = factory.Sequence(lambda n: f"Запчасть {n}")
    unit = "шт"
    sale_price = "100.00"
    min_stock = "0"
    is_active = True


class WorkTypeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = WorkType

    name = factory.Sequence(lambda n: f"Работа {n}")
    price = "500.00"
    default_duration = 60
    category = "Ремонт"
    is_active = True


class SupplierFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Supplier

    name = factory.Sequence(lambda n: f"Поставщик {n}")
    phone = factory.Sequence(lambda n: f"+7900987{n:04d}")
    contact_person = ""
    note = ""
    is_active = True
