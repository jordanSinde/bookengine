import pytest
from django.db import connection
from django.urls import reverse


@pytest.mark.django_db
def test_health_reports_available_postgresql(client):
    response = client.get(reverse("health"))

    assert connection.vendor == "postgresql"
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
