from decimal import Decimal

from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import ZERO_MONEY, PaymentMethod


def positive_amount(
    amount: Decimal | str,
    *,
    field: str = "amount",
    rule: str = "BR-31",
    message: str = "Сумма должна быть больше нуля",
) -> Decimal:
    value = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    if value <= ZERO_MONEY:
        raise BusinessRuleViolation(
            message,
            code="non_positive_amount",
            rule=rule,
            fields={field: ["Укажите сумму больше нуля"]},
        )
    return value


def validate_payment_method(method: str) -> None:
    if method not in PaymentMethod.values:
        raise BusinessRuleViolation(
            "Неизвестный способ оплаты",
            code="invalid_payment_method",
            rule="",
            fields={"method": ["Выберите cash, card или transfer"]},
        )
