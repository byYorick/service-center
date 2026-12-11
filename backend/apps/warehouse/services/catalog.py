from __future__ import annotations

from decimal import Decimal

from django.db import IntegrityError, transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.warehouse.models import Part, PartCategory
from apps.warehouse.services.component_parameters import category_tree, invalid


def _as_money(value: Decimal | str) -> Decimal:
    if isinstance(value, Decimal):
        amount = value
    else:
        amount = Decimal(str(value))
    if amount < Decimal("0"):
        raise BusinessRuleViolation(
            "Цена не может быть отрицательной",
            code="negative_price",
            rule="",
            fields={"sale_price": ["Цена должна быть ≥ 0"]},
        )
    return amount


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


@transaction.atomic
def create_part_category(
    *,
    name: str,
    parent: PartCategory | None = None,
    is_active: bool = True,
) -> PartCategory:
    return PartCategory.objects.create(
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
        category.parent = parent
    if name is not None:
        category.name = name.strip()
    if is_active is not None:
        category.is_active = is_active
    fields = ["updated_at"]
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
    article: str,
    name: str,
    category: PartCategory | None = None,
    unit: str = "шт",
    sale_price: Decimal | str = "0.00",
    min_stock: Decimal | str = "0",
    is_active: bool = True,
) -> Part:
    article_clean = article.strip()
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
    return _create_part(
        article=article_clean,
        sku=article_clean,
        name=name.strip(),
        category=category,
        unit=unit.strip() or "шт",
        sale_price=_as_money(sale_price),
        min_stock=_as_quantity(min_stock),
        is_active=is_active,
    )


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
        part.sale_price = _as_money(sale_price)
        fields.append("sale_price")
    if min_stock is not None:
        part.min_stock = _as_quantity(min_stock)
        fields.append("min_stock")
    if is_active is not None:
        part.is_active = is_active
        fields.append("is_active")
    part.save(update_fields=fields)
    return part


@transaction.atomic
def deactivate_part(*, part: Part) -> Part:
    part.is_active = False
    part.save(update_fields=["is_active", "updated_at"])
    return part
