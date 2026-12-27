"""Тесты этикеток и штрихкодов (BR-42, BR-43, BR-44, BR-48)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from django.db import IntegrityError, transaction
from django.db.utils import IntegrityError as DjangoIntegrityError
from django.utils import timezone
from PIL import Image, ImageDraw

from apps.clients.models import Warehouse, WarehouseKind
from apps.clients.services import warehouses as warehouses_service
from apps.common.exceptions import BusinessRuleViolation
from apps.loaners.models import LoanerItem, LoanerOrigin
from apps.loaners.services import fund as fund_service
from apps.orders.models import RepairOrder
from apps.orders.services import orders as orders_service
from apps.printing.models import LabelTemplate, PrintJob, PrintJobStatus
from apps.printing.services import barcode as barcode_service
from apps.printing.services import jobs as jobs_service
from apps.printing.services import labels as label_service
from apps.printing.services import tspl as tspl_service
from apps.printing.services.labels import LABEL_LAYOUTS
from apps.warehouse.models import LotCondition, LotSource, StockLot
from apps.warehouse.services import stock as stock_service
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    LoanerItemFactory,
    PartFactory,
    RepairOrderFactory,
    StockLotFactory,
    make_receptionist,
)


def _create_order() -> RepairOrder:
    client = ClientFactory()
    return orders_service.create(
        client=client,
        device=DeviceFactory(client=client),
        defect_declared="Не включается",
        receptionist=make_receptionist(),
    )


def _create_lot() -> StockLot:
    return stock_service.create_lot(
        part=PartFactory(name="Модуль питания", article="PSU-1"),
        condition=LotCondition.NEW,
        unit_cost="100.00",
        source=LotSource.PURCHASE,
        sale_price="250.00",
    )


def _create_loaner() -> LoanerItem:
    return fund_service.create_item(
        part=PartFactory(),
        inventory_no=f"LF-PRINT-{timezone.now().timestamp()}",
        exchange_price="5000.00",
        acquired_cost="2000.00",
        origin=LoanerOrigin.PURCHASE,
        user=make_receptionist(),
    )


def _create_warehouse() -> Warehouse:
    return warehouses_service.create_warehouse(
        kind=WarehouseKind.CLIENT,
        name="Склад клиента печать",
        client=ClientFactory(),
        code="PRINT-WH",
    )


@pytest.mark.django_db
def test_br43_encode_decode_roundtrip_for_all_types() -> None:
    order = _create_order()
    lot = _create_lot()
    loaner = _create_loaner()
    warehouse = _create_warehouse()

    cases = [
        (order, LabelTemplate.ORDER, "1"),
        (lot, LabelTemplate.LOT, "2"),
        (loaner, LabelTemplate.LOANER_ITEM, "3"),
        (warehouse, LabelTemplate.WAREHOUSE, "4"),
    ]
    for obj, object_type, prefix in cases:
        code = barcode_service.encode(obj)
        assert code == f"{prefix}{obj.pk:011d}"
        assert obj.barcode == code
        decoded = barcode_service.decode(code)
        assert decoded.object_type == object_type
        assert decoded.object_id == obj.pk
        assert barcode_service.resolve(code).pk == obj.pk


@pytest.mark.django_db
def test_br43_barcode_assigned_on_create_via_services() -> None:
    order = _create_order()
    lot = _create_lot()
    loaner = _create_loaner()
    warehouse = _create_warehouse()

    assert order.barcode.startswith("1")
    assert lot.barcode.startswith("2")
    assert loaner.barcode.startswith("3")
    assert warehouse.barcode.startswith("4")
    assert barcode_service.assign_if_empty(order) == order.barcode


@pytest.mark.django_db
def test_br48_repair_order_barcode_unique_within_model() -> None:
    """BR-48: barcode уникален в пределах RepairOrder (дубликат отклоняется)."""
    RepairOrderFactory(barcode="1000000000099")
    with pytest.raises((IntegrityError, DjangoIntegrityError)), transaction.atomic():
        RepairOrderFactory(barcode="1000000000099")


@pytest.mark.django_db
def test_br48_stock_lot_barcode_unique_within_model() -> None:
    """BR-48: barcode уникален в пределах StockLot (дубликат отклоняется)."""
    StockLotFactory(barcode="2000000000099")
    with pytest.raises((IntegrityError, DjangoIntegrityError)), transaction.atomic():
        StockLotFactory(barcode="2000000000099")


@pytest.mark.django_db
def test_br44_unknown_prefix_and_missing_id_do_not_create_objects() -> None:
    before_orders = RepairOrder.objects.count()
    before_lots = StockLot.objects.count()
    before_loaners = LoanerItem.objects.count()
    before_warehouses = Warehouse.objects.count()

    with pytest.raises(BusinessRuleViolation) as unknown_prefix:
        barcode_service.resolve("9000000000001")
    assert unknown_prefix.value.code == "unknown_barcode"
    assert unknown_prefix.value.rule == "BR-44"

    with pytest.raises(BusinessRuleViolation) as missing:
        barcode_service.resolve("199999999999")
    assert missing.value.code == "unknown_barcode"
    assert missing.value.rule == "BR-44"

    with pytest.raises(BusinessRuleViolation) as nondigits:
        barcode_service.decode("abc")
    assert nondigits.value.code == "unknown_barcode"

    assert RepairOrder.objects.count() == before_orders
    assert StockLot.objects.count() == before_lots
    assert LoanerItem.objects.count() == before_loaners
    assert Warehouse.objects.count() == before_warehouses


@pytest.mark.django_db
def test_render_truncates_long_russian_names_by_width() -> None:
    long_name = "Оченьдлинноенаименованиезапчастидляэтикетки" * 4
    part = PartFactory(name=long_name, article="ART-LONG")
    lot = stock_service.create_lot(
        part=part,
        condition=LotCondition.USED,
        unit_cost="10.00",
        source=LotSource.PURCHASE,
        sale_price="20.00",
    )
    image = label_service.render(template=LabelTemplate.LOT, obj=lot)
    assert image.size == (240, 160)

    draw = ImageDraw.Draw(image)
    fonts = label_service._load_fonts()  # noqa: SLF001
    fitted = label_service._fit_text(  # noqa: SLF001
        draw,
        long_name,
        fonts.body,
        LABEL_LAYOUTS["content_width_px"],
    )
    assert fitted != long_name
    assert fitted.endswith("…")
    assert draw.textlength(fitted, font=fonts.body) <= LABEL_LAYOUTS["content_width_px"]


@pytest.mark.django_db
def test_render_image_size_and_barcode_within_content_width(monkeypatch) -> None:
    texts = []
    original = ImageDraw.ImageDraw.text

    def record_text(draw, xy, text, *args, **kwargs):
        texts.append((xy, text))
        return original(draw, xy, text, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", record_text)
    order = _create_order()
    image = label_service.render(template=LabelTemplate.ORDER, obj=order)
    assert image.size == (
        LABEL_LAYOUTS["width_px"],
        LABEL_LAYOUTS["height_px"],
    )
    assert image.size == (240, 160)
    bottom = LABEL_LAYOUTS["barcode_y"] + LABEL_LAYOUTS["barcode_height_px"]
    assert any(y > bottom and text == order.barcode for (_, y), text in texts)

    modules = barcode_service.code128c_modules(order.barcode)
    barcode_width = len(modules) * LABEL_LAYOUTS["barcode_module_width"]
    assert barcode_width <= LABEL_LAYOUTS["content_width_px"]
    assert LABEL_LAYOUTS["barcode_module_width"] == 2


def test_bitmap_row_byte_count_for_non_multiple_of_eight_width() -> None:
    image = Image.new("1", (10, 3), color=1)
    draw = ImageDraw.Draw(image)
    draw.point((0, 0), fill=0)
    draw.point((9, 2), fill=0)

    width_bytes, height, data = tspl_service.image_to_bitmap(image)
    assert width_bytes == 2  # (10 + 7) // 8
    assert height == 3
    assert len(data) == width_bytes * height

    payload = tspl_service.build(image, copies=1)
    assert b"BITMAP 0,0,2,3,0," in payload
    assert payload.endswith(b"PRINT 1,1\r\n")


@pytest.mark.django_db
def test_br42_missing_device_marks_job_failed_without_exception(settings) -> None:
    settings.LABEL_PRINTER_DEVICE = "/dev/null"
    settings.LABEL_PRINTER_TIMEOUT = 5.0
    lot = _create_lot()

    job = jobs_service.print_label(template=LabelTemplate.LOT, obj=lot, copies=1)
    assert job.status == PrintJobStatus.FAILED
    assert job.error
    assert PrintJob.objects.filter(pk=job.pk, status=PrintJobStatus.FAILED).exists()

    settings.LABEL_PRINTER_DEVICE = "/tmp/service-center-missing-lp-device"
    job2 = jobs_service.print_label(template=LabelTemplate.LOT, obj=lot, copies=2)
    assert job2.status == PrintJobStatus.FAILED
    assert "недоступно" in job2.error.lower() or "не подключ" in job2.error.lower()


@pytest.mark.django_db
def test_br42_retry_prints_same_content(tmp_path: Path, settings) -> None:
    device = tmp_path / "label-printer"
    device.write_bytes(b"")
    settings.LABEL_PRINTER_DEVICE = str(device)
    settings.LABEL_PRINTER_TIMEOUT = 5.0

    order = _create_order()
    expected = tspl_service.build(
        label_service.render(template=LabelTemplate.ORDER, obj=order),
        copies=2,
    )

    job = jobs_service.print_label(
        template=LabelTemplate.ORDER,
        obj=order,
        copies=2,
        user=make_receptionist(),
    )
    assert job.status == PrintJobStatus.PRINTED
    assert device.read_bytes() == expected

    device.write_bytes(b"")
    settings.LABEL_PRINTER_DEVICE = "/dev/null"
    failed = jobs_service.print_label(template=LabelTemplate.ORDER, obj=order, copies=2)
    assert failed.status == PrintJobStatus.FAILED

    settings.LABEL_PRINTER_DEVICE = str(device)
    device.write_bytes(b"")
    retried = jobs_service.retry_job(job=failed)
    assert retried.pk == failed.pk
    assert retried.status == PrintJobStatus.PRINTED
    assert retried.error == ""
    assert device.read_bytes() == expected
    assert retried.object_ref == f"order:{order.pk}"
    assert retried.copies == 2


def _run_backfill_like_migration() -> None:
    """Повторяет логику data-миграции 0002: только пустые barcode (AR-22)."""
    for order in RepairOrder.objects.filter(barcode="").iterator():
        order.barcode = f"1{order.pk:011d}"
        order.save(update_fields=["barcode", "updated_at"])
    for lot in StockLot.objects.filter(barcode="").iterator():
        lot.barcode = f"2{lot.pk:011d}"
        lot.save(update_fields=["barcode", "updated_at"])
    for item in LoanerItem.objects.filter(barcode="").iterator():
        item.barcode = f"3{item.pk:011d}"
        item.save(update_fields=["barcode", "updated_at"])


@pytest.mark.django_db
def test_backfill_barcodes_is_idempotent() -> None:
    order = RepairOrderFactory(barcode="")
    lot = StockLotFactory(barcode="")
    loaner = LoanerItemFactory(barcode="")
    # Фабрики проставляют код в post_generation — очищаем для сценария миграции.
    RepairOrder.objects.filter(pk=order.pk).update(barcode="")
    StockLot.objects.filter(pk=lot.pk).update(barcode="")
    LoanerItem.objects.filter(pk=loaner.pk).update(barcode="")

    _run_backfill_like_migration()
    order.refresh_from_db()
    lot.refresh_from_db()
    loaner.refresh_from_db()
    first = (order.barcode, lot.barcode, loaner.barcode)
    assert first == (
        f"1{order.pk:011d}",
        f"2{lot.pk:011d}",
        f"3{loaner.pk:011d}",
    )

    _run_backfill_like_migration()
    order.refresh_from_db()
    lot.refresh_from_db()
    loaner.refresh_from_db()
    assert (order.barcode, lot.barcode, loaner.barcode) == first


@pytest.mark.django_db
def test_print_batch_creates_jobs_in_order(tmp_path: Path, settings) -> None:
    device = tmp_path / "batch-printer"
    device.write_bytes(b"")
    settings.LABEL_PRINTER_DEVICE = str(device)

    lot_a = _create_lot()
    lot_b = StockLotFactory()
    jobs = jobs_service.print_batch(
        items=[
            (LabelTemplate.LOT, lot_a, 1),
            (LabelTemplate.LOT, lot_b, 1),
        ],
    )
    assert len(jobs) == 2
    assert [j.status for j in jobs] == [PrintJobStatus.PRINTED, PrintJobStatus.PRINTED]
    assert jobs[0].object_ref == f"lot:{lot_a.pk}"
    assert jobs[1].object_ref == f"lot:{lot_b.pk}"


def _ink_bands(image: Image.Image) -> int:
    pixels = image.load()
    bands = 0
    in_band = False
    for y in range(image.height):
        ink = any(pixels[x, y] == 0 for x in range(image.width))
        if ink and not in_band:
            bands += 1
        in_band = ink
    return bands


@pytest.mark.parametrize(
    "media, size",
    [("30x20", (240, 160)), ("20x20", (160, 160)), ("15x15", (120, 120))],
)
def test_part_label_wraps_long_name_on_every_media(media: str, size: tuple[int, int]) -> None:
    image = label_service.render_part_label(
        [
            {"text": "прокладка поршня УЗК 29.74X3.53 mm", "size": 30, "bold": True},
            {"text": "1402003", "size": 26, "bold": False},
        ],
        media,
    )
    assert image.size == size
    assert image.getextrema()[0] == 0
    assert _ink_bands(image) >= (2 if media == "30x20" else 3)


@pytest.mark.django_db
def test_br42_part_label_stub_records_failed_job(settings) -> None:
    settings.LABEL_PRINTER_DEVICE = "/dev/null"
    part = PartFactory()
    job = jobs_service.print_part_label(
        part_id=part.pk,
        lines=[{"text": "А-01", "size": 30, "bold": True}],
        copies=1,
        device="",
        user=make_receptionist(),
    )
    assert job.status == PrintJobStatus.FAILED
    assert job.error
    assert PrintJob.objects.filter(pk=job.pk, status=PrintJobStatus.FAILED).exists()


@pytest.mark.django_db
def test_br42_stale_queued_job_can_be_retried(tmp_path: Path, settings) -> None:
    device = tmp_path / "queued-printer"
    device.write_bytes(b"")
    settings.LABEL_PRINTER_DEVICE = str(device)
    settings.LABEL_PRINTER_TIMEOUT = 1.0
    lot = _create_lot()
    job = jobs_service.print_label(template=LabelTemplate.LOT, obj=lot, copies=1)
    PrintJob.objects.filter(pk=job.pk).update(
        status=PrintJobStatus.QUEUED,
        updated_at=timezone.now() - timedelta(seconds=10),
    )
    job.refresh_from_db()
    retried = jobs_service.retry_job(job=job)
    assert retried.status == PrintJobStatus.PRINTED
    assert device.read_bytes().startswith(b"SIZE ")
