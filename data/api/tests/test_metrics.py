import math

from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from app.core import config
from app.main import app
from app.services import freshness, summary
from tests.test_routes import token
from tests.test_summary import NOW, at, write

client = TestClient(app)


def requests(route, status):
    return REGISTRY.get_sample_value("market_http_requests_total",
                                     {"method": "GET", "route": route, "status": status}) or 0


def test_calls_are_counted_by_route_template_and_status(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ORDERS_TABLE", str(tmp_path / "absente"))
    before = (requests("/v1/dashboard/summary", "401"), requests("autre", "404"))

    for day in ("2026-12-01", "2026-12-02", "2026-12-03"):
        client.get("/v1/dashboard/summary", params={"date": day})
    client.get("/v1/inconnue")
    client.get("/metrics")

    assert (requests("/v1/dashboard/summary", "401"), requests("autre", "404")) == (before[0] + 3, before[1] + 1)
    assert requests("/metrics", "200") == 0


def test_a_crash_is_counted_as_500(monkeypatch):
    def broken(day):
        raise RuntimeError("lake injoignable")

    monkeypatch.setattr(summary, "build", broken)
    before = requests("/v1/dashboard/summary", "500")

    response = TestClient(app, raise_server_exceptions=False).get(
        "/v1/dashboard/summary", headers={"Authorization": f"Bearer {token(['analyst'])}"})

    assert (response.status_code, requests("/v1/dashboard/summary", "500")) == (500, before + 1)


def test_kpi_age_is_read_from_the_whole_table(tmp_path, monkeypatch):
    path = str(tmp_path / "orders_per_minute")
    monkeypatch.setattr(config, "ORDERS_TABLE", path)
    write(path, [(at(8, 0), 2, 9_980, at(8, 1)), (at(9, 59), 1, 990, at(9, 59, second=50))])

    freshness.update_kpi_age(now=NOW)

    assert REGISTRY.get_sample_value("market_kpi_age_seconds", {"table": "orders_per_minute"}) == 10


def test_metrics_need_no_token_and_age_is_unknown_without_table(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ORDERS_TABLE", str(tmp_path / "absente"))

    response = client.get("/metrics")

    assert response.status_code == 200
    assert "market_http_request_duration_seconds_bucket" in response.text
    assert math.isnan(REGISTRY.get_sample_value("market_kpi_age_seconds", {"table": "orders_per_minute"}))
