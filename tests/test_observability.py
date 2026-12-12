import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx

from services.gateway.app import create_app
from services.gateway.observability import QUERIES


class ObservabilityTests(unittest.TestCase):
    def setUp(self):
        self.samples = {
            "up": {"catalog": 1, "gateway": 1},
            "ready": {"catalog": 0, "gateway": 1},
            "requests": {"gateway": 23},
            "error_ratio": {"gateway": "NaN"},
            "p95_seconds": {"gateway": 0.023},
            "alerting": {"catalog": 1},
        }
        self.prometheus_available = True
        self.enterContext(patch.dict(os.environ, {"PROMETHEUS_URL": "http://prometheus.test"}))
        self.client = self.enterContext(TestClient(create_app(httpx.MockTransport(self.upstream))))

    def upstream(self, request):
        if request.url.host != "prometheus.test":
            return httpx.Response(502)
        if not self.prometheus_available:
            raise httpx.ConnectError("Prometheus unavailable")
        expression = request.url.params["query"]
        key = next(name for name, value in QUERIES.items() if value == expression)
        samples = self.samples[key]
        return httpx.Response(200, json={
            "status": "success",
            "data": {"resultType": "vector", "result": [
                {"metric": {"job": job}, "value": [1, str(value)]} for job, value in samples.items()
            ]},
        })

    def test_summary_represents_degradation_downtime_and_missing_samples(self):
        response = self.client.get("/observability/summary")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        services = {service["id"]: service for service in response.json()["services"]}
        self.assertEqual(services["catalog"]["status"], "degraded")
        self.assertTrue(services["catalog"]["alert_firing"])
        self.assertIsNone(services["catalog"]["requests_5m"])
        self.assertIsNone(services["gateway"]["error_ratio_5m"])
        self.assertEqual(services["gateway"]["p95_seconds_5m"], 0.023)

        self.samples["up"] = {"catalog": 0}
        services = {service["id"]: service for service in self.client.get("/observability/summary").json()["services"]}
        self.assertEqual(services["catalog"]["status"], "down")
        self.assertEqual(services["gateway"]["status"], "unknown")

    def test_prometheus_unavailable(self):
        self.prometheus_available = False
        self.assertEqual(self.client.get("/observability/summary").status_code, 503)

    def test_metrics_count_upstream_failure_exclude_management_traffic(self):
        self.client.get("/health")
        self.client.get("/observability/summary")
        response = self.client.post("/graphql", json={"query": "{ products { product_id } }"})
        self.assertEqual(response.status_code, 502)
        metrics = self.client.get("/metrics").text
        self.assertIn('aquasave_http_requests_total{status_class="5xx"} 1.0', metrics)
        self.assertIn('aquasave_http_requests_total{status_class="2xx"} 0.0', metrics)
        self.assertIn("aquasave_http_request_duration_seconds_count 1.0", metrics)
        self.assertIn("aquasave_service_ready 1.0", metrics)
