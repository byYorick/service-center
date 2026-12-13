"""Загрузка справочника номенклатуры ZIP из JSON-фикстуры."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from django.db import transaction

from apps.warehouse.models import Part, PartCategory
from apps.warehouse.services import catalog as catalog_service

DEFAULT_FIXTURE = Path(__file__).resolve().parent / "data" / "zip_parts_catalog.json"


def load_fixture(path: Path | None = None) -> dict[str, Any]:
    fixture = path or DEFAULT_FIXTURE
    payload = json.loads(fixture.read_text(encoding="utf-8"))
    if not payload.get("categories") or not payload.get("parts"):
        raise ValueError(f"В фикстуре пустые categories или parts: {fixture}")
    return payload


@transaction.atomic
def ensure_zip_catalog(
    *,
    fixture_path: Path | None = None,
    update_existing: bool = False,
    update_price_and_min_stock: bool = False,
    sale_price: str | None = None,
    min_stock: str = "0",
) -> tuple[dict[str, PartCategory], list[Part], dict[str, int]]:
    """Создаёт категории и Part из фикстуры. Возвращает (categories, parts, stats)."""
    payload = load_fixture(fixture_path)
    category_names: list[str] = list(payload["categories"])
    rows: list[dict[str, Any]] = list(payload["parts"])

    categories: dict[str, PartCategory] = {}
    created_cats = 0
    for name in category_names:
        category = PartCategory.objects.filter(name=name, parent__isnull=True).first()
        if category is None:
            category = catalog_service.create_part_category(name=name, parent=None)
            created_cats += 1
        categories[name] = category

    parts: list[Part] = []
    created_parts = 0
    updated_parts = 0
    skipped_parts = 0
    for index, row in enumerate(rows):
        article = str(row["article"]).strip()
        name = str(row["name"]).strip()
        unit = str(row.get("unit") or "шт").strip() or "шт"
        category = categories[str(row["category"])]
        price = sale_price if sale_price is not None else _demo_sale_price(index)
        existing = Part.objects.filter(article=article).first()
        if existing is None:
            part = catalog_service.create_part(
                article=article,
                name=name,
                category=category,
                unit=unit,
                sale_price=price,
                min_stock=min_stock,
            )
            created_parts += 1
            parts.append(part)
            continue
        if update_existing:
            part = catalog_service.update_part(
                part=existing,
                name=name,
                set_category=True,
                category=category,
                unit=unit,
                sale_price=price if update_price_and_min_stock else None,
                min_stock=min_stock if update_price_and_min_stock else None,
            )
            updated_parts += 1
            parts.append(part)
            continue
        skipped_parts += 1
        parts.append(existing)

    stats = {
        "created_categories": created_cats,
        "created_parts": created_parts,
        "updated_parts": updated_parts,
        "skipped_parts": skipped_parts,
    }
    return categories, parts, stats


def _demo_sale_price(index: int) -> str:
    """Стабильная демо-цена продажи, если в фикстуре цен нет."""
    return f"{800 + (index % 25) * 120:.2f}"
