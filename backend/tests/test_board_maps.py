from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.diagnostics.models import DiagnosticEntry, DiagnosticRevision, EntryKind, Measurement
from apps.equipment.models import BoardRevision, EquipmentModel, EquipmentRevision
from tests.factories import RepairOrderFactory, make_admin, make_technician

pytestmark = pytest.mark.django_db


def _photo():
    data = BytesIO()
    Image.new("RGB", (80, 40), color=(200, 150, 100)).save(data, format="PNG")
    return SimpleUploadedFile("board.png", data.getvalue(), content_type="image/png")


def test_board_coordinates_are_versioned_and_measurement_respects_order_access(
    api_client, tmp_path, settings
):
    settings.MEDIA_ROOT = tmp_path
    model = EquipmentModel.objects.create(manufacturer="Мастерская", name="Испытательный стенд")
    revision = EquipmentRevision.objects.create(equipment_model=model, code="R1")
    board = BoardRevision.objects.create(equipment_revision=revision, pcb_code="PCB1")
    another = BoardRevision.objects.create(equipment_revision=revision, pcb_code="PCB2")
    path = f"/api/v1/board-revisions/{board.pk}/photos/"
    technician = make_technician()
    admin = make_admin()
    order = RepairOrderFactory(board_revision=board, technician=technician)
    entry = DiagnosticEntry.objects.create(order=order, kind=EntryKind.CHECK)
    journal = DiagnosticRevision.objects.create(
        entry=entry, version=1, author=admin, text="Проверка"
    )
    measurement = Measurement.objects.create(revision=journal, name="Напряжение", unit="В")
    api_client.force_authenticate(admin)
    upload = api_client.post(
        path, {"file": _photo(), "source": "Фото мастерской", "confirmed": True}
    )
    assert upload.status_code == 201
    assert (upload.data["width"], upload.data["height"]) == (80, 40)
    photo = upload.data["id"]
    marker_path = f"{path}{photo}/markers/"
    marker = {"position": "q17", "x": "0.250000", "y": "1.000000", "measurement": measurement.pk}
    assert api_client.post(marker_path, {**marker, "x": "1.000001"}).status_code == 400
    assert api_client.post(marker_path, marker).status_code == 201
    assert api_client.post(marker_path, marker).data["code"] == "invalid_board_map"
    assert (
        api_client.get(f"/api/v1/board-revisions/{another.pk}/photos/{photo}/").status_code == 404
    )

    api_client.force_authenticate(technician)
    visible = api_client.get(marker_path).data[0]
    assert (visible["position"], visible["x"], visible["y"]) == ("Q17", "0.250000", "1.000000")
    assert visible["measurement"] == measurement.pk
    api_client.force_authenticate(make_technician())
    hidden = api_client.get(marker_path).data[0]
    assert hidden["measurement"] is None and hidden["order"] is None
