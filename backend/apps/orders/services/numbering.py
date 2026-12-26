"""Единая годовая нумерация заказов и продаж. Вызывать в транзакции документа."""

from apps.orders.models import OrderNumberCounter


def allocate_number(*, year: int) -> str:
    # Блокируем строку счётчика, а не max(number)+1: иначе гонка даст дубликат (BR-13).
    counter, _ = OrderNumberCounter.objects.select_for_update().get_or_create(year=year)
    counter.last_value += 1
    counter.save(update_fields=["last_value"])
    return f"{year}-{counter.last_value:05d}"
