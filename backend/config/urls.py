from django.conf import settings
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.common.views import health

urlpatterns = [
    path("api/v1/health/", health, name="health"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.clients.urls")),
    path("api/v1/", include("apps.warehouse.urls")),
    path("api/v1/", include("apps.orders.urls")),
    path("api/v1/", include("apps.trade.urls")),
    path("api/v1/", include("apps.common.urls")),
    path("api/v1/", include("apps.finance.urls")),
    path("api/v1/", include("apps.loaners.urls")),
    path("api/v1/", include("apps.printing.urls")),
    path("api/v1/", include("apps.documents.urls")),
    path("api/v1/", include("apps.reports.urls")),
]

if settings.DEBUG:
    urlpatterns += [
        path(
            "api/docs/",
            SpectacularSwaggerView.as_view(url_name="schema"),
            name="swagger-ui",
        ),
    ]
