import django_filters
from django.db.models import QuerySet

from apps.common.dates import parse_query_boundary


class CreatedAtRangeFilter(django_filters.FilterSet):
    """Границы created_at с включением последнего дня в локальном времени."""

    date_from = django_filters.CharFilter(method="filter_date_from")
    date_to = django_filters.CharFilter(method="filter_date_to")

    def filter_date_from(
        self,
        queryset: QuerySet,
        name: str,  # noqa: ARG002
        value: str,
    ) -> QuerySet:
        boundary = parse_query_boundary(value, field="date_from")
        if boundary is None:
            return queryset
        return queryset.filter(created_at__gte=boundary)

    def filter_date_to(
        self,
        queryset: QuerySet,
        name: str,  # noqa: ARG002
        value: str,
    ) -> QuerySet:
        boundary = parse_query_boundary(value, field="date_to", end_of_day=True)
        if boundary is None:
            return queryset
        return queryset.filter(created_at__lte=boundary)
