from django.conf import settings
from django.http import HttpResponseNotFound
from django.urls import include, path, re_path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.common.views import health


def private_media_not_found(request, path=None):
    return HttpResponseNotFound()


urlpatterns = [
    re_path(r"^media/private(?:/(?P<path>.*))?$", private_media_not_found),
    path("api/v1/health/", health, name="health"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.clients.urls")),
    path("api/v1/", include("apps.equipment.urls")),
    path("api/v1/", include("apps.warehouse.urls")),
    path("api/v1/", include("apps.diagnostics.urls")),
    path("api/v1/", include("apps.quality.urls")),
    path("api/v1/", include("apps.knowledge.urls")),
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
