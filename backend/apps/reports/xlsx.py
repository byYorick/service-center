from django.http import HttpResponse
from rest_framework.request import Request


class XlsxReportMixin:
    def perform_content_negotiation(self, request: Request, force: bool = False):
        # XLSX формируется отчётом и возвращается как HttpResponse, вне рендереров DRF.
        if request.query_params.get("format") == "xlsx":
            renderer = self.get_renderers()[0]
            return renderer, renderer.media_type
        return super().perform_content_negotiation(request, force=force)


def xlsx_response(*, name: str, content: bytes) -> HttpResponse:
    response = HttpResponse(
        content, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="{name}.xlsx"'
    return response
