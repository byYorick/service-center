from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell


def _sheet(wb, title, rows):
    sheet = wb.create_sheet(title=title)
    for row in rows:
        cells = []
        for value in row:
            cell = WriteOnlyCell(sheet, value)
            if isinstance(value, str):
                cell.data_type = "s"
            cells.append(cell)
        sheet.append(cells)


def export_electronics(data):
    wb = Workbook(write_only=True)
    summary = [(key, value) for key, value in data.items() if not isinstance(value, (list, dict))]
    summary += list(data["repairs"].items())
    summary += [
        (key, value) for key, value in data["activity"].items() if not isinstance(value, list)
    ]
    _sheet(wb, "Сводка", [("Показатель", "Значение"), *summary])
    _sheet(
        wb,
        "Основной склад",
        [
            (
                "article",
                "name",
                "unit",
                "physical",
                "reserved",
                "available",
                "quarantine",
                "issued",
                "min_stock",
                "net_consumption",
                "written_off",
                "last_movement",
            ),
            *(tuple(row.values()) for row in data["stock"]),
        ],
    )
    for key, title, header in (
        ("stages", "Этапы", ("status", "interval_count", "seconds")),
        ("workload", "Мастера", ("technician", "name", "active", "issued")),
        ("defects", "Брак", ("reason", "unit", "quantity")),
    ):
        _sheet(
            wb,
            title,
            [header, *(tuple(row[col] for col in header) for row in data["activity"][key])],
        )
    output = BytesIO()
    wb.save(output)
    return output.getvalue()
