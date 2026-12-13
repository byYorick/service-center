from django.conf import settings
from django.db import models


class ProtocolOutcome(models.TextChoices):
    PASS = "pass", "Пройдено"
    FAIL = "fail", "Не пройдено"


class ResultOutcome(models.TextChoices):
    PASS = "pass", "Пройдено"
    FAIL = "fail", "Не пройдено"
    NOT_APPLICABLE = "not_applicable", "Неприменимо"


class TestTemplate(models.Model):
    code = models.SlugField(max_length=48)
    version = models.PositiveIntegerField()
    name = models.CharField(max_length=128)
    equipment_kind = models.CharField(max_length=128, blank=True)
    items = models.JSONField()
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("code", "-version")
        constraints = [
            models.UniqueConstraint(
                fields=("code", "version"), name="quality_template_version_unique"
            ),
        ]


class TestProtocol(models.Model):
    order = models.ForeignKey(
        "orders.RepairOrder", on_delete=models.PROTECT, related_name="quality_protocols"
    )
    started_at_status = models.ForeignKey("orders.StatusChange", on_delete=models.PROTECT)
    template = models.ForeignKey(TestTemplate, on_delete=models.PROTECT)
    template_snapshot = models.JSONField()
    equipment_label = models.CharField(max_length=350, blank=True)
    repair_digest = models.CharField(max_length=64)
    outcome = models.CharField(max_length=8, choices=ProtocolOutcome.choices)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-pk",)


class TestResult(models.Model):
    protocol = models.ForeignKey(TestProtocol, on_delete=models.PROTECT, related_name="results")
    item_code = models.SlugField(max_length=48)
    status = models.CharField(max_length=16, choices=ResultOutcome.choices)
    mode = models.CharField(max_length=255, blank=True)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    load = models.CharField(max_length=128, blank=True)
    measured = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    unit = models.CharField(max_length=32, blank=True)
    note = models.CharField(max_length=500, blank=True)
    exception_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ("pk",)
        constraints = [
            models.UniqueConstraint(
                fields=("protocol", "item_code"), name="quality_protocol_item_unique"
            ),
        ]
