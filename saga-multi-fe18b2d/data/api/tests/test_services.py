import httpx
import pytest

from app.services import platform
from tests.test_routes import client, token

URL = "/v1/dashboard/services"


@pytest.fixture
def prometheus(monkeypatch):
    samples = {
        "up": {"catalog": 1, "gateway": 1, "payments": 0, "data-exporter": 1},
        "ready": {"catalog": 0, "orders": 1},
        "kafka": {"data-exporter": 0},
        "requests": {"gateway": 23},
        "error_ratio": {"gateway": float("nan")},
        "p95_seconds": {"gateway": 0.023},
        "alerting": {"payments": 1},
    }
    by_query = {expression: samples[name] for name, expression in platform.QUERIES.items()}

    def query(expression):
        return {job: value for job, value in by_query[expression].items() if value == value}

    monkeypatch.setattr(platform, "query", query)
    return samples


def admin():
    return {"Authorization": f"Bearer {token(['admin'])}"}


def test_states_of_the_services(prometheus):
    response = client.get(URL, headers=admin())

    assert response.status_code == 200
    services = {s["id"]: s for s in response.json()["services"]}
    assert set(services) == set(platform.SERVICES)
    # Kong n'a pas de sonde de dépendances : joignable suffit.
    assert services["gateway"]["status"] == "ok"
    assert services["catalog"]["status"] == "degraded"
    assert services["payments"]["status"] == "down" and services["payments"]["alert_firing"]
    assert services["data-exporter"]["status"] == "degraded"
    assert services["orders"]["status"] == "unknown"
    assert services["gateway"]["requests_5m"] == 23 and services["gateway"]["error_ratio_5m"] is None
    assert services["gateway"]["p95_seconds_5m"] == 0.023


def test_kong_metrics_are_read_with_the_service_ones():
    assert "kong_http_requests_total" in platform.QUERIES["requests"]
    assert "kong_request_latency_ms_bucket" in platform.QUERIES["p95_seconds"]


def test_only_admin_reads_the_services(prometheus):
    for role in ("analyst", "logistics", "catalog_manager", "customer"):
        assert client.get(URL, headers={"Authorization": f"Bearer {token([role])}"}).status_code == 403
    assert client.get(URL).status_code == 401


def test_prometheus_unavailable(monkeypatch):
    def down(expression):
        raise httpx.ConnectError("refusé")

    monkeypatch.setattr(platform, "query", down)
    response = client.get(URL, headers=admin())
    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
