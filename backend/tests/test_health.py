import pytest
from django.urls import reverse


@pytest.mark.django_db
def test_health_endpoint(api_client):
    response = api_client.get(reverse("health"))
    assert response.status_code == 200
    assert response.data["status"] == "ok"
    assert response.data["database"] is True


def test_health_fails_on_unavailable_database(api_client, monkeypatch):
    from django.db import OperationalError

    def unavailable():
        raise OperationalError("private diagnostic detail")

    monkeypatch.setattr("apps.common.views.connection.cursor", unavailable)
    response = api_client.get(reverse("health"))
    assert response.status_code == 503
    assert response.data == {"status": "degraded", "database": False}
