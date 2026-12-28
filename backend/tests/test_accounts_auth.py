from __future__ import annotations

import pytest
from django.contrib.auth.models import Group, Permission
from django.urls import clear_url_caches, path
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import APIView

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.accounts.cookies import REFRESH_COOKIE_NAME
from apps.common.permissions import RolePermission
from tests.factories import make_admin, make_receptionist, make_technician


@pytest.fixture
def api() -> APIClient:
    return APIClient()


def _auth_header(user) -> dict[str, str]:
    access = str(RefreshToken.for_user(user).access_token)
    return {"HTTP_AUTHORIZATION": f"Bearer {access}"}


def _ensure_admin_user_perms(user) -> None:
    admin_group = Group.objects.get(name="admin")
    perms = Permission.objects.filter(
        content_type__app_label="accounts",
        codename__in=["view_user", "add_user", "change_user", "delete_user"],
    )
    admin_group.permissions.set(perms)
    user.groups.set([admin_group])


@pytest.mark.django_db
def test_login_ok(api: APIClient) -> None:
    make_admin(username="boss", password="secret123")
    response = api.post(
        "/api/v1/auth/login/",
        {"username": "boss", "password": "secret123"},
        format="json",
    )
    assert response.status_code == 200
    assert "access" in response.data
    assert REFRESH_COOKIE_NAME in response.cookies
    cookie = response.cookies[REFRESH_COOKIE_NAME]
    assert cookie["httponly"]
    assert str(cookie.get("samesite", "")).lower() == "lax"


@pytest.mark.django_db
def test_login_bad_credentials(api: APIClient) -> None:
    make_admin(username="boss", password="secret123")
    response = api.post(
        "/api/v1/auth/login/",
        {"username": "boss", "password": "wrong"},
        format="json",
    )
    assert response.status_code == 401
    assert response.data["code"] == "invalid_credentials"


@pytest.mark.django_db
def test_login_inactive_user(api: APIClient) -> None:
    make_admin(username="boss", password="secret123", is_active=False)
    response = api.post(
        "/api/v1/auth/login/",
        {"username": "boss", "password": "secret123"},
        format="json",
    )
    assert response.status_code == 401
    assert response.data["code"] == "user_inactive"


@pytest.mark.django_db
def test_refresh_and_logout_blacklist(api: APIClient) -> None:
    make_admin(username="boss", password="secret123")
    login = api.post(
        "/api/v1/auth/login/",
        {"username": "boss", "password": "secret123"},
        format="json",
    )
    assert login.status_code == 200
    refresh_value = login.cookies[REFRESH_COOKIE_NAME].value
    access = login.data["access"]

    api.cookies[REFRESH_COOKIE_NAME] = refresh_value
    refreshed = api.post("/api/v1/auth/refresh/", format="json")
    assert refreshed.status_code == 200
    assert "access" in refreshed.data

    api.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    logout = api.post("/api/v1/auth/logout/", format="json")
    assert logout.status_code == 204
    assert api.get("/api/v1/auth/me/").status_code == 401
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {refreshed.data['access']}")
    assert api.get("/api/v1/auth/me/").status_code == 401

    api.credentials()
    api.cookies[REFRESH_COOKIE_NAME] = refresh_value
    after_logout = api.post("/api/v1/auth/refresh/", format="json")
    assert after_logout.status_code == 401
    assert after_logout.data["code"] == "invalid_refresh"


@pytest.mark.django_db
def test_me_permissions_differ_by_role(api: APIClient) -> None:
    admin = make_admin(username="admin1", password="secret123")
    tech = make_technician(username="tech1", password="secret123")
    _ensure_admin_user_perms(admin)

    admin_me = api.get("/api/v1/auth/me/", **_auth_header(admin))
    tech_me = api.get("/api/v1/auth/me/", **_auth_header(tech))

    assert admin_me.status_code == 200
    assert tech_me.status_code == 200
    assert admin_me.data["role"] == "admin"
    assert tech_me.data["role"] == "technician"
    assert "accounts.view_user" in admin_me.data["permissions"]
    assert "accounts.view_user" not in tech_me.data["permissions"]
    assert set(admin_me.data["permissions"]) != set(tech_me.data["permissions"])


class _RequireViewUser(RolePermission):
    permission_codenames = ("accounts.view_user",)


class _ProtectedPingView(APIView):
    permission_classes = [_RequireViewUser]

    def get(self, _request):
        return Response({"detail": "ok"})


@pytest.mark.django_db
def test_role_permission_rejects_unauthorized(api: APIClient, settings) -> None:
    class _Urls:
        urlpatterns = [
            path("api/v1/test-protected/", _ProtectedPingView.as_view()),
        ]

    settings.ROOT_URLCONF = _Urls
    clear_url_caches()

    receptionist = make_receptionist(username="rec1", password="secret123")
    admin = make_admin(username="admin2", password="secret123")
    _ensure_admin_user_perms(admin)

    denied = api.get("/api/v1/test-protected/", **_auth_header(receptionist))
    assert denied.status_code == 403

    allowed = api.get("/api/v1/test-protected/", **_auth_header(admin))
    assert allowed.status_code == 200
    assert allowed.data["detail"] == "ok"


@pytest.mark.django_db
def test_users_list_admin_only(api: APIClient) -> None:
    admin = make_admin(username="admin3", password="secret123")
    tech = make_technician(username="tech2", password="secret123")
    _ensure_admin_user_perms(admin)

    denied = api.get("/api/v1/users/", **_auth_header(tech))
    assert denied.status_code == 403

    ok = api.get("/api/v1/users/", **_auth_header(admin))
    assert ok.status_code == 200
    assert ok.data["count"] >= 2


