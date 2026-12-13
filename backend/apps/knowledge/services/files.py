from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Sum

from apps.common.exceptions import BusinessRuleViolation
from apps.common.private_files import private_open, read_attachment, read_firmware
from apps.knowledge.models import CaseFileKind, CaseState, RepairCase, RepairCaseFile


def path_for(key):
    return Path(settings.MEDIA_ROOT) / "private" / "knowledge" / key.hex


def invalid_file(field, message):
    return BusinessRuleViolation(
        message, code="invalid_case_file", rule="D10", fields={field: [message]}
    )


def upload_file(
    *, revision, user, file, kind, source, compatibility, rights_confirmed, expected_sha256
):
    if not rights_confirmed:
        raise invalid_file("rights_confirmed", "Подтвердите право хранить и использовать файл.")
    firmware = kind == CaseFileKind.FIRMWARE
    read = read_firmware if firmware else read_attachment
    name, mime_type, raw = read(file, error=invalid_file)
    digest = sha256(raw).hexdigest()
    if firmware and (not revision.case.equipment_revision_id or expected_sha256 != digest):
        raise invalid_file(
            "expected_sha256", "Укажите ревизию оборудования и верную сумму SHA-256 прошивки."
        )
    path = None
    try:
        with transaction.atomic():
            case = RepairCase.objects.select_for_update().get(pk=revision.case_id)
            revision = case.revisions.get(pk=revision.pk)
            if revision.state != CaseState.DRAFT:
                raise invalid_file("revision", "Файл можно приложить только к черновику.")
            if revision.files.filter(kind=kind, sha256=digest).exists():
                raise invalid_file("file", "Файл уже приложен к версии.")
            usage = RepairCaseFile.objects.filter(revision__case=case).aggregate(
                files=Count("pk"),
                size=Sum("size", default=0),
            )
            if usage["files"] >= 100 or usage["size"] + len(raw) > 50 * 1024 * 1024:
                raise invalid_file(
                    "file", "Лимит случая ремонта — 100 файлов общим объёмом до 50 МиБ."
                )
            row = revision.files.create(
                kind=kind,
                filename=name,
                storage_key=uuid4(),
                mime_type=mime_type,
                size=len(raw),
                sha256=digest,
                source=source,
                compatibility=compatibility,
                uploaded_by=user,
            )
            destination = path_for(row.storage_key)
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open(destination, "xb", opener=private_open) as handle:
                path = destination
                handle.write(raw)
            return row
    except Exception:
        if path is not None:
            path.unlink(missing_ok=True)
        raise
