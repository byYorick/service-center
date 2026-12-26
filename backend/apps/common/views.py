from django.db import connection
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.permissions import CanViewOrEditCompanySettings
from apps.common.serializers import CompanySettingsSerializer, CompanySettingsUpdateSerializer
from apps.common.services import company_settings as company_settings_service


def _database_ok() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            return cursor.fetchone() == (1,)
    except Exception:  # noqa: BLE001 — health must never raise
        return False


@extend_schema(
    responses={
        200: {
            "type": "object",
            "properties": {
                "status": {"type": "string"},
                "database": {"type": "boolean"},
            },
        }
    },
    tags=["health"],
)
@api_view(["GET"])
@permission_classes([AllowAny])
def health(_request: Request) -> Response:
    db_ok = _database_ok()
    payload = {
        "status": "ok" if db_ok else "degraded",
        "database": db_ok,
    }
    http_status = status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    return Response(payload, status=http_status)


class CompanySettingsView(APIView):
    """Единственная запись настроек организации (singleton)."""

    permission_classes = [CanViewOrEditCompanySettings]
    http_method_names = ["get", "patch", "head", "options"]

    @extend_schema(responses={200: CompanySettingsSerializer}, tags=["company-settings"])
    def get(self, request: Request) -> Response:
        row = company_settings_service.get_company_settings()
        return Response(CompanySettingsSerializer(row).data)

    @extend_schema(
        request=CompanySettingsUpdateSerializer,
        responses={200: CompanySettingsSerializer},
        tags=["company-settings"],
    )
    def patch(self, request: Request) -> Response:
        serializer = CompanySettingsUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = company_settings_service.update_company_settings(**serializer.validated_data)
        return Response(CompanySettingsSerializer(updated).data)
