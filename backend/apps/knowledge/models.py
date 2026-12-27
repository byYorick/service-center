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
    published_revision = models.OneToOneField(
        "knowledge.RepairCaseRevision",
        on_delete=models.PROTECT,
        null=True,
        related_name="public_cases",
    )

    class Meta:
        ordering = ("-pk",)


class CaseState(models.TextChoices):
    DRAFT = "draft", "Черновик"
    REVIEW = "review", "На проверке"
    PUBLISHED = "published", "Опубликован"
    RETIRED = "retired", "Снят с публикации"


class RepairCaseRevision(models.Model):
    case = models.ForeignKey(RepairCase, on_delete=models.PROTECT, related_name="revisions")
    version = models.PositiveIntegerField()
    state = models.CharField(max_length=16, choices=CaseState.choices, default=CaseState.DRAFT)
    symptom = models.CharField(max_length=500)
    cause = models.CharField(max_length=1000)
    action = models.CharField(max_length=1500)
    outcome = models.CharField(max_length=500)
    tags = models.JSONField(default=list)
    source = models.CharField(max_length=255)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="authored_case_revisions"
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="reviewed_case_revisions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True)
    retired_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="retired_case_revisions",
    )
    retired_at = models.DateTimeField(null=True)

    class Meta:
        verbose_name = "Версия случая ремонта"
        verbose_name_plural = "Версии случаев ремонта"
        ordering = ("-version",)
        constraints = [
            models.UniqueConstraint(fields=("case", "version"), name="repair_case_revision_unique"),
            models.CheckConstraint(
                condition=models.Q(version__gt=0), name="repair_case_version_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(state__in=CaseState.values), name="repair_case_revision_state"
            ),
        ]

    def __str__(self):
        return f"{self.case_id} · {self.version}"


class CaseFileKind(models.TextChoices):
    SCHEMATIC = "schematic", "Схема"
    FIRMWARE = "firmware", "Прошивка"


class RepairCaseFile(models.Model):
    revision = models.ForeignKey(RepairCaseRevision, on_delete=models.PROTECT, related_name="files")
    kind = models.CharField(max_length=16, choices=CaseFileKind.choices)
    filename = models.CharField(max_length=180)
    storage_key = models.UUIDField(unique=True, editable=False)
    mime_type = models.CharField(max_length=48)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    source = models.CharField(max_length=255)
    compatibility = models.CharField(max_length=255)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="uploaded_case_files"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Файл случая ремонта"
        verbose_name_plural = "Файлы случаев ремонта"
        ordering = ("id",)
        constraints = [
            models.UniqueConstraint(
                fields=("revision", "kind", "sha256"), name="repair_case_file_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(size__gt=0), name="repair_case_file_positive"
            ),
        ]

    def __str__(self):
        return self.filename


class LibraryDocument(models.Model):
    title = models.CharField(max_length=300)
    category = models.CharField(max_length=120, blank=True)
    kind = models.CharField(max_length=120)
    source = models.CharField(max_length=1500, blank=True)
    codes = models.TextField(blank=True)
    page_hints = models.TextField(blank=True)
    equipment_models = models.ManyToManyField("equipment.EquipmentModel", blank=True)
    filename = models.CharField(max_length=255, blank=True)
    digest = models.CharField(max_length=64, unique=True)
    storage_key = models.UUIDField(null=True, unique=True)
    size = models.PositiveIntegerField(default=0)
    search_text = models.TextField()
    imported_at = models.DateTimeField(auto_now_add=True)
    imported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        ordering = ("title", "id")
