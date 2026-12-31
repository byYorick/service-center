from __future__ import annotations

from decimal import Decimal

from django.db import IntegrityError, transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.common.services.amounts import catalog_price
from apps.warehouse.models import Part, PartCategory, PartParameterDefinition
from apps.warehouse.services.component_parameters import category_tree, invalid
from apps.warehouse.services.part_cards import category_prefix, next_article, save_card
from apps.warehouse.services.storage_locations import resolve_main_cell


def _as_quantity(value: Decimal | str) -> Decimal:
    if isinstance(value, Decimal):
        qty = value
    else:
        qty = Decimal(str(value))
    if qty < Decimal("0"):
        raise BusinessRuleViolation(
            "Минимальный остаток не может быть отрицательным",
            code="negative_min_stock",
            rule="",
            fields={"min_stock": ["Значение должно быть ≥ 0"]},
        )
    return qty


def _check_template(codes: list[str]) -> list[str]:
    if len(codes) != len(set(codes)):
        raise invalid("template", "В шаблоне есть повторяющиеся поля.")
    # Локальные определения уже наследуются всеми потомками своей категории.
    shared = PartParameterDefinition.objects.filter(category_id__isnull=True, code__in=codes)
    if shared.count() != len(codes):
        raise invalid("template", "Добавлять в шаблон можно только общие параметры справочника.")
    return codes


def _check_parent(parent: PartCategory | None) -> None:
    if parent and not PartCategory.objects.filter(pk=parent.pk, is_active=True).exists():
        raise invalid("parent_id", "Выберите активную родительскую категорию.")


@transaction.atomic
def create_part_category(
    *,
    name: str,
    parent: PartCategory | None = None,
    is_active: bool = True,
    template: list[str] | None = None,
) -> PartCategory:
    _check_parent(parent)
    return PartCategory.objects.create(
        template=_check_template(template or []),
        name=name.strip(),
        parent=parent,
        is_active=is_active,
    )


@transaction.atomic
def update_part_category(
    *,
    category: PartCategory,
    name: str | None = None,
    parent: PartCategory | None = None,
    set_parent: bool = False,
    is_active: bool | None = None,
    template: list[str] | None = None,
) -> PartCategory:
    if set_parent:
        tree = category_tree(lock=True)
        category.refresh_from_db()
        if parent is not None and parent.pk == category.pk:
            raise BusinessRuleViolation(
                "Категория не может быть родителем самой себя",
                code="category_parent_self",
                rule="",
                fields={"parent": ["Выберите другую категорию"]},
            )
        if parent is not None and category.pk in tree.ancestors(parent.pk):
            raise invalid("parent_id", "Нельзя переместить категорию в её подкатегорию.")
        if parent is not None and category.parent_id != parent.pk:
            _check_parent(parent)
        category.parent = parent
    if name is not None:
        category.name = name.strip()
    if is_active is not None:
        category.is_active = is_active
    fields = ["updated_at"]
    if template is not None:
        category.template = _check_template(template)
        fields.append("template")
    if set_parent:
        fields.append("parent")
    if name is not None:
        fields.append("name")
    if is_active is not None:
        fields.append("is_active")
    category.save(update_fields=fields)
    return category


@transaction.atomic
def deactivate_part_category(*, category: PartCategory) -> PartCategory:
    category.is_active = False
    category.save(update_fields=["is_active", "updated_at"])
    return category


@transaction.atomic
def create_part(
    *,
    article: str = "",
    cell_code: str = "",
    generate_cell: bool = False,
    card: dict | None = None,
    name: str,
    category: PartCategory | None = None,
    unit: str = "шт",
    sale_price: Decimal | str = "0.00",
    min_stock: Decimal | str = "0",
    is_active: bool = True,
) -> Part:
    article_clean = article.strip() or next_article(category)
    if (
        Part.objects.filter(article=article_clean).exists()
        or Part.objects.filter(sku=article_clean).exists()
    ):
        raise BusinessRuleViolation(
            "Номенклатура с таким артикулом уже существует",
            code="article_taken",
            rule="",
            fields={"article": ["Артикул должен быть уникальным"]},
        )
    part = _create_part(
        article=article_clean,
        sku=article_clean,
        name=name.strip(),
        category=category,
        unit=unit.strip() or "шт",
        sale_price=catalog_price(sale_price, field="sale_price"),
        min_stock=_as_quantity(min_stock),
        is_active=is_active,
    )
    if cell_code or generate_cell:
        if (cell_code and generate_cell) or (
            card and (card.get("location_ids") or card.get("cell_by_resistance"))
        ):
            raise invalid("cell_code", "Выберите один способ назначения ячейки.")
        cell = resolve_main_cell(
            code=cell_code, prefix=category_prefix(category) if generate_cell else ""
        )
        card = {**(card or {}), "location_ids": [cell.pk]}
    return save_card(part, card)


def _create_part(**fields) -> Part:
    try:
        with transaction.atomic():
            return Part.objects.create(**fields)
    except IntegrityError as exc:
        if (
            Part.objects.filter(sku=fields["sku"]).exists()
            or Part.objects.filter(article=fields["article"]).exists()
        ):
            raise invalid("article", "Этот артикул или SKU уже используется.") from exc
        raise


@transaction.atomic
def update_part(
    *,
    part: Part,
    article: str | None = None,
    card: dict | None = None,
    name: str | None = None,
    category: PartCategory | None = None,
    set_category: bool = False,
    unit: str | None = None,
    sale_price: Decimal | str | None = None,
    min_stock: Decimal | str | None = None,
    is_active: bool | None = None,
) -> Part:
    part = Part.objects.select_for_update().get(pk=part.pk)
    fields = ["updated_at"]
    if article is not None:
        article_clean = article.strip()
        if Part.objects.filter(article=article_clean).exclude(pk=part.pk).exists():
            raise BusinessRuleViolation(
                "Номенклатура с таким артикулом уже существует",
                code="article_taken",
                rule="",
                fields={"article": ["Артикул должен быть уникальным"]},
            )
        part.article = article_clean
        fields.append("article")
    if name is not None:
        part.name = name.strip()
        fields.append("name")
    if set_category:
        part.category = category
        fields.append("category")
    if unit is not None:
        part.unit = unit.strip() or "шт"
        fields.append("unit")
    if sale_price is not None:
        part.sale_price = catalog_price(sale_price, field="sale_price")
        fields.append("sale_price")
    if min_stock is not None:
        part.min_stock = _as_quantity(min_stock)
        fields.append("min_stock")
    if is_active is not None:
        part.is_active = is_active
        fields.append("is_active")
    part.save(update_fields=fields)
    return save_card(part, card)


@transaction.atomic
def deactivate_part(*, part: Part) -> Part:
    part.is_active = False
    part.save(update_fields=["is_active", "updated_at"])
    return part
