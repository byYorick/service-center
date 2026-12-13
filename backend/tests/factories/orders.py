from decimal import Decimal

import factory
from django.utils import timezone

from apps.orders.models import (
    OrderPart,
    OrderStatus,
    OrderUrgency,
    OrderWork,
    RepairOrder,
    StatusChange,
)
from apps.quality.models import TestTemplate as QualityTemplate
from apps.quality.services import protocols
from tests.factories.catalogs import ClientFactory, DeviceFactory, WorkTypeFactory
from tests.factories.users import UserFactory, make_admin
from tests.factories.warehouse import StockLotFactory, service_main_warehouse


class RepairOrderFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = RepairOrder
        skip_postgeneration_save = True

    number = factory.Sequence(lambda n: f"2099-{n:05d}")
    client = factory.SubFactory(ClientFactory)
    device = factory.SubFactory(
        DeviceFactory,
        client=factory.SelfAttribute("..client"),
    )
    status = OrderStatus.ACCEPTED
    closure_type = ""
    receptionist = factory.SubFactory(UserFactory)
    technician = None
    accepted_at = factory.LazyFunction(timezone.now)
    promised_at = None
    closed_at = None
    defect_declared = "Не включается"
    completeness = "Блок питания"
    appearance = "Царапины"
    diagnosis = ""
    urgency = OrderUrgency.NORMAL
    estimate = None
    discount = Decimal("0.00")
    warranty_days = 30
    barcode = factory.LazyAttribute(lambda o: "")
    issued_with_debt = False
    warranty_of = None

    @factory.post_generation
    def assign_barcode(self, create, extracted, **kwargs):
        if not create:
            return
        if not self.barcode:
            # Уникальный код до unique=True на barcode (BR-48); не оставляем "".
            self.barcode = f"1{self.pk:011d}"
            self.save(update_fields=["barcode", "updated_at"])


class StatusChangeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = StatusChange

    order = factory.SubFactory(RepairOrderFactory)
    from_status = ""
    to_status = OrderStatus.ACCEPTED
    user = factory.SubFactory(UserFactory)
    comment = ""


class OrderWorkFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = OrderWork

    order = factory.SubFactory(RepairOrderFactory)
    work_type = factory.SubFactory(WorkTypeFactory)
    quantity = Decimal("1")
    price = Decimal("500.00")
    performer = None
    discount = Decimal("0.00")


class OrderPartFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = OrderPart

    order = factory.SubFactory(RepairOrderFactory)
    lot = factory.SubFactory(StockLotFactory)
    quantity = Decimal("1")
    price = Decimal("100.00")
    unit_cost = Decimal("50.00")
    is_consignment = False
    warehouse = factory.LazyFunction(service_main_warehouse)


def record_passed_quality(order: RepairOrder) -> None:
    template = QualityTemplate.objects.get(code="basic", version=1)
    protocols.record_protocol(
        order=order,
        user=make_admin(),
        template=template,
        results=[{"item_code": item["code"], "status": "pass"} for item in template.items],
    )
