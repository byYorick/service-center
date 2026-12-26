from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.models import DocumentModel, TimeStampedModel
from apps.warehouse.component_models import (
    Attachment as Attachment,
)
from apps.warehouse.component_models import (
    Manufacturer as Manufacturer,
)
from apps.warehouse.component_models import (
    ParameterKind as ParameterKind,
)
from apps.warehouse.component_models import (
    PartMarking as PartMarking,
)
from apps.warehouse.component_models import (
    PartParameterDefinition as PartParameterDefinition,
)
from apps.warehouse.component_models import (
    PartParameterValue as PartParameterValue,
)
from apps.warehouse.repair_catalog_models import PartAlternative as PartAlternative
from apps.warehouse.repair_catalog_models import RepairKit as RepairKit
from apps.warehouse.repair_catalog_models import RepairKitItem as RepairKitItem

# Партии, движения и инвентаризация — слой 04. Остаток на модели не хранится (AR-10, BR-01).


class LotCondition(models.TextChoices):
    NEW = "new", "Новая"
    USED = "used", "Б/У"
    REFURBISHED = "refurbished", "Восстановленная"


class LotSource(models.TextChoices):
    PURCHASE = "purchase", "Закупка"
    TEARDOWN = "teardown", "Разборка"
    EXCHANGE = "exchange", "Обмен"
    LOANER = "loaner", "Подменный фонд"
    CLIENT = "client", "Клиент"
    OPENING = "opening", "Ввод остатков"


class MovementKind(models.TextChoices):
    PURCHASE_IN = "purchase_in", "Приход от поставщика"
    TRANSFER_OUT = "transfer_out", "Перемещение: расход"
    TRANSFER_IN = "transfer_in", "Перемещение: приход"
    ORDER_OUT = "order_out", "Списание в заказ"
    ORDER_RETURN = "order_return", "Возврат из заказа"
    SALE_OUT = "sale_out", "Продажа"
    SALE_RETURN = "sale_return", "Возврат от покупателя"
    TEARDOWN_IN = "teardown_in", "Приход с разборки"
    TEARDOWN_OUT = "teardown_out", "Списание донора"
    WRITE_OFF = "write_off", "Списание"
    INVENTORY_ADJUST = "inventory_adjust", "Корректировка инвентаризации"
    CLIENT_IN = "client_in", "Приход давальческой / смена владельца +"
    CLIENT_OUT = "client_out", "Расход давальческой / смена владельца −"
    OPENING_IN = "opening_in", "Ввод остатков"


class InventoryStatus(models.TextChoices):
    DRAFT = "draft", "Черновик"
    POSTED = "posted", "Проведена"


class ArticleSequence(models.Model):
    prefix = models.CharField(max_length=32, unique=True)
    last_number = models.PositiveBigIntegerField(default=0)


class PartCategory(TimeStampedModel):
    prefix = models.CharField(max_length=32, blank=True, default="")
    template = models.JSONField(default=list, blank=True)
    name = models.CharField("Наименование", max_length=255)
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="children",
        verbose_name="Родительская категория",
        null=True,
        blank=True,
    )
    is_active = models.BooleanField("Активна", default=True)

    class Meta:
        verbose_name = "Категория номенклатуры"
        verbose_name_plural = "Категории номенклатуры"
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name


class PartVendorCode(models.Model):
    part = models.ForeignKey("Part", related_name="vendor_codes", on_delete=models.CASCADE)
    supplier = models.ForeignKey("trade.Supplier", on_delete=models.PROTECT)
    vendor_sku = models.CharField(max_length=128)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("supplier", "vendor_sku"), name="unique_part_vendor_sku"
            )
        ]


