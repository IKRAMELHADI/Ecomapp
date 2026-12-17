import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx

from app.core import config

SERVICES = {
    "gateway": "API Gateway (Kong)", "auth": "Auth", "catalog": "Catalogue", "orders": "Commandes",
    "inventory": "Stock", "payments": "Paiement", "dashboard-api": "API Dashboard",
    "spark-orders": "Spark KPI", "data-exporter": "Pipeline Kafka", "collector": "Collecteur web",
}
JOBS = 'job=~"' + "|".join(SERVICES) + '"'
# Kong publie ses propres métriques (kong_*) ; les services publient les noms communs aquasave_*.
RATE = f"sum by(job)(rate(aquasave_http_requests_total{{{JOBS}}}[5m])) or sum by(job)(rate(kong_http_requests_total[5m]))"
ERRORS = (f'sum by(job)(rate(aquasave_http_requests_total{{{JOBS},status_class="5xx"}}[5m]))'
          ' or sum by(job)(rate(kong_http_requests_total{code=~"5.."}[5m]))')
QUERIES = {
    "up": f"min by(job)(up{{{JOBS}}})",
    "ready": f"min by(job)(aquasave_service_ready{{{JOBS}}})",
    "kafka": 'max by(job)(aquasave_kafka_up{job="data-exporter"})',
    "requests": (f"sum by(job)(increase(aquasave_http_requests_total{{{JOBS}}}[5m]))"
                 " or sum by(job)(increase(kong_http_requests_total[5m]))"),
    "error_ratio": f"(({ERRORS}) or (({RATE}) * 0)) / ({RATE})",
    "p95_seconds": (f"histogram_quantile(0.95, sum by(job, le)(rate(aquasave_http_request_duration_seconds_bucket{{{JOBS}}}[5m])))"
                    " or histogram_quantile(0.95, sum by(job, le)(rate(kong_request_latency_ms_bucket[5m]))) / 1000"),
    "alerting": 'max by(job)(ALERTS{alertname=~"AquaSaveServiceUnavailable|DataServiceDown",alertstate="firing"})',
}
# Services sans sonde de dépendances : joignables, ils sont OK.
NO_READINESS = {"gateway", "dashboard-api", "spark-orders", "collector"}
_pool = ThreadPoolExecutor(max_workers=len(QUERIES))


class PrometheusUnavailable(Exception):
    pass


def query(expression):
    response = httpx.get(f"{config.PROMETHEUS_URL}/api/v1/query", params={"query": expression}, timeout=3)
    response.raise_for_status()
    payload = response.json()
    if payload["status"] != "success" or payload["data"]["resultType"] != "vector":
        raise ValueError("Réponse Prometheus invalide")
    samples = {}
    for series in payload["data"]["result"]:
        value = float(series["value"][1])
        if math.isfinite(value):
            samples[series["metric"].get("job")] = value
    return samples


def status(job, reachable, ready):
    if reachable == 0:
        return "down"
    if reachable == 1 and ready in (0, 1):
        return "ok" if ready == 1 else "degraded"
    if reachable == 1 and job in NO_READINESS:
        return "ok"
    return "unknown"


def build():
    try:
        values = list(_pool.map(query, QUERIES.values()))
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
        raise PrometheusUnavailable from None
    metrics = dict(zip(QUERIES, values))
    services = []
    for job, name in SERVICES.items():
        ready = metrics["kafka"].get(job) if job == "data-exporter" else metrics["ready"].get(job)
        services.append({
            "id": job, "name": name, "status": status(job, metrics["up"].get(job), ready),
            "requests_5m": metrics["requests"].get(job), "error_ratio_5m": metrics["error_ratio"].get(job),
            "p95_seconds_5m": metrics["p95_seconds"].get(job), "alert_firing": metrics["alerting"].get(job) == 1,
        })
    return {"observed_at": datetime.now(timezone.utc), "services": services}