@pytest.mark.django_db
def test_admin_creates_user_with_role(api: APIClient) -> None:
    admin = make_admin(username="admin4", password="secret123")
    _ensure_admin_user_perms(admin)

    response = api.post(
        "/api/v1/users/",
        {
            "username": "new_rec",
            "password": "test-valid-pass-2026",
            "full_name": "Новый Приёмщик",
            "phone": "+7000",
            "role": "receptionist",
            "is_active": True,
        },
        format="json",
        **_auth_header(admin),
    )
    assert response.status_code == 201
    assert response.data["role"] == "receptionist"
    assert response.data["full_name"] == "Новый Приёмщик"


def test_auth_cookie_rejects_foreign_origin(api: APIClient) -> None:
    response = api.post(
        "/api/v1/auth/refresh/",
        HTTP_ORIGIN="https://another.example",
        HTTP_SEC_FETCH_SITE="cross-site",
    )
    assert response.status_code == 403
    assert REFRESH_COOKIE_NAME not in response.cookies


@pytest.mark.django_db
def test_refresh_rejects_deactivated_account(api: APIClient) -> None:
    user = make_receptionist()
    api.cookies[REFRESH_COOKIE_NAME] = str(RefreshToken.for_user(user))
    user.is_active = False
    user.save(update_fields=["is_active"])

    response = api.post("/api/v1/auth/refresh/", HTTP_ORIGIN="http://testserver")
    assert response.status_code == 401
    assert response.data["code"] == "invalid_refresh"


@pytest.mark.django_db
def test_last_admin_and_password_reset(api: APIClient) -> None:
    admin = make_admin(password="secret123")
    _ensure_admin_user_perms(admin)
    path = f"/api/v1/users/{admin.pk}/"
    header = _auth_header(admin)
    for patch in ({"role": "technician"}, {"is_active": False}):
        refused = api.patch(path, patch, format="json", **header)
        assert refused.status_code == 409
        assert refused.data["code"] == "last_admin"
    other = make_admin()
    refresh = RefreshToken.for_user(admin)
    result = api.patch(path, {"password": " changed123 "}, format="json", **_auth_header(other))
    assert result.status_code == 200
    assert api.get("/api/v1/auth/me/", **header).status_code == 401
    api.cookies[REFRESH_COOKIE_NAME] = str(refresh)
    rejected = api.post("/api/v1/auth/refresh/")
    assert rejected.status_code == 401
    assert rejected.data["code"] == "invalid_refresh"
    login = api.post(
        "/api/v1/auth/login/",
        {"username": admin.username, "password": " changed123 "},
        format="json",
    )
    assert login.status_code == 200
    assert (
        api.patch(path, {"is_active": False}, format="json", **_auth_header(other)).status_code
        == 200
    )


@pytest.mark.django_db
def test_user_duplicate_keeps_existing_role_and_rejects_blank_password(api):
    admin = make_admin()
    _ensure_admin_user_perms(admin)
    path = "/api/v1/users/"
    auth = _auth_header(admin)
    data = {"username": "operator", "role": "technician", "password": " " * 8}
    invalid = api.post(path, data, format="json", **auth)
    assert invalid.data["code"] == "validation_error"
    data["password"] = "test-password"
    created = api.post(path, data, format="json", **auth)
    assert created.status_code == 201
    data["role"] = "admin"
    duplicate = api.post(path, data, format="json", **auth)
    assert duplicate.data["code"] == "username_taken"
    assert api.get(f"{path}{created.data['id']}/", **auth).data["role"] == "technician"


@pytest.mark.django_db
def test_session_is_not_restored_after_reactivation(api):
    from apps.accounts.services.users import update_user

    user = make_receptionist()
    headers = _auth_header(user)
    assert api.get("/api/v1/auth/me/", **headers).status_code == 200
    update_user(user=user, is_active=False)
    update_user(user=user, is_active=True)
    assert api.get("/api/v1/auth/me/", **headers).status_code == 401
    new_headers = _auth_header(user)
    update_user(user=user, role="technician")
    assert api.get("/api/v1/auth/me/", **new_headers).status_code == 401


@pytest.mark.django_db
def test_secure_login_audit_omits_personal_data_and_credentials(api, monkeypatch):
    from apps.common.security import audit

    events = []
    monkeypatch.setattr(audit, "info", lambda fmt, *args: events.append(fmt % args))
    user = make_receptionist(username="operator-private", password="private-test-pass")
    result = api.post(
        "/api/v1/auth/login/?note=sensitive",
        {"username": user.username, "password": "private-test-pass"},
        format="json",
        secure=True,
    )
    assert result.status_code == 200
    cookie = result.cookies[REFRESH_COOKIE_NAME]
    assert cookie["secure"] and cookie["httponly"] and cookie["samesite"] == "Lax"
    assert cookie["path"] == "/api/v1/auth/"
    assert result["Cache-Control"] == "private, no-store"
    assert f"actor={user.pk} status=200" in events[0]
    assert "auth-login" in events[0]
    for private in (cookie.value, result.data["access"], "private", "sensitive"):
        assert private not in events[0]


@pytest.mark.django_db
def test_password_policy_applies_to_admin_edits(api):
    admin = make_admin()
    _ensure_admin_user_perms(admin)
    target = make_receptionist()
    result = api.patch(
        f"/api/v1/users/{target.pk}/",
        {"password": "1234567890"},
        format="json",
        **_auth_header(admin),
    )
    assert result.status_code == 400
    assert "password" in result.data["fields"]
