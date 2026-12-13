from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path, PurePosixPath
from typing import Any
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from django.core.files.uploadedfile import UploadedFile
from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet._reader import WorkSheetParser

from apps.warehouse.services.component_parameters import invalid

ROW_LIMIT = 5000
COLUMN_LIMIT = 100
FILE_LIMIT = 5 * 1024 * 1024
ZIP_EXPANDED_LIMIT = 30 * 1024 * 1024
BASE_COLUMNS = (
    "sku",
    "name",
    "manufacturer",
    "mpn",
    "package",
    "markings",
    "category_id",
    "unit",
    "sale_price",
    "min_stock",
    "target_stock",
    "parameter_source",
    "parameter_conditions",
    "parameter_confidence",
)


@dataclass(frozen=True)
class Spreadsheet:
    headers: list[str]
    rows: list[tuple[int, tuple[Any, ...]]]
    formula_rows: set[int]


def read_upload(upload: UploadedFile) -> tuple[str, bytes]:
    suffix = Path(upload.name).suffix.lower()
    if suffix not in (".xlsx", ".csv"):
        raise invalid("file", "Допустимы XLSX и CSV в UTF-8.")
    if upload.size > FILE_LIMIT:
        raise invalid("file", "Максимальный размер таблицы — 5 МиБ.")
    data = upload.read(FILE_LIMIT + 1)
    if not data or len(data) > FILE_LIMIT:
        raise invalid("file", "Загрузите непустую таблицу до 5 МиБ.")
    return suffix, data


def _csv_rows(data: bytes) -> Iterator[tuple[tuple[Any, ...], bool]]:
    text = data.decode("utf-8-sig")
    first_line = text.split("\n", 1)[0]
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True):
        yield tuple(row), False


def _validate_archive(data: bytes) -> None:
    with ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 256 or sum(item.file_size for item in entries) > ZIP_EXPANDED_LIMIT:
            raise invalid("file", "Таблица Excel слишком велика после распаковки.")
        names = [item.filename for item in entries]
        if len(set(names)) != len(names):
            raise invalid("file", "Таблица Excel содержит повторяющиеся записи.")
        for item in entries:
            path = PurePosixPath(item.filename)
            if path.is_absolute() or ".." in path.parts or item.flag_bits & 1:
                raise invalid("file", "Таблица Excel содержит недопустимые записи.")
            if "vbaproject" in item.filename.lower():
                raise invalid("file", "Таблицы с макросами не поддерживаются.")
            if not item.is_dir() and b"<!DOCTYPE" in archive.read(item).replace(b"\x00", b""):
                raise invalid("file", "Определения типов XML в таблице недопустимы.")


class DecimalSheetParser(WorkSheetParser):
    """Читает XML-числа без промежуточной конвертации через float."""

    def parse_cell(self, element):
        if element.get("t", "n") != "n":
            return super().parse_cell(element)
        element.set("t", "str")
        cell = super().parse_cell(element)
        if cell["data_type"] != "f" and cell["value"] is not None:
            if cell["style_id"] in self.date_formats:
                cell["value"] = None
                cell["data_type"] = "e"
            else:
                cell["value"] = Decimal(cell["value"])
        return cell


def _xlsx_rows(data: bytes) -> Iterator[tuple[tuple[Any, ...], bool]]:
    _validate_archive(data)
    workbook = load_workbook(io.BytesIO(data), read_only=True, keep_links=False)
    try:
        if len(workbook.sheetnames) != 1 or not workbook.worksheets:
            raise invalid("file", "Оставьте в файле один рабочий лист.")
        sheet = workbook.worksheets[0]
        # Openpyxl 3.1 предоставляет поток XML и общие строки через API read-only листа.
        with sheet._get_source() as source:  # noqa: SLF001
            parser = DecimalSheetParser(
                source,
                sheet._shared_strings,  # noqa: SLF001
                date_formats=workbook._date_formats,  # noqa: SLF001
            )
            yield from _xlsx_cells(parser)
    finally:
        workbook.close()


def _xlsx_cells(parser: WorkSheetParser) -> Iterator[tuple[tuple[Any, ...], bool]]:
    current = 1
    for number, cells in parser.parse():
        if not current <= number <= ROW_LIMIT + 1:
            raise invalid("file", "Неверная нумерация строк или превышен лимит в 5000 строк.")
        for _ in range(current, number):
            yield (), False
        current = number + 1
        values = [None] * COLUMN_LIMIT
        occupied = set()
        formula = False
        for cell in cells:
            column = cell["column"]
            if not 1 <= column <= COLUMN_LIMIT or column in occupied or cell["row"] != number:
                raise invalid("file", f"Недопустимая колонка или координата в строке {number}.")
            occupied.add(column)
            if cell["data_type"] == "e":
                values[column - 1] = ValueError("Некорректная ячейка Excel.")
            else:
                values[column - 1] = cell["value"]
            formula = formula or cell["data_type"] == "f"
        yield tuple(values), formula


def parse_sheet(suffix: str, data: bytes) -> Spreadsheet:
    iterator = _csv_rows(data) if suffix == ".csv" else _xlsx_rows(data)
    try:
        first, formula_header = next(iterator, ((), False))
        header = list(first)
        while header and header[-1] in (None, ""):
            header.pop()
        if (
            formula_header
            or not header
            or len(header) > COLUMN_LIMIT
            or any(
                not isinstance(cell, str) or not cell.strip() or len(cell) > 120 for cell in header
            )
        ):
            raise invalid(
                "file", "Первая строка должна содержать до 100 непустых текстовых заголовков."
            )
        headers = [cell.strip() for cell in header]
        if len(set(headers)) != len(headers):
            raise invalid("file", "Заголовки колонок повторяются.")
        return _read_rows(iterator, headers)
    except (
        UnicodeError,
        csv.Error,
        BadZipFile,
        InvalidFileException,
        ParseError,
        ValueError,
        InvalidOperation,
        NotImplementedError,
        KeyError,
        IndexError,
        TypeError,
        OverflowError,
        OSError,
    ) as exc:
        raise invalid(
            "file", "Не удалось прочитать таблицу. Проверьте формат XLSX или CSV в UTF-8."
        ) from exc
    finally:
        iterator.close()


def _read_rows(iterator: Iterator, headers: list[str]) -> Spreadsheet:
    rows = []
    formula_rows = set()
    for number, (cells, formula) in enumerate(iterator, start=2):
        if number > ROW_LIMIT + 1:
            raise invalid("file", "Допустимо до 5000 строк данных после заголовка.")
        if len(cells) > COLUMN_LIMIT and any(
            cell not in (None, "") for cell in cells[COLUMN_LIMIT:]
        ):
            raise invalid("file", f"Строка {number} содержит больше 100 колонок.")
        if any(cell not in (None, "") for cell in cells[len(headers) :]):
            raise invalid("file", f"В строке {number} есть данные без заголовка.")
        if formula:
            formula_rows.add(number)
        if formula or any(cell not in (None, "") for cell in cells):
            rows.append((number, cells[: len(headers)]))
    return Spreadsheet(headers, rows, formula_rows)


def template_bytes(columns: list[str]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Каталог"
    sheet.append(columns[:COLUMN_LIMIT])
    for cell in sheet[1]:
        cell.data_type = "s"
    sheet.freeze_panes = "B2"
    with io.BytesIO() as output:
        workbook.save(output)
        return output.getvalue()
