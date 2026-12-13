from hashlib import sha256

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.knowledge.models import CaseState, RepairCase, RepairCaseRevision
from tests.factories import RepairOrderFactory, make_admin, make_technician

pytestmark = pytest.mark.django_db

CONTENT = {
    "symptom": "Снижение мощности",
    "cause": "Ослабление контакта",
    "action": "Восстановлен контакт",
    "outcome": "Успешная проверка",
}


def _case(user):
    case = RepairCase.objects.create(
        source_order=RepairOrderFactory(), published_by=user, **CONTENT
    )
    revision = RepairCaseRevision.objects.create(
        case=case,
        version=1,
        state=CaseState.PUBLISHED,
        source="История",
        author=user,
        reviewer=user,
        published_at=case.published_at,
        **CONTENT,
    )
    case.published_revision = revision
    case.save(update_fields=("published_revision",))
    return case


def test_case_revision_search_visibility_and_verified_download(api_client, tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    admin = make_admin()
    technician = make_technician()
    case = _case(admin)
    path = f"/api/v1/repair-cases/{case.pk}/revisions/"
    api_client.force_authenticate(admin)
    draft = api_client.post(
        path,
        {**CONTENT, "symptom": "bridge diode", "source": "Проверка", "tags": ["bridge", "BRIDGE"]},
        format="json",
    )
    assert draft.status_code == 201
    assert draft.data["tags"] == ["bridge"]
    revision = draft.data["id"]
    raw = b"%PDF-1.7\n%%EOF\n"
    upload = api_client.post(
        f"{path}{revision}/files/",
        {
            "file": SimpleUploadedFile("schematic.pdf", raw),
            "kind": "schematic",
            "source": "Собственная схема",
            "compatibility": "Испытанная ревизия",
            "rights_confirmed": True,
        },
        format="multipart",
    )
    assert upload.status_code == 201
    assert upload.data["sha256"] == sha256(raw).hexdigest()
    download = f"{path}{revision}/files/{upload.data['id']}/download/"

    api_client.force_authenticate(technician)
    assert api_client.get(download).status_code == 404
    assert api_client.get(path).data["count"] == 1
    assert api_client.get("/api/v1/repair-cases/", {"search": "bridge"}).data["count"] == 0

    api_client.force_authenticate(admin)
    state = f"{path}{revision}/state/"
    assert api_client.post(state, {"operation": "publish"}).status_code == 409
    assert api_client.post(state, {"operation": "review"}).status_code == 200
    assert (
        api_client.post(state, {"operation": "publish"}).data["code"]
        == "case_confirmation_required"
    )
    assert (
        api_client.post(state, {"operation": "publish", "confirmed_anonymized": True}).status_code
        == 200
    )
    api_client.force_authenticate(technician)
    assert api_client.post(state, {"operation": "retire"}).status_code == 403
    rows = api_client.get("/api/v1/repair-cases/", {"search": "bridge"}).data["results"]
    assert rows[0]["version"] == 2 and "source_order" not in rows[0]
    assert b"".join(api_client.get(download).streaming_content) == raw

    api_client.force_authenticate(admin)
    assert api_client.post(state, {"operation": "retire"}).status_code == 200
    api_client.force_authenticate(technician)
    assert api_client.get(download).status_code == 404
    assert api_client.get("/api/v1/repair-cases/", {"include_retired": 1}).data["count"] == 0


def test_backfill_keeps_published_case_content_and_author():
    from importlib import import_module
    from types import SimpleNamespace

    from django.apps import apps
    from django.db import connection

    author = make_admin()
    case = RepairCase.objects.create(
        source_order=RepairOrderFactory(), published_by=author, **CONTENT
    )
    migrate = import_module(
        "apps.knowledge.migrations.0003_preserve_published_cases"
    ).preserve_cases
    migrate(apps, SimpleNamespace(connection=connection))
    migrate(apps, SimpleNamespace(connection=connection))
    case.refresh_from_db()
    assert case.revisions.count() == 1
    assert case.published_revision.version == 1
    assert case.published_revision.author == author
    assert case.published_revision.published_at == case.published_at
    assert {field: getattr(case.published_revision, field) for field in CONTENT} == CONTENT
