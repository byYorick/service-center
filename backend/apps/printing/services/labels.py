"""Отрисовка монохромных этикеток 30×20 мм (240×160 точек) в Pillow."""

from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from apps.clients.models import Warehouse
from apps.common.exceptions import BusinessRuleViolation
from apps.loaners.models import LoanerItem
from apps.orders.models import RepairOrder
from apps.printing.models import LabelTemplate
from apps.printing.services import barcode as barcode_service
from apps.warehouse.models import LotCondition, StockLot, StorageLocation

# Все геометрические числа — только здесь (план слоя 12).
LABEL_LAYOUTS: dict[str, Any] = {
    "dpi": 203,
    "width_mm": 30,
    "height_mm": 20,
    "width_px": 240,
    "height_px": 160,
    "margin_px": 8,  # ~2 мм при 203 dpi
    "content_width_px": 224,
    "content_height_px": 144,
    "barcode_module_width": 2,
    "barcode_height_px": 56,
    "barcode_y": 52,
    "fonts": {
        "title": 22,
        "body": 16,
        "small": 13,
    },
    "gap_after_title": 4,
    "text_line_gap": 2,
    "font_path": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "font_bold_path": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
}

_CONDITION_MARK: dict[str, str] = {
    LotCondition.NEW: "нов",
    LotCondition.USED: "б/у",
    LotCondition.REFURBISHED: "восст",
}


@dataclass(frozen=True)
class _Fonts:
    title: ImageFont.FreeTypeFont | ImageFont.ImageFont
    body: ImageFont.FreeTypeFont | ImageFont.ImageFont
    small: ImageFont.FreeTypeFont | ImageFont.ImageFont


def _load_fonts() -> _Fonts:
    layout = LABEL_LAYOUTS
    title_size = layout["fonts"]["title"]
    body_size = layout["fonts"]["body"]
    small_size = layout["fonts"]["small"]
    bold = Path(layout["font_bold_path"])
    regular = Path(layout["font_path"])
    if os.name == "nt":
        directory = Path(os.environ["WINDIR"]) / "Fonts"
        regular, bold = directory / "arial.ttf", directory / "arialbd.ttf"
    if bold.is_file() and regular.is_file():
        return _Fonts(
            title=ImageFont.truetype(str(bold), title_size),
            body=ImageFont.truetype(str(regular), body_size),
            small=ImageFont.truetype(str(regular), small_size),
        )
    # Fallback без системного DejaVu (локальные тесты вне Docker).
    return _Fonts(
        title=ImageFont.load_default(),
        body=ImageFont.load_default(),
        small=ImageFont.load_default(),
    )


def _fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_width: int,
) -> str:
    if not text:
        return ""
    if draw.textlength(text, font=font) <= max_width:
        return text
    ellipsis = "…"
    if draw.textlength(ellipsis, font=font) > max_width:
        return ""
    low, high = 0, len(text)
    best = ellipsis
    while low <= high:
        mid = (low + high) // 2
        candidate = text[:mid].rstrip() + ellipsis
        if draw.textlength(candidate, font=font) <= max_width:
            best = candidate
            low = mid + 1
        else:
            high = mid - 1
    return best


def _money_text(value: Decimal | None) -> str:
    if value is None:
        return ""
    quantized = value if isinstance(value, Decimal) else Decimal(str(value))
    return f"{quantized:.2f}".replace(".", ",")


def _draw_barcode(
    draw: ImageDraw.ImageDraw,
    *,
    modules: str,
    x: int,
    y: int,
    module_width: int,
    height: int,
) -> int:
    cursor = x
    for bit in modules:
        if bit == "1":
            draw.rectangle(
                (cursor, y, cursor + module_width - 1, y + height - 1),
                fill=0,
            )
        cursor += module_width
    return cursor - x


def _base_canvas() -> tuple[Image.Image, ImageDraw.ImageDraw, _Fonts, dict[str, Any]]:
    layout = LABEL_LAYOUTS
    image = Image.new("1", (layout["width_px"], layout["height_px"]), color=1)
    draw = ImageDraw.Draw(image)
    return image, draw, _load_fonts(), layout


