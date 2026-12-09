from io import StringIO

import yaml
from django.core.management import call_command
from django.urls import reverse


def test_openapi_documents_manager_and_customer_contracts(client):
    response = client.get(reverse("api-schema"))
    assert response.status_code == 200
    schema = yaml.safe_load(response.content)
    paths = schema["paths"]
    assert len(paths) == 29
    confirmation = paths["/api/v1/bookings/confirm/"]["post"]
    assert {parameter["name"] for parameter in confirmation["parameters"]} == {
        "Idempotency-Key",
        "X-CSRFToken",
    }
    assert {"200", "201", "409", "410"} <= set(confirmation["responses"])
    assert "post" in paths["/api/v1/manager/resources/"]
    assert "put" in paths["/api/v1/manager/resources/{resource_id}/schedule/"]
    assert paths["/api/v1/manager/audit/"]["get"]["security"] == [{"cookieAuth": []}]
    lab = paths["/api/v1/lab/runs/"]["post"]
    assert {"200", "400", "403", "404", "409"} <= set(lab["responses"])
    assert lab["security"] == [{"cookieAuth": []}]
    rendered = StringIO()
    call_command("spectacular", validate=True, fail_on_warn=True, stdout=rendered)
