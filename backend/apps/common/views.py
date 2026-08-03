from django.db import connection
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response


def _database_ok() -> bool:
    try:
        connection.ensure_connection()
    except Exception:  # noqa: BLE001 — health must never raise
        return False
    return True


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
