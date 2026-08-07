"""Добор покрытия warehouse/services/catalog.py (слой 15, порог склада ≥90%)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.common.exceptions import BusinessRuleViolation
from apps.warehouse.services import catalog as catalog_service
from tests.factories import PartCategoryFactory, PartFactory


@pytest.mark.django_db
def test_create_and_update_part_category() -> None:
    parent = catalog_service.create_part_category(name="Родитель")
    child = catalog_service.create_part_category(name="Дочерняя", parent=parent)
    assert child.parent_id == parent.pk

    updated = catalog_service.update_part_category(
        category=child,
        name="Переименована",
        parent=None,
        set_parent=True,
        is_active=True,
    )
    assert updated.name == "Переименована"
    assert updated.parent_id is None

    with pytest.raises(BusinessRuleViolation) as exc:
        catalog_service.update_part_category(
            category=parent,
            parent=parent,
            set_parent=True,
        )
    assert exc.value.code == "category_parent_self"

    deactivated = catalog_service.deactivate_part_category(category=parent)
    assert deactivated.is_active is False


@pytest.mark.django_db
def test_update_part_validations_and_fields() -> None:
    part = catalog_service.create_part(
        article="CAT-1",
        name="Деталь",
        sale_price=Decimal("10.00"),
        min_stock="1",
    )
    other = PartFactory(article="CAT-2")
    category = PartCategoryFactory()

    with pytest.raises(BusinessRuleViolation) as exc:
        catalog_service.update_part(part=part, article=other.article)
    assert exc.value.code == "article_taken"

    with pytest.raises(BusinessRuleViolation) as exc:
        catalog_service.create_part(article="X", name="Y", sale_price="-1")
    assert exc.value.code == "negative_price"

    with pytest.raises(BusinessRuleViolation) as exc:
        catalog_service.create_part(article="Z", name="Y", min_stock="-1")
    assert exc.value.code == "negative_min_stock"

    updated = catalog_service.update_part(
        part=part,
        name="Новое",
        category=category,
        set_category=True,
        unit="уп",
        sale_price="12.50",
        min_stock="3",
        is_active=True,
    )
    assert updated.name == "Новое"
    assert updated.category_id == category.pk
    assert updated.unit == "уп"
    assert updated.sale_price == Decimal("12.50")
    assert updated.min_stock == Decimal("3")
