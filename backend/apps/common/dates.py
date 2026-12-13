from datetime import datetime, time

from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework.exceptions import ValidationError


def parse_query_boundary(
    raw: str | None, *, field: str, end_of_day: bool = False
) -> datetime | None:
    if not raw:
        return None
    try:
        # parse_datetime принимает и дату без времени, но для date_to нужны все сутки.
        day = parse_date(raw)
        if day is not None:
            value = datetime.combine(day, time.max if end_of_day else time.min)
        else:
            value = parse_datetime(raw)
    except ValueError as exc:
        raise ValidationError({field: ["Укажите корректную дату или дату со временем"]}) from exc

    if value is None:
        raise ValidationError({field: ["Укажите корректную дату или дату со временем"]})
    if timezone.is_naive(value):
        return timezone.make_aware(value, timezone.get_current_timezone())
    return value
