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
