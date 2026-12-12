from django.conf import settings
from django.db import models


class RepairCase(models.Model):
    source_order = models.OneToOneField("orders.RepairOrder", on_delete=models.PROTECT)
    equipment_model = models.ForeignKey(
        "equipment.EquipmentModel", on_delete=models.PROTECT, null=True
    )
    equipment_revision = models.ForeignKey(
        "equipment.EquipmentRevision", on_delete=models.PROTECT, null=True
    )
    fault_code = models.ForeignKey("equipment.FaultCode", on_delete=models.PROTECT, null=True)
    part = models.ForeignKey("warehouse.Part", on_delete=models.PROTECT, null=True)
    symptom = models.CharField(max_length=500)
    cause = models.CharField(max_length=1000)
    action = models.CharField(max_length=1500)
    outcome = models.CharField(max_length=500)
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-pk",)