def _draw_centered_barcode(draw: ImageDraw.ImageDraw, code: str, layout: dict[str, Any]) -> None:
    margin = layout["margin_px"]
    max_w = layout["content_width_px"]
    modules = barcode_service.code128c_modules(code)
    barcode_width = len(modules) * layout["barcode_module_width"]
    if barcode_width > max_w:
        raise BusinessRuleViolation(
            "Штрихкод не умещается в ширину этикетки",
            code="barcode_too_wide",
            rule="",
            fields={},
        )
    barcode_x = margin + (max_w - barcode_width) // 2
    _draw_barcode(
        draw,
        modules=modules,
        x=barcode_x,
        y=layout["barcode_y"],
        module_width=layout["barcode_module_width"],
        height=layout["barcode_height_px"],
    )


PART_MEDIA = {"30x20": (30, 20), "20x20": (20, 20), "15x15": (15, 15)}


def part_pixels(media: str) -> tuple[int, int]:
    width, height = PART_MEDIA[media]
    dpi = LABEL_LAYOUTS["dpi"]
    return round(width * dpi / 25.4), round(height * dpi / 25.4)


def render_part_label(lines: list[dict], media: str = "30x20") -> Image.Image:
    """Печать и предпросмотр используют одни и те же строки и геометрию."""
    image = Image.new("1", part_pixels(media), color=1)
    fonts = _load_fonts()
    layout = LABEL_LAYOUTS
    margin = layout["margin_px"]
    row_height = (image.height - 2 * margin) // len(lines)
    for i, line in enumerate(lines):
        source = fonts.title if line["bold"] else fonts.body
        size = round(line["size"] * layout["dpi"] / 254)
        font = (
            source.font_variant(size=size) if isinstance(source, ImageFont.FreeTypeFont) else source
        )
        text = line["text"]
        left, top, right, bottom = font.getbbox(text)
        glyphs = Image.new("L", (max(1, right - left), max(1, bottom - top)), 255)
        ImageDraw.Draw(glyphs).text((-left, -top), text, font=font, fill=0)
        width = min(glyphs.width, image.width - 2 * margin)
        height = min(glyphs.height, row_height - 2)
        fitted = glyphs.resize((width, height), Image.Resampling.LANCZOS)
        image.paste(
            fitted.convert("1", dither=Image.Dither.NONE),
            (
                {"left": margin, "right": image.width - margin - width}.get(
                    line.get("align"), (image.width - width) // 2
                ),
                margin + i * row_height + (row_height - height) // 2,
            ),
        )
    return image


def render_test_label() -> Image.Image:
    """Проба позиционирования и штрихкода без обращения к рабочим данным."""
    image, draw, fonts, layout = _base_canvas()
    center = layout["width_px"] // 2
    margin = layout["margin_px"]
    draw.rectangle(
        (margin, margin, image.width - margin - 1, image.height - margin - 1), outline=0, width=2
    )
    draw.text((center, 30), "ТЕСТ 30 × 20 мм", font=fonts.title, fill=0, anchor="mm")
    _draw_centered_barcode(draw, "000000", layout)
    draw.text((center, 129), "000000", font=fonts.body, fill=0, anchor="mm")
    return image


