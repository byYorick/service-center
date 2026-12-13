from django.db import models
from django.db.models.functions import Lower

from apps.common.models import TimeStampedModel


class EquipmentModel(TimeStampedModel):
    manufacturer = models.CharField(max_length=128)
    name = models.CharField(max_length=128)
    kind = models.CharField(max_length=128)
    rated_power_w = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    battery_voltage_v = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ("manufacturer", "name", "pk")
        constraints = [
            models.UniqueConstraint(
                Lower("manufacturer"), Lower("name"), name="equipment_model_identity"
            ),
            models.CheckConstraint(
                condition=models.Q(rated_power_w__gt=0, battery_voltage_v__gt=0),
                name="equipment_model_positive_specs",
            ),
        ]


class EquipmentRevision(TimeStampedModel):
    equipment_model = models.ForeignKey(
        EquipmentModel, on_delete=models.PROTECT, related_name="revisions"
    )
    code = models.CharField(max_length=64)
    hardware_revision = models.CharField(max_length=128, blank=True)
    firmware_revision = models.CharField(max_length=128, blank=True)
    source = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ("equipment_model_id", "code", "pk")
        constraints = [
            models.UniqueConstraint(
                Lower("code"),
                "equipment_model",
                name="equipment_revision_identity",
            ),
        ]


class BoardRevision(TimeStampedModel):
    equipment_revision = models.ForeignKey(
        EquipmentRevision,
        on_delete=models.PROTECT,
        related_name="boards",
    )
    pcb_code = models.CharField(max_length=128)
    version = models.CharField(max_length=64, blank=True)
    functional_block = models.CharField(max_length=128, blank=True)
    source = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ("equipment_revision_id", "pcb_code", "version", "pk")
        constraints = [
            models.UniqueConstraint(
                Lower("pcb_code"),
                Lower("version"),
                "equipment_revision",
                name="equipment_board_identity",
            ),
        ]


class FaultCode(TimeStampedModel):
    equipment_model = models.ForeignKey(
        EquipmentModel, on_delete=models.PROTECT, related_name="fault_codes"
    )
    equipment_revision = models.ForeignKey(
        EquipmentRevision,
        on_delete=models.PROTECT,
        related_name="fault_codes",
        null=True,
        blank=True,
    )
    code = models.CharField(max_length=64)
    description = models.TextField()
    source = models.CharField(max_length=255, blank=True)
    source_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ("equipment_model_id", "code", "equipment_revision_id", "pk")
        constraints = [
            models.UniqueConstraint(
                Lower("code"),
                "equipment_model",
                "equipment_revision",
                condition=models.Q(equipment_revision__isnull=False),
                name="equipment_fault_by_revision",
            ),
            models.UniqueConstraint(
                Lower("code"),
                "equipment_model",
                condition=models.Q(equipment_revision__isnull=True),
                name="equipment_fault_by_model",
            ),
        ]


class BoardImage(models.Model):
    board = models.ForeignKey(BoardRevision, on_delete=models.PROTECT, related_name="images")
    version = models.PositiveIntegerField()
    filename = models.CharField(max_length=180)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    mime_type = models.CharField(max_length=32)
    storage_key = models.UUIDField(unique=True, editable=False)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    source = models.CharField(max_length=255)
    author = models.ForeignKey(
        "accounts.User", on_delete=models.PROTECT, related_name="board_images"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Фото платы"
        verbose_name_plural = "Фото плат"
        ordering = ("-version",)
        constraints = [
            models.UniqueConstraint(fields=("board", "version"), name="board_image_version_unique"),
            models.CheckConstraint(
                condition=models.Q(version__gt=0, width__gt=0, height__gt=0, size__gt=0),
                name="board_image_positive",
            ),
        ]

    def __str__(self):
        return f"{self.board_id} · фото {self.version}"


class BoardComponent(models.Model):
    image = models.ForeignKey(BoardImage, on_delete=models.PROTECT, related_name="components")
    position = models.CharField(max_length=32)
    x = models.DecimalField(max_digits=7, decimal_places=6)
    y = models.DecimalField(max_digits=7, decimal_places=6)
    part = models.ForeignKey(
        "warehouse.Part", on_delete=models.PROTECT, null=True, related_name="board_positions"
    )
    measurement = models.ForeignKey(
        "diagnostics.Measurement",
        on_delete=models.PROTECT,
        null=True,
        related_name="board_positions",
    )
    author = models.ForeignKey(
        "accounts.User", on_delete=models.PROTECT, related_name="board_positions"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Позиция компонента на плате"
        verbose_name_plural = "Позиции компонентов на плате"
        ordering = ("position",)
        constraints = [
            models.UniqueConstraint(
                fields=("image", "position"), name="board_image_position_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(x__gte=0, x__lte=1, y__gte=0, y__lte=1),
                name="board_coordinates_range",
            ),
        ]

    def __str__(self):
        return self.position