class Part(TimeStampedModel):
    storage_locations = models.ManyToManyField("StorageLocation", blank=True)
    category = models.ForeignKey(
        PartCategory,
        on_delete=models.PROTECT,
        related_name="parts",
        verbose_name="Категория",
        null=True,
        blank=True,
    )
    article = models.CharField("Артикул", max_length=64, unique=True)
    sku = models.CharField("SKU", max_length=64, unique=True, editable=False)
    manufacturer = models.ForeignKey(
        "warehouse.Manufacturer",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    mpn = models.CharField("MPN", max_length=128, blank=True, default="")
    package = models.CharField("Корпус", max_length=80, blank=True, default="")
    target_stock = models.DecimalField(
        "Целевой остаток",
        max_digits=12,
        decimal_places=3,
        null=True,
        blank=True,
    )
    name = models.CharField("Наименование", max_length=255)
    unit = models.CharField("Ед. изм.", max_length=16, default="шт")
    sale_price = models.DecimalField(
        "Цена продажи",
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    min_stock = models.DecimalField(
        "Мин. остаток",
        max_digits=12,
        decimal_places=3,
        default=Decimal("0"),
    )
    is_active = models.BooleanField("Активна", default=True)

    class Meta:
        verbose_name = "Номенклатура"
        verbose_name_plural = "Номенклатура"
        ordering = ("article",)
        indexes = [
            # Поиск номенклатуры по наименованию (артикул уже уникален).
            models.Index(fields=["name"], name="warehouse_part_name_idx"),
        ]

    def save(self, *args, **kwargs):
        if self._state.adding and not self.sku:
            self.sku = self.article
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.article} — {self.name}"


class StockLot(TimeStampedModel):
    """Партия. Количество и склад — только через StockMovement (BR-01, AR-10)."""

    part = models.ForeignKey(
        Part,
        on_delete=models.PROTECT,
        related_name="lots",
        verbose_name="Номенклатура",
    )
    condition = models.CharField(
        "Состояние",
        max_length=32,
        choices=LotCondition.choices,
        default=LotCondition.NEW,
    )
    unit_cost = models.DecimalField(
        "Себестоимость единицы",
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    sale_price = models.DecimalField(
        "Цена продажи партии",
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    source = models.CharField(
        "Источник",
        max_length=32,
        choices=LotSource.choices,
    )
    source_ref = models.CharField(
        "Документ-основание",
        max_length=128,
        blank=True,
        default="",
        help_text="имя_модели:id",
    )
    barcode = models.CharField("Штрихкод", max_length=32, unique=True, blank=True, default="")
    received_at = models.DateTimeField("Дата поступления")
    note = models.TextField("Комментарий к состоянию", blank=True, default="")

    class Meta:
        verbose_name = "Партия"
        verbose_name_plural = "Партии"
        ordering = ("received_at", "id")
        permissions = [
            ("view_cost", "Может видеть себестоимость и стоимость запаса"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0),
                name="warehouse_stocklot_unit_cost_non_negative",
            ),
        ]
        indexes = [
            # FIFO и список партий номенклатуры.
            models.Index(fields=["part", "received_at"], name="warehouse_lot_part_recv_idx"),
        ]

    def __str__(self) -> str:
        return f"Партия {self.barcode or self.pk} ({self.part})"


class StorageLocationKind(models.TextChoices):
    CABINET = "cabinet", "Шкаф"
    SHELF = "shelf", "Полка"
    BIN = "bin", "Кассетница"
    CELL = "cell", "Ячейка"
    UNPLACED = "unplaced", "Без размещения"
    QUARANTINE = "quarantine", "Карантин"
    REPAIR = "repair", "Зона ремонта"


class StorageLocation(TimeStampedModel):
    warehouse = models.ForeignKey(
        "clients.Warehouse",
        on_delete=models.PROTECT,
        related_name="storage_locations",
    )
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="children",
        null=True,
        blank=True,
    )
    kind = models.CharField(max_length=16, choices=StorageLocationKind.choices)
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=120)
    barcode = models.CharField(max_length=32, unique=True, null=True, editable=False)

    class Meta:
        ordering = ("warehouse_id", "code", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("warehouse", "code"), name="storage_location_warehouse_code"
            ),
            models.UniqueConstraint(
                fields=("id", "warehouse"), name="storage_location_id_warehouse"
            ),
            models.UniqueConstraint(
                fields=("code",),
                condition=~Q(kind__in=("unplaced", "quarantine")),
                name="storage_location_physical_code",
            ),
            models.UniqueConstraint(
                fields=("warehouse", "kind"),
                condition=Q(kind__in=("unplaced", "quarantine")),
                name="storage_location_system_kind",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class StockReservation(TimeStampedModel):
    """Распределение партии для документа вызывающего приложения (AR-03, D02)."""

    document_ref = models.CharField(max_length=128, db_index=True)
    lot = models.ForeignKey(StockLot, on_delete=models.PROTECT, related_name="reservations")
    location = models.ForeignKey(
        StorageLocation, on_delete=models.PROTECT, related_name="reservations"
    )
    owner = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    repair_location = models.ForeignKey(
        StorageLocation,
        on_delete=models.PROTECT,
        related_name="repair_reservations",
        null=True,
        blank=True,
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    reserved = models.DecimalField(max_digits=12, decimal_places=3)
    issued = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    used = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    returned = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    scrapped = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    released = models.DecimalField(max_digits=12, decimal_places=3, default=0)

    class Meta:
        ordering = ("id",)
        indexes = [
            models.Index(
                fields=("lot", "location", "owner"),
                condition=Q(reserved__gt=0),
                name="stock_reservation_active_slice",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    quantity__gt=0,
                    reserved__gte=0,
                    issued__gte=0,
                    used__gte=0,
                    returned__gte=0,
                    scrapped__gte=0,
                    released__gte=0,
                ),
                name="stock_reservation_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(
                    quantity=(
                        models.F("reserved")
                        + models.F("issued")
                        + models.F("used")
                        + models.F("returned")
                        + models.F("scrapped")
                        + models.F("released")
                    )
                ),
                name="stock_reservation_quantity_sum",
            ),
            models.CheckConstraint(
                condition=Q(issued=0) | Q(repair_location__isnull=False),
                name="stock_reserved_issue_location",
            ),
        ]


