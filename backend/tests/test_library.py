import json
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.equipment.models import EquipmentModel
from apps.knowledge.models import LibraryDocument
from apps.knowledge.services.library import path_for
from tests.factories import make_admin, make_technician

pytestmark = pytest.mark.django_db
BASE = "/api/v1/library/"
PDF = b"%PDF-1.2 \rDocument\n%%EOF\n"


def bundle(**files):
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for name, value in files.items():
            archive.writestr(name, value)
    return SimpleUploadedFile("documents.zip", data.getvalue())


@pytest.fixture
def admin_client(settings, tmp_path, api_client):
    settings.MEDIA_ROOT = tmp_path
    api_client.force_authenticate(make_admin())
    return api_client


def upload(client, file, **options):
    return client.post(
        BASE + "import/", {"rights_confirmed": "true", "file": file, **options}, format="multipart"
    )


def test_library_access_search_and_integrity(admin_client):
    client = admin_client
    model = EquipmentModel.objects.create(name="OEM 1234", manufacturer="MUST", kind="Инвертор")
    rows = [
        {
            "path": "folder/a.pdf",
            "title": "Мост MUST PV-1800",
            "sha256": sha256(PDF).hexdigest(),
            "kind": "Схемы",
            "codes": "E07",
            "url": "https://example.com/doc",
        },
        {"path": "", "title": "Справочник", "url": "https://example.com/guide"},
    ]
    files = {"catalog.json": json.dumps(rows), "folder/a.pdf": PDF, "index.html": "skip"}
    response = upload(client, bundle(**files))
    assert response.status_code == 200, response.data
    assert response.data == {"created": 2, "restored": 0, "duplicates": 0, "skipped": 1}
    assert upload(client, bundle(**files), model=model.pk).data["duplicates"] == 2
    assert client.get(BASE, {"model": model.pk}).data["count"] == 2
    client.force_authenticate(make_technician())
    result = client.get(BASE, {"q": "PV1800 мост E07", "local": "true", "kind": "Схемы"}).data
    assert result["count"] == 1
    row = LibraryDocument.objects.get(filename="a.pdf")
    path = f"{BASE}{row.pk}/file/"
    assert b"".join(client.get(path).streaming_content) == PDF
    assert upload(client, bundle(**files)).status_code == 403
    path_for(row.storage_key).write_bytes(b"bad")
    assert client.get(path).status_code == 404
    client.force_authenticate(None)
    assert client.get(BASE).status_code in (401, 403)
    assert client.get(path).status_code in (401, 403)


@pytest.mark.parametrize(
    "files",
    [
        {"../escape.txt": "x"},
        {"catalog.json": '[{"url":"javascript:alert(1)"}]'},
        {"catalog.json": '[{"path":"a.pdf","sha256":"bad"}]', "a.pdf": PDF},
        {"catalog.json": '[{"path":"missing.pdf"}]'},
        {"catalog.json": "{"},
        {"a.pdf": PDF, "b.pdf": "bad"},
        {"x.html": "<script>alert(1)</script>"},
        {"x.txt": b"\x00"},
    ],
)
def test_bad_import_rolls_back(admin_client, files, tmp_path):
    assert upload(admin_client, bundle(**files)).status_code == 400
    assert not LibraryDocument.objects.exists()
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_import_command(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path / "media"
    folder = tmp_path / "in"
    folder.mkdir()
    (folder / "PV-1800.pdf").write_bytes(PDF)
    (folder / "cases.zip").write_bytes(
        bundle(
            **{
                "sources.csv": "Модель и симптом;Описание;Статус;Источники;Файлы\nMUST;Отказ;Проверка;https://example.com;\n"
            }
        ).read()
    )
    with pytest.raises(CommandError):
        call_command(
            "import_library", str(folder), username=make_technician().username, confirm_rights=True
        )
    call_command("import_library", str(folder), username=make_admin().username, confirm_rights=True)
    assert LibraryDocument.objects.count() == 2
    assert LibraryDocument.objects.filter(kind="Опыт ремонта").exists()


def test_single_file_and_rights(admin_client):
    assert (
        upload(
            admin_client, SimpleUploadedFile("test.pdf", PDF), rights_confirmed="false"
        ).status_code
        == 400
    )
    assert upload(admin_client, SimpleUploadedFile("test.pdf", PDF)).data["created"] == 1
    assert upload(admin_client, SimpleUploadedFile("copy.pdf", PDF)).data["duplicates"] == 1
    assert upload(admin_client, SimpleUploadedFile("bad.zip", b"bad zip")).status_code == 400


@pytest.mark.parametrize("missing", [True, False])
def test_reimport_restores_file_and_preserves_links(
    admin_client, django_capture_on_commit_callbacks, missing
):
    model = EquipmentModel.objects.create(name="PV18", manufacturer="MUST", kind="Инвертор")
    assert upload(admin_client, bundle(**{"PV18.pdf": PDF}), model=model.pk).status_code == 200
    doc = LibraryDocument.objects.get()
    original = path_for(doc.storage_key)
    if missing:
        original.unlink()
    else:
        original.write_bytes(b"X" * len(PDF))
    with django_capture_on_commit_callbacks(execute=True):
        result = upload(admin_client, bundle(**{"copy.pdf": PDF}))
    assert result.data == {"created": 0, "restored": 1, "duplicates": 0, "skipped": 0}
    assert not original.exists()
    doc.refresh_from_db()
    assert doc.filename == "PV18.pdf"
    assert doc.equipment_models.get() == model
    assert b"".join(admin_client.get(f"{BASE}{doc.pk}/file/").streaming_content) == PDF
    assert upload(admin_client, bundle(**{"another.pdf": PDF})).data["duplicates"] == 1


def test_restore_rollback_on_invalid_archive(admin_client, tmp_path):
    upload(admin_client, bundle(**{"a.pdf": PDF}))
    doc = LibraryDocument.objects.get()
    old = path_for(doc.storage_key)
    old.write_bytes(b"bad")
    assert upload(admin_client, bundle(**{"a.pdf": PDF, "b.pdf": b"invalid"})).status_code == 400
    doc.refresh_from_db()
    assert path_for(doc.storage_key) == old
    assert old.read_bytes() == b"bad"
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == [old]


def test_catalog_rejects_invalid_unicode(admin_client):
    rows = [{"title": chr(0xD800), "url": "https://example.com/doc"}]
    assert upload(admin_client, bundle(**{"catalog.json": json.dumps(rows)})).status_code == 400
    assert not LibraryDocument.objects.exists()
