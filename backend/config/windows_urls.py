"""Один адрес для API и сборки React. Каталог медиа напрямую не публикуется."""

from django.conf import settings
from django.http import FileResponse, Http404
from django.urls import re_path
from django.views.decorators.http import require_safe

from config.urls import urlpatterns as api_urls


@require_safe
def frontend(request, asset=None):
    if asset:
        target = settings.WINDOWS_DIST / "assets" / asset
        if not target.is_file() or target.is_symlink():
            raise Http404
        # В Windows системный реестр не всегда задаёт допустимый MIME для модулей JS.
        mime = {".js": "text/javascript", ".css": "text/css"}.get(target.suffix)
        return FileResponse(target.open("rb"), content_type=mime)
    response = FileResponse(
        (settings.WINDOWS_DIST / "index.html").open("rb"), content_type="text/html"
    )
    response["Cache-Control"] = "no-store"
    return response


urlpatterns = [
    *api_urls,
    re_path(r"^assets/(?P<asset>[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)$", frontend),
    re_path(r"^(?!(?:api|assets|media|static)(?:/|$)).*$", frontend),
]