class StockMovement(TimeStampedModel):
    """Единственный источник правды об остатках (BR-01)."""

    lot = models.ForeignKey(
        StockLot,
        on_delete=models.PROTECT,
        related_name="movements",
        verbose_name="Партия",
    )
    warehouse = models.ForeignKey(
        "clients.Warehouse",
        on_delete=models.PROTECT,
        related_name="stock_movements",
        verbose_name="Склад",
    )
    location = models.ForeignKey(
        StorageLocation,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    owner = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="stock_movements",
        verbose_name="Владелец",
        null=True,
        blank=True,
        help_text="Пусто — собственность сервиса",
    )
    quantity = models.DecimalField(
        "Количество",
        max_digits=12,
        decimal_places=3,
        help_text="Со знаком: приход +, расход −",
    )
    kind = models.CharField(
        "Вид движения",
        max_length=32,
        choices=MovementKind.choices,
    )
    document_ref = models.CharField(
        "Документ-основание",
        max_length=128,
        blank=True,
        default="",
        help_text="имя_модели:id",
    )
    comment = models.TextField("Комментарий", blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="stock_movements",
        verbose_name="Автор",
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "Движение склада"
        verbose_name_plural = "Движения склада"
        ordering = ("created_at", "id")
        constraints = [
            models.CheckConstraint(
                condition=~Q(quantity=0),
                name="warehouse_stockmovement_quantity_nonzero",
            ),
        ]
        indexes = [
            # Агрегация остатка в срезе партия-склад-владелец.
            models.Index(
                fields=["lot", "warehouse", "owner"],
                name="warehouse_mov_lot_wh_owner_idx",
            ),
            models.Index(
                fields=["location", "lot", "owner"],
                name="warehouse_mov_loc_lot_owner",
            ),
            # История и отчёты по складу во времени.
            models.Index(
                fields=["warehouse", "created_at"],
                name="warehouse_mov_wh_created_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.kind} {self.quantity} lot={self.lot_id}"


class Inventory(DocumentModel):
    warehouse = models.ForeignKey(
        "clients.Warehouse",
        on_delete=models.PROTECT,
        related_name="inventories",
        verbose_name="Склад",
    )
    status = models.CharField(
        "Статус",
        max_length=16,
        choices=InventoryStatus.choices,
        default=InventoryStatus.DRAFT,
    )
    posted_at = models.DateTimeField("Проведена", null=True, blank=True)

    class Meta:
        verbose_name = "Инвентаризация"
        verbose_name_plural = "Инвентаризации"
        ordering = ("-date", "-id")

    def __str__(self) -> str:
        return f"Инвентаризация #{self.pk} ({self.warehouse})"


class InventoryItem(TimeStampedModel):
    inventory = models.ForeignKey(
        Inventory,
        on_delete=models.PROTECT,
        related_name="items",
        verbose_name="Инвентаризация",
    )
    lot = models.ForeignKey(
        StockLot,
        on_delete=models.PROTECT,
        related_name="inventory_items",
        verbose_name="Партия",
    )
    location = models.ForeignKey(StorageLocation, on_delete=models.PROTECT)
    owner = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="inventory_items",
        verbose_name="Владелец",
        null=True,
        blank=True,
    )
    expected_quantity = models.DecimalField(
        "Учётное количество",
        max_digits=12,
        decimal_places=3,
        default=Decimal("0"),
    )
    actual_quantity = models.DecimalField(
        "Фактическое количество",
        max_digits=12,
        decimal_places=3,
    )

    class Meta:
        verbose_name = "Строка инвентаризации"
        verbose_name_plural = "Строки инвентаризации"
        ordering = ("id",)
        constraints = [
            # owner NULL = сервис; без nulls_distinct=False уникальность ломается.
            models.UniqueConstraint(
                fields=["inventory", "lot", "owner", "location"],
                name="warehouse_inventory_item_unique_slice",
                nulls_distinct=False,
            ),
        ]

    def __str__(self) -> str:
        return f"Инв. {self.inventory_id}: lot={self.lot_id}"

    @property
    def difference(self) -> Decimal:
        return self.actual_quantity - self.expected_quantity


class ClientReceiptStatus(models.TextChoices):
    DRAFT = "draft", "Черновик"
    POSTED = "posted", "Проведён"


class ClientReceipt(DocumentModel):
    """Приход давальческих запчастей по документу клиента."""

    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="client_receipts",
        verbose_name="Клиент",
    )
    warehouse = models.ForeignKey(
        "clients.Warehouse",
        on_delete=models.PROTECT,
        related_name="client_receipts",
        verbose_name="Склад клиента",
    )
    document_number = models.CharField(
        "Номер документа клиента",
        max_length=128,
        blank=True,
        default="",
    )
    status = models.CharField(
        "Статус",
        max_length=16,
        choices=ClientReceiptStatus.choices,
        default=ClientReceiptStatus.POSTED,
    )
    posted_at = models.DateTimeField("Проведён", null=True, blank=True)

    class Meta:
        verbose_name = "Приход давальческих"
        verbose_name_plural = "Приходы давальческих"
        ordering = ("-date", "-id")

    def __str__(self) -> str:
        number = self.document_number or self.pk
        return f"Приход давальческих {number}"


class ClientReceiptItem(TimeStampedModel):
    receipt = models.ForeignKey(
        ClientReceipt,
        on_delete=models.PROTECT,
        related_name="items",
        verbose_name="Приход",
    )
    part = models.ForeignKey(
        Part,
        on_delete=models.PROTECT,
        related_name="client_receipt_items",
        verbose_name="Номенклатура",
    )
    quantity = models.DecimalField("Количество", max_digits=12, decimal_places=3)
    # Учётная цена клиента — для отчётов; в себестоимость партии не попадает (BR-12).
    client_unit_price = models.DecimalField(
        "Учётная цена клиента",
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    condition = models.CharField(
        "Состояние",
        max_length=32,
        choices=LotCondition.choices,
        default=LotCondition.NEW,
    )
    note = models.TextField("Комментарий", blank=True, default="")
    lot = models.ForeignKey(
        StockLot,
        on_delete=models.PROTECT,
        related_name="client_receipt_items",
        verbose_name="Созданная партия",
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "Позиция прихода давальческих"
        verbose_name_plural = "Позиции прихода давальческих"
        ordering = ("id",)
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="warehouse_clientreceiptitem_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(client_unit_price__gte=0),
                name="warehouse_clientreceiptitem_price_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"Приход {self.receipt_id}: {self.part_id} × {self.quantity}"
