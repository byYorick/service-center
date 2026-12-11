from decimal import Decimal

from django.db.models import Sum

from apps.common.pagination import StandardPagination
from apps.warehouse.permissions import user_can_view_cost

_ZERO = Decimal("0.00")
_MONEY_SCHEMA = {"type": "string", "format": "decimal", "nullable": True}


class PurchaseListPagination(StandardPagination):
    def paginate_queryset(self, queryset, request, view=None):
        page = super().paginate_queryset(queryset, request, view)
        self.period_total = None
        if user_can_view_cost(request.user):
            total = queryset.aggregate(total=Sum("listed_total", default=_ZERO))["total"]
            self.period_total = f"{total:.2f}"
        return page

    def get_paginated_response(self, data):
        response = super().get_paginated_response(data)
        response.data["period_total"] = self.period_total
        return response

    def get_paginated_response_schema(self, schema):
        result = super().get_paginated_response_schema(schema)
        result["properties"]["period_total"] = _MONEY_SCHEMA
        return result


class SaleListPagination(StandardPagination):
    def paginate_queryset(self, queryset, request, view=None):
        page = super().paginate_queryset(queryset, request, view)
        fields = {"total": Sum("listed_total", default=_ZERO)}
        if user_can_view_cost(request.user):
            fields["cost"] = Sum("listed_cost", default=_ZERO)
        period = queryset.aggregate(**fields)
        self.period_total = f"{period['total']:.2f}"
        self.period_margin = f"{period['total'] - period['cost']:.2f}" if "cost" in period else None
        return page

    def get_paginated_response(self, data):
        response = super().get_paginated_response(data)
        response.data["period_total"] = self.period_total
        response.data["period_margin"] = self.period_margin
        return response

    def get_paginated_response_schema(self, schema):
        result = super().get_paginated_response_schema(schema)
        result["properties"]["period_total"] = {"type": "string", "format": "decimal"}
        result["properties"]["period_margin"] = _MONEY_SCHEMA
        return result