def _render_order(obj: RepairOrder) -> Image.Image:
    image, draw, fonts, layout = _base_canvas()
    margin = layout["margin_px"]
    max_w = layout["content_width_px"]
    code = obj.barcode or barcode_service.encode(obj)
    number = _fit_text(draw, obj.number, fonts.title, max_w)
    draw.text((margin, margin), number, font=fonts.title, fill=0)

    _draw_centered_barcode(draw, code, layout)

    accepted = timezone.localtime(obj.accepted_at).strftime("%d.%m.%Y")
    client_name = (obj.client.name if obj.client_id else "").strip()
    surname = client_name.split()[0] if client_name else ""
    bottom_y = layout["barcode_y"] + layout["barcode_height_px"] + layout["text_line_gap"]
    draw.text(
        (margin, bottom_y),
        _fit_text(draw, accepted, fonts.small, max_w // 2),
        font=fonts.small,
        fill=0,
    )
    draw.text(
        (margin + max_w // 2, bottom_y),
        _fit_text(draw, surname, fonts.small, max_w // 2),
        font=fonts.small,
        fill=0,
    )
    return image


def _render_lot(obj: StockLot) -> Image.Image:
    image, draw, fonts, layout = _base_canvas()
    margin = layout["margin_px"]
    max_w = layout["content_width_px"]
    code = obj.barcode or barcode_service.encode(obj)
    article = _fit_text(draw, obj.part.article, fonts.title, max_w)
    draw.text((margin, margin), article, font=fonts.title, fill=0)

    _draw_centered_barcode(draw, code, layout)

    name = _fit_text(draw, obj.part.name, fonts.body, max_w)
    bottom_y = layout["barcode_y"] + layout["barcode_height_px"] + layout["text_line_gap"]
    draw.text((margin, bottom_y), name, font=fonts.body, fill=0)

    mark = _CONDITION_MARK.get(obj.condition, obj.condition)
    price = obj.sale_price if obj.sale_price is not None else obj.part.sale_price
    meta = _fit_text(draw, f"{mark}  {_money_text(price)}", fonts.small, max_w)
    draw.text(
        (margin, bottom_y + layout["fonts"]["body"] + layout["text_line_gap"]),
        meta,
        font=fonts.small,
        fill=0,
    )
    return image


def _render_loaner_item(obj: LoanerItem) -> Image.Image:
    image, draw, fonts, layout = _base_canvas()
    margin = layout["margin_px"]
    max_w = layout["content_width_px"]
    code = obj.barcode or barcode_service.encode(obj)
    inventory = _fit_text(draw, obj.inventory_no, fonts.title, max_w)
    draw.text((margin, margin), inventory, font=fonts.title, fill=0)

    _draw_centered_barcode(draw, code, layout)

    bottom_y = layout["barcode_y"] + layout["barcode_height_px"] + layout["text_line_gap"]
    draw.text(
        (margin, bottom_y),
        _fit_text(draw, "подменный фонд", fonts.body, max_w),
        font=fonts.body,
        fill=0,
    )
    return image


def _render_warehouse(obj: Warehouse | StorageLocation) -> Image.Image:
    image, draw, fonts, layout = _base_canvas()
    margin = layout["margin_px"]
    max_w = layout["content_width_px"]
    code = obj.barcode or barcode_service.encode(obj)
    title = _fit_text(draw, obj.code or obj.name, fonts.title, max_w)
    draw.text((margin, margin), title, font=fonts.title, fill=0)

    _draw_centered_barcode(draw, code, layout)

    bottom_y = layout["barcode_y"] + layout["barcode_height_px"] + layout["text_line_gap"]
    caption = f"{obj.warehouse.code} / {obj.name}" if isinstance(obj, StorageLocation) else obj.name
    draw.text(
        (margin, bottom_y),
        _fit_text(draw, caption, fonts.body, max_w),
        font=fonts.body,
        fill=0,
    )
    return image


_RENDERERS = {
    LabelTemplate.ORDER: _render_order,
    LabelTemplate.LOT: _render_lot,
    LabelTemplate.LOANER_ITEM: _render_loaner_item,
    LabelTemplate.WAREHOUSE: _render_warehouse,
    LabelTemplate.LOCATION: _render_warehouse,
}


def render(*, template: str, obj: Any) -> Image.Image:
    """Монохромная этикетка 240×160, 1 пиксель = 1 точка головки."""
    renderer = _RENDERERS.get(template)
    if renderer is None:
        raise BusinessRuleViolation(
            "Неизвестный шаблон этикетки",
            code="invalid_label_template",
            rule="",
            fields={"template": ["Неизвестный шаблон"]},
        )
    image = renderer(obj)
    expected = (LABEL_LAYOUTS["width_px"], LABEL_LAYOUTS["height_px"])
    if image.size != expected:
        raise BusinessRuleViolation(
            "Некорректный размер этикетки",
            code="invalid_label_size",
            rule="",
            fields={},
        )
    return image
