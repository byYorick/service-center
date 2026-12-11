from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel


class Manufacturer(TimeStampedModel):
    name = models.CharField("Наименование", max_length=120)
    key = models.CharField(max_length=360, unique=True, editable=False)

    class Meta:
        ordering = ("name", "id")


class PartMarking(models.Model):
    part = models.ForeignKey("warehouse.Part", on_delete=models.PROTECT, related_name="markings")
    text = models.CharField("Маркировка", max_length=80)
    key = models.CharField(max_length=240, db_index=True, editable=False)

    class Meta:
        ordering = ("id",)
        constraints = [
            models.UniqueConstraint(fields=("part", "key"), name="part_marking_unique_key"),
        ]


class ParameterKind(models.TextChoices):
    NUMBER = "number", "Число"
    RANGE = "range", "Диапазон"
    ENUM = "enum", "Список"
    BOOLEAN = "boolean", "Да/нет"
    TEXT = "text", "Текст"


class PartParameterDefinition(TimeStampedModel):
    code = models.SlugField(max_length=64, unique=True)
    name = models.CharField("Наименование", max_length=120)
    kind = models.CharField(max_length=12, choices=ParameterKind.choices)
    unit = models.CharField(max_length=12, blank=True, default="")
    options = models.JSONField(default=list, blank=True)
    category = models.ForeignKey(
        "warehouse.PartCategory",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ("name", "id")


class PartParameterValue(TimeStampedModel):
    part = models.ForeignKey("warehouse.Part", on_delete=models.PROTECT, related_name="parameters")
    definition = models.ForeignKey(PartParameterDefinition, on_delete=models.PROTECT)
    number = models.DecimalField(max_digits=27, decimal_places=15, null=True)
    range_end = models.DecimalField(max_digits=27, decimal_places=15, null=True)
    text = models.CharField(max_length=255, blank=True, default="")
    boolean = models.BooleanField(null=True)
    source = models.CharField(max_length=255, blank=True, default="")
    conditions = models.CharField(max_length=255, blank=True, default="")
    confidence = models.PositiveSmallIntegerField(null=True)

    class Meta:
        ordering = ("definition__name", "definition_id")
        constraints = [
            models.UniqueConstraint(fields=("part", "definition"), name="part_parameter_unique"),
            models.CheckConstraint(
                condition=models.Q(confidence__lte=100),
                name="part_parameter_confidence_pct",
            ),
            models.CheckConstraint(
                condition=models.Q(range_end__isnull=True)
                | models.Q(range_end__gte=models.F("number")),
                name="part_parameter_ordered_range",
            ),
        ]
        indexes = [
            models.Index(fields=("definition", "number"), name="part_parameter_number_idx"),
        ]


class Attachment(TimeStampedModel):
    part = models.ForeignKey("warehouse.Part", on_delete=models.PROTECT, related_name="attachments")
    filename = models.CharField(max_length=180)
    storage_key = models.UUIDField(unique=True, editable=False)
    mime_type = models.CharField(max_length=32)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    version = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        ordering = ("-id",)
        constraints = [
            models.UniqueConstraint(
                fields=("part", "filename", "version"),
                name="part_attachment_unique_version",
            ),
        ]
