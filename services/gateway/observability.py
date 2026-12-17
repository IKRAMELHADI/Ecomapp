"""Fixed, aggregate Prometheus queries for the Platform Observability view."""

import asyncio
from datetime import datetime, timezone
import math
import os

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
import httpx


SERVICES = {"gateway": "API Gateway", "catalog": "Catalog Service"}
INTEGRATION_SERVICES = {
    "orders": "Orders", "inventory": "Inventory", "payments": "Payments",
    "dashboard-api": "Dashboard data", "spark-orders": "Spark Orders", "data-exporter": "Kafka / data exporter",
}
JOBS = 'job=~"gateway|catalog"'
HTTP_RATE = f"sum by(job)(rate(aquasave_http_requests_total{{{JOBS}}}[5m]))"
HTTP_ERRORS = f'sum by(job)(rate(aquasave_http_requests_total{{{JOBS},status_class="5xx"}}[5m]))'

QUERIES = {
    "up": f"min by(job)(up{{{JOBS}}})",
    "ready": f"min by(job)(aquasave_service_ready{{{JOBS}}})",
    "requests": f"sum by(job)(increase(aquasave_http_requests_total{{{JOBS}}}[5m]))",
    "error_ratio": f"({HTTP_ERRORS} or ({HTTP_RATE} * 0)) / {HTTP_RATE}",
    "p95_seconds": (
        "histogram_quantile(0.95, sum by(job, le)"
        f"(rate(aquasave_http_request_duration_seconds_bucket{{{JOBS}}}[5m])))"
    ),
    "alerting": (
        'max by(job)(ALERTS{alertname="AquaSaveServiceUnavailable",'
        f'{JOBS},alertstate="firing"}})'
    ),
}


async def query(client, endpoint, expression):
    response = await client.get(endpoint, params={"query": expression}, timeout=3.0)
    response.raise_for_status()
    payload = response.json()
    if payload["status"] != "success" or payload["data"]["resultType"] != "vector":
        raise ValueError("Invalid Prometheus response")
    samples = {}
    for series in payload["data"]["result"]:
        job = series["metric"]["job"]
        value = float(series["value"][1])
        if math.isfinite(value):
            samples[job] = value
    return samples


async def summary(request: Request):
    endpoint = os.getenv("PROMETHEUS_URL", "http://127.0.0.1:9090").rstrip("/") + "/api/v1/query"
    client = request.app.state.client
    services_to_show = SERVICES
    expressions = QUERIES
    if os.getenv("AQUASAVE_INTEGRATION_METRICS") == "1":
        services_to_show = {**SERVICES, **INTEGRATION_SERVICES}
        jobs = 'job=~"' + "|".join(services_to_show) + '"'
        expressions = {name: expr.replace(JOBS, jobs) for name, expr in QUERIES.items()}
        expressions["alerting"] = expressions["alerting"].replace(
            'alertname="AquaSaveServiceUnavailable"', 'alertname=~"AquaSaveServiceUnavailable|DataServiceDown"'
        )
        expressions["kafka"] = (
            'max by(job)(aquasave_kafka_up{job="data-exporter"})'
            ' or on(job) max by(job)(market_kafka_up{job="data-exporter"})'
        )
    try:
        values = await asyncio.gather(*(query(client, endpoint, expr) for expr in expressions.values()))
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
        raise HTTPException(503, "Prometheus unavailable") from None
    metrics = dict(zip(expressions, values, strict=True))
    services = []
    for job, name in services_to_show.items():
        reachable = metrics["up"].get(job)
        ready = metrics["ready"].get(job)
        if job == "data-exporter":
            ready = metrics["kafka"].get(job)
        status = "unknown"
        if reachable == 0:
            status = "down"
        elif reachable == 1 and ready in {0, 1}:
            status = "ok" if ready == 1 else "degraded"
        elif reachable == 1 and job in {"dashboard-api", "spark-orders"}:
            status = "ok"
        services.append({
            "id": job,
            "name": name,
            "status": status,
            "requests_5m": metrics["requests"].get(job),
            "error_ratio_5m": metrics["error_ratio"].get(job),
            "p95_seconds_5m": metrics["p95_seconds"].get(job),
            "alert_firing": metrics["alerting"].get(job) == 1,
        })
    return JSONResponse({
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "services": services,
    }, headers={"Cache-Control": "no-store"})
