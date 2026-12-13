import math
import time

from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from app.core import config
from app.main import app
from app.services import freshness, summary
from tests.test_routes import token
from tests.test_summary import NOW, at, write

client = TestClient(app)


def requests(route, status_class):
    return REGISTRY.get_sample_value("aquasave_http_requests_total",
                                     {"method": "GET", "route": route, "status_class": status_class}) or 0


def ready():
    return REGISTRY.get_sample_value("aquasave_service_ready")


def test_calls_are_counted_by_route_template_and_status_class(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ORDERS_TABLE", str(tmp_path / "absente"))
    before = (requests("/v1/dashboard/summary", "4xx"), requests("autre", "4xx"))

    for day in ("2026-12-01", "2026-12-02", "2026-12-03"):
        client.get("/v1/dashboard/summary", params={"date": day})
    client.get("/v1/inconnue")
    client.get("/metrics")

    assert (requests("/v1/dashboard/summary", "4xx"), requests("autre", "4xx")) == (before[0] + 3, before[1] + 1)
    assert requests("/metrics", "2xx") == 0


def test_a_crash_is_counted_as_500(monkeypatch):
    def broken(day):
        raise RuntimeError("lake injoignable")

    monkeypatch.setattr(summary, "build", broken)
    before = requests("/v1/dashboard/summary", "5xx")

    response = TestClient(app, raise_server_exceptions=False).get(
        "/v1/dashboard/summary", headers={"Authorization": f"Bearer {token(['analyst'])}"})

    assert (response.status_code, requests("/v1/dashboard/summary", "5xx")) == (500, before + 1)


def test_kpi_age_is_read_from_the_whole_table(tmp_path, monkeypatch):
    path = str(tmp_path / "orders_per_minute")
    monkeypatch.setattr(config, "ORDERS_TABLE", path)
    write(path, [(at(8, 0), 2, 9_980, at(8, 1)), (at(9, 59), 1, 990, at(9, 59, second=50))])

    freshness.update_kpi_age(now=NOW)

    assert REGISTRY.get_sample_value("aquasave_kpi_age_seconds", {"table": "orders_per_minute"}) == 10
    assert ready() == 1


def test_metrics_need_no_token_and_age_is_unknown_without_table(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ORDERS_TABLE", str(tmp_path / "absente"))

    response = client.get("/metrics")

    assert response.status_code == 200
    assert "aquasave_http_request_duration_seconds_bucket" in response.text
    assert math.isnan(REGISTRY.get_sample_value("aquasave_kpi_age_seconds", {"table": "orders_per_minute"}))
    assert ready() == 0


def test_metrics_answer_quickly_when_minio_is_unreachable(monkeypatch):
    monkeypatch.setenv("MINIO_ENDPOINT", "http://127.0.0.1:1")
    monkeypatch.setattr(config, "ORDERS_TABLE", "s3://consumption/minio-injoignable")

    start = time.monotonic()
    response = client.get("/metrics")

    assert (response.status_code, ready()) == (200, 0)
    assert time.monotonic() - start < 2


def test_latency_uses_the_buckets_of_the_other_services():
    client.get("/v1/inconnue")

    lines = client.get("/metrics").text.splitlines()
    bounds = {line.split('le="')[1].split('"')[0] for line in lines
              if line.startswith("aquasave_http_request_duration_seconds_bucket")}

    assert bounds == {"0.005", "0.01", "0.025", "0.05", "0.1", "0.25", "0.5", "1.0", "2.5", "5.0", "10.0", "+Inf"}
