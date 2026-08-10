"""Импорт справочника номенклатуры ZIP из фикстуры (только Part / PartCategory).

Запуск:
  python manage.py import_zip_catalog
  python manage.py import_zip_catalog --update
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from apps.warehouse.zip_catalog import DEFAULT_FIXTURE, ensure_zip_catalog


class Command(BaseCommand):
    help = "Импортирует номенклатуру ZIP (категории по линейкам) без остатков."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--fixture",
            type=Path,
            default=DEFAULT_FIXTURE,
            help="Путь к JSON-фикстуре",
        )
        parser.add_argument(
            "--update",
            action="store_true",
            help="Обновить имя, единицу, категорию и цену у существующих артикулов",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        fixture: Path = options["fixture"]
        if not fixture.is_file():
            raise CommandError(f"Фикстура не найдена: {fixture}")

        _, _, stats = ensure_zip_catalog(
            fixture_path=fixture,
            update_existing=options["update"],
            # Чистый импорт справочника — без демо-наценок.
            sale_price="0.00",
            min_stock="0",
        )
        self.stdout.write(
            self.style.SUCCESS(
                "Готово: "
                f"категорий создано={stats['created_categories']}, "
                f"номенклатура создано={stats['created_parts']}, "
                f"обновлено={stats['updated_parts']}, "
                f"пропущено={stats['skipped_parts']}"
            )
        )
