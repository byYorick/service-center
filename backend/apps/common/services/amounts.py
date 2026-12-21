"""Проверки сумм и количества для строк документов."""

from decimal import Decimal

from apps.common.exceptions import BusinessRuleViolation


def non_negative_money(value: Decimal | str, *, field: str, rule: str = "") -> Decimal:
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    if amount < Decimal("0"):
        raise BusinessRuleViolation(
            "Сумма не может быть отрицательной",
            code="negative_amount",
            rule=rule,
            fields={field: ["Значение должно быть ≥ 0"]},
        )
    return amount


def positive_quantity(value: Decimal | str, *, field: str = "quantity") -> Decimal:
    qty = value if isinstance(value, Decimal) else Decimal(str(value))
    if qty <= Decimal("0"):
        raise BusinessRuleViolation(
            "Количество должно быть больше нуля",
            code="non_positive_quantity",
            rule="",
            fields={field: ["Укажите количество больше нуля"]},
        )
    return qty


def catalog_price(value: Decimal | str, *, field: str) -> Decimal:
    if isinstance(value, Decimal):
        amount = value
    else:
        amount = Decimal(str(value))
    if amount < Decimal("0"):
        raise BusinessRuleViolation(
            "Цена не может быть отрицательной",
            code="negative_price",
            rule="",
            fields={field: ["Цена должна быть ≥ 0"]},
        )
    return amount
