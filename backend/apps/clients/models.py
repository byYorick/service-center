from django.db import models
from django.db.models import Q

from apps.common.models import TimeStampedModel


class ClientKind(models.TextChoices):
    PERSON = "person", "Частное лицо"
    ORGANIZATION = "organization", "Организация"


class WarehouseKind(models.TextChoices):
    SERVICE_MAIN = "service_main", "Основной склад сервиса"
    LOANER_FUND = "loaner_fund", "Подменный фонд"
    EXCHANGE_FUND = "exchange_fund", "Обменный фонд"
    CONSIGNMENT_ZONE = "consignment_zone", "Зона давальческих"
    CLIENT = "client", "Склад клиента"


class Client(TimeStampedModel):
    kind = models.CharField(
        "Вид",
        max_length=32,
        choices=ClientKind.choices,
        default=ClientKind.PERSON,
    )
    name = models.CharField("ФИО / наименование", max_length=255)
    phone = models.CharField("Телефон", max_length=32, blank=True, default="")
    social = models.CharField("Аккаунт в соцсетях", max_length=255, blank=True, default="")
    email = models.EmailField("Email", blank=True, default="")
    inn = models.CharField("ИНН", max_length=12, blank=True, default="")
    legal_address = models.TextField("Юридический адрес", blank=True, default="")
    note = models.TextField("Комментарий", blank=True, default="")
    skip_approval = models.BooleanField("Без согласования", default=False)
    is_active = models.BooleanField("Активен", default=True)

    class Meta:
        verbose_name = "Клиент"
        verbose_name_plural = "Клиенты"
        ordering = ("name",)
        indexes = [
            # Поиск клиентов по имени / телефону / ИНН (селектор search_clients).
            models.Index(fields=["name"], name="clients_client_name_idx"),
            models.Index(fields=["phone"], name="clients_client_phone_idx"),
            models.Index(fields=["social"], name="clients_client_social_idx"),
            models.Index(fields=["inn"], name="clients_client_inn_idx"),
        ]

    def __str__(self) -> str:
        return self.name


class Warehouse(TimeStampedModel):
    kind = models.CharField(
        "Вид",
        max_length=32,
        choices=WarehouseKind.choices,
    )
    client = models.ForeignKey(
        Client,
        on_delete=models.PROTECT,
        related_name="warehouses",
        verbose_name="Клиент",
        null=True,
        blank=True,
    )
    name = models.CharField("Наименование", max_length=255)
    code = models.CharField("Код", max_length=64, blank=True, default="")
    address = models.CharField("Адрес", max_length=512, blank=True, default="")
    barcode = models.CharField("Штрихкод", max_length=32, unique=True, blank=True, default="")
    is_active = models.BooleanField("Активен", default=True)

    class Meta:
        verbose_name = "Склад"
        verbose_name_plural = "Склады"
        ordering = ("kind", "name")
        indexes = [
            models.Index(fields=["barcode"], name="clients_wh_barcode_idx"),
        ]
        constraints = [
            # client заполнен тогда и только тогда, когда kind = client.
            models.CheckConstraint(
                condition=(
                    (Q(kind=WarehouseKind.CLIENT) & Q(client__isnull=False))
                    | (~Q(kind=WarehouseKind.CLIENT) & Q(client__isnull=True))
                ),
                name="warehouse_client_iff_kind_client",
            ),
            # Склады сервиса — единственные экземпляры своего вида.
            models.UniqueConstraint(
                fields=["kind"],
                condition=~Q(kind=WarehouseKind.CLIENT),
                name="unique_service_warehouse_kind",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class Device(TimeStampedModel):
    client = models.ForeignKey(
        Client,
        on_delete=models.PROTECT,
        related_name="devices",
        verbose_name="Клиент",
    )
    site = models.ForeignKey(
        Warehouse,
        on_delete=models.PROTECT,
        related_name="devices",
        verbose_name="Объект эксплуатации",
        null=True,
        blank=True,
    )
    equipment_model = models.ForeignKey(
        "equipment.EquipmentModel",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    equipment_revision = models.ForeignKey(
        "equipment.EquipmentRevision",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    kind = models.CharField("Тип", max_length=128)
    brand = models.CharField("Бренд", max_length=128, blank=True, default="")
    model = models.CharField("Модель", max_length=128, blank=True, default="")
    serial_number = models.CharField("Серийный номер", max_length=128, blank=True, default="")
    note = models.TextField("Комментарий", blank=True, default="")
    is_active = models.BooleanField("Активен", default=True)

    class Meta:
        verbose_name = "Оборудование"
        verbose_name_plural = "Оборудование"
        ordering = ("brand", "model", "serial_number")
        indexes = [
            # Поиск оборудования по серийному номеру.
            models.Index(fields=["serial_number"], name="clients_device_serial_idx"),
        ]

    def __str__(self) -> str:
        parts = [self.kind, self.brand, self.model, self.serial_number]
        return " ".join(p for p in parts if p).strip() or f"Device #{self.pk}"
