from __future__ import annotations

from django.contrib.auth import get_user_model
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.cookies import (
    clear_refresh_cookie,
    get_refresh_from_request,
    set_refresh_cookie,
)
from apps.accounts.permissions import CanManageUsers, IsAdminRole, SameOriginAuthRequest
from apps.accounts.serializers import (
    AccessTokenSerializer,
    LoginSerializer,
    MeSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)
from apps.accounts.services import auth as auth_services
from apps.accounts.services import users as user_services
from apps.common.exceptions import BusinessRuleViolation

User = get_user_model()


class LoginView(APIView):
    permission_classes = [AllowAny, SameOriginAuthRequest]
    authentication_classes = []

    @extend_schema(
        request=LoginSerializer,
        responses={200: AccessTokenSerializer},
        tags=["auth"],
    )
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tokens = auth_services.login(
            username=serializer.validated_data["username"],
            password=serializer.validated_data["password"],
        )
        previous = get_refresh_from_request(request)
        if previous:
            auth_services.logout(refresh_token=previous)
        request._request.security_actor = tokens.user_id
        response = Response({"access": tokens.access}, status=status.HTTP_200_OK)
        set_refresh_cookie(response, tokens.refresh, secure=request.is_secure())
        return response


class RefreshView(APIView):
    permission_classes = [AllowAny, SameOriginAuthRequest]
    authentication_classes = []

    @extend_schema(request=None, responses={200: AccessTokenSerializer}, tags=["auth"])
    def post(self, request: Request) -> Response:
        refresh_token = get_refresh_from_request(request)
        if not refresh_token:
            raise BusinessRuleViolation(
                "Токен обновления отсутствует",
                code="missing_refresh",
                rule="",
                status_code=401,
            )
        tokens = auth_services.refresh_access(refresh_token=refresh_token)
        request._request.security_actor = tokens.user_id
        return Response({"access": tokens.access}, status=status.HTTP_200_OK)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated, SameOriginAuthRequest]

    @extend_schema(request=None, responses={204: None}, tags=["auth"])
    def post(self, request: Request) -> Response:
        auth_services.end_session(user_id=request.user.pk, session_id=request.auth["sid"])
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_refresh_cookie(response, secure=request.is_secure())
        return response


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: MeSerializer}, tags=["auth"])
    def get(self, request: Request) -> Response:
        return Response(MeSerializer(request.user).data)


@extend_schema_view(
    list=extend_schema(responses={200: UserSerializer}, tags=["users"]),
    retrieve=extend_schema(responses={200: UserSerializer}, tags=["users"]),
    create=extend_schema(
        request=UserCreateSerializer,
        responses={201: UserSerializer},
        tags=["users"],
    ),
    partial_update=extend_schema(
        request=UserUpdateSerializer,
        responses={200: UserSerializer},
        tags=["users"],
    ),
)
class UserViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Управление сотрудниками — только администратор."""

    queryset = User.objects.prefetch_related("groups").order_by("username")
    permission_classes = [IsAdminRole]
    http_method_names = ["get", "post", "patch", "head", "options"]
    search_fields = ("username", "full_name", "phone")
    ordering_fields = ("username", "full_name", "date_joined")
    ordering = ("username",)

    def get_permissions(self):
        if self.action in ("create", "partial_update"):
            return [IsAdminRole(), CanManageUsers()]
        return super().get_permissions()

    def get_serializer_class(self):
        if self.action == "create":
            return UserCreateSerializer
        if self.action in ("partial_update", "update"):
            return UserUpdateSerializer
        return UserSerializer

    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = user_services.create_user(**serializer.validated_data)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        user = self.get_object()
        serializer = UserUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = user_services.update_user(user=user, **serializer.validated_data)
        return Response(UserSerializer(updated).data)
