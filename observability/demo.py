"""Live observability verification using a dedicated Catalog process and database."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from uuid import uuid4

import httpx

from services.catalog.seed import seed
from services.catalog.storage import connect


QUERY = {"query": "{ products(active: true) { product_id name } }"}


def wait_for(check, description, timeout=40):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        try:
            value = check()
            if value:
                return value
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"Timed out: {description}")


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=12)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def port_is_free(port):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", port))


def run(hold_seconds=0):
    catalog_port = int(os.getenv("AQUASAVE_CATALOG_PORT", "8000"))
    gateway_port = int(os.getenv("AQUASAVE_GATEWAY_PORT", "8080"))
    if catalog_port == gateway_port:
        raise ValueError("Catalog and Gateway must use different ports")
    for port in (catalog_port, gateway_port):
        port_is_free(port)
    catalog = f"http://127.0.0.1:{catalog_port}"
    gateway = f"http://127.0.0.1:{gateway_port}"
    prometheus = f"http://127.0.0.1:{os.getenv('AQUASAVE_PROMETHEUS_PORT', '9090')}"
    grafana = f"http://127.0.0.1:{os.getenv('AQUASAVE_GRAFANA_PORT', '3000')}"
    jaeger = f"http://127.0.0.1:{os.getenv('AQUASAVE_JAEGER_PORT', '16686')}"
    database = f"catalog_observability_demo_{uuid4().hex}"
    env = {
        **os.environ,
        "CATALOG_MONGO_DB": database,
        "CATALOG_API_URL": catalog,
        "PROMETHEUS_URL": prometheus,
        "OTEL_EXPORTER_OTLP_ENDPOINT": f"http://127.0.0.1:{os.getenv('AQUASAVE_OTLP_PORT', '4318')}",
        "OTEL_BSP_SCHEDULE_DELAY": "250",
    }
    env.pop("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", None)
    processes = []

    def start(module, port):
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", module, "--host", "127.0.0.1", "--port", str(port),
             "--no-proxy-headers", "--log-level", "warning"], env=env,
        )
        processes.append(process)

        def healthy():
            if process.poll() is not None:
                raise RuntimeError(f"{module} exited with code {process.returncode}")
            return client.get(f"http://127.0.0.1:{port}/health").is_success

        wait_for(healthy, f"{module} startup")
        return process

    def snapshot(expected, firing):
        data = client.get(gateway + "/observability/summary").raise_for_status().json()
        services = {item["id"]: item for item in data["services"]}
        if (services["gateway"]["status"] == "ok" and services["catalog"]["status"] == expected
                and services["catalog"]["alert_firing"] is firing):
            return data
        return None

    def grafana_catalog_state(expression, expected):
        panel_url = grafana + "/api/datasources/proxy/uid/aquasave-prometheus/api/v1/query"
        payload = client.get(panel_url, params={"query": expression}).raise_for_status().json()
        for row in payload["data"]["result"]:
            if row["metric"].get("job") == "catalog":
                state = int(float(row["value"][1]))
                if state == expected:
                    return {"catalog_state": state}
        return None

    def trace_evidence(trace_id):
        response = client.get(f"{jaeger}/api/traces/{trace_id}")
        if not response.is_success or not response.json().get("data"):
            return None
        trace = response.json()["data"][0]
        spans = [
            {"service": trace["processes"][span["processID"]]["serviceName"],
             "name": span["operationName"], "id": span["spanID"],
             "parents": [ref["spanID"] for ref in span["references"] if ref["refType"] == "CHILD_OF"]}
            for span in trace["spans"]
        ]
        gateway_spans = [span for span in spans if span["service"] == "aquasave-gateway"]
        catalog_spans = [span for span in spans if span["service"] == "aquasave-catalog"]
        gateway_ids = {span["id"] for span in gateway_spans}
        catalog_ids = {span["id"] for span in catalog_spans}
        if (any(gateway_ids.intersection(span["parents"]) for span in catalog_spans)
                and any(span["name"] == "GraphQL query" and catalog_ids.intersection(span["parents"])
                        for span in catalog_spans)):
            return spans
        return None

    with httpx.Client(timeout=5, trust_env=False) as client, connect() as mongo:
        dashboard = client.get(grafana + "/api/dashboards/uid/aquasave-platform").raise_for_status().json()["dashboard"]
        assert len(dashboard["panels"]) >= 6, "Grafana panels missing"
        targets = client.get(prometheus + "/api/v1/targets").raise_for_status().json()["data"]["activeTargets"]
        target_ports = {target["labels"]["job"]: target["labels"]["instance"].rsplit(":", 1)[-1] for target in targets}
        if target_ports.get("catalog") != str(catalog_port) or target_ports.get("gateway") != str(gateway_port):
            raise RuntimeError("Prometheus targets do not match the requested demo ports")
        try:
            mongo.admin.command("ping")
            seed(mongo[database]["products"])
            catalog_process = start("main:app", catalog_port)
            start("services.gateway.app:app", gateway_port)
            healthy = wait_for(lambda: snapshot("ok", False), "healthy targets and cleared alert")
            state_expression = dashboard["panels"][0]["targets"][0]["expr"]
            grafana_before = wait_for(lambda: grafana_catalog_state(state_expression, 2), "Grafana healthy")
            print("Catalog OK. Collecting metrics and traces.", file=sys.stderr, flush=True)
            response = client.post(gateway + "/graphql", json=QUERY).raise_for_status()
            assert response.json()["data"]["products"], "MongoDB reads not observed"
            trace_id = response.headers["x-trace-id"]
            trace = wait_for(lambda: trace_evidence(trace_id), "correlated Gateway and Catalog spans")
            invalid = client.post(gateway + "/graphql", json={"query": "{ unknownField }"}).raise_for_status()
            assert invalid.json()["errors"], "expected a GraphQL execution error"
            for _ in range(5):
                client.post(gateway + "/graphql", json=QUERY).raise_for_status()

            def observed_metrics():
                data = snapshot("ok", False)
                if data and all(item["requests_5m"] and item["p95_seconds_5m"] is not None
                                for item in data["services"]):
                    return data
                return None

            measured = wait_for(observed_metrics, "HTTP count and p95 in Prometheus")
            graphql_metrics = client.get(catalog + "/metrics").raise_for_status().text
            assert 'aquasave_graphql_operations_total{operation="query",outcome="error"} 1.0' in graphql_metrics

            stop(catalog_process)
            assert client.post(gateway + "/graphql", json=QUERY).status_code == 502
            def outage():
                data = snapshot("down", True)
                if data:
                    gateway_sample = next(item for item in data["services"] if item["id"] == "gateway")
                    if (gateway_sample["error_ratio_5m"] or 0) > 0:
                        return data
                return None

            down = wait_for(outage, "scrape failure, HTTP error and firing alert")
            grafana_down = wait_for(lambda: grafana_catalog_state(state_expression, 0), "Grafana outage")
            print("Catalog stopped. Alert firing.", file=sys.stderr, flush=True)
            time.sleep(hold_seconds)

            start("main:app", catalog_port)
            restored = wait_for(lambda: snapshot("ok", False), "recovered Catalog and resolved alert")
            grafana_up = wait_for(lambda: grafana_catalog_state(state_expression, 2), "Grafana recovery")
            assert client.post(gateway + "/graphql", json=QUERY).raise_for_status().json()["data"]["products"]
            print("Catalog recovered. Alert resolved.", file=sys.stderr, flush=True)
            time.sleep(hold_seconds)
            return {
                "recorded_at": datetime.now(timezone.utc).isoformat(),
                "grafana": {"uid": dashboard["uid"], "panels": len(dashboard["panels"]),
                            "state_values": [grafana_before, grafana_down, grafana_up]},
                "trace_id": trace_id,
                "trace_spans": trace,
                "graphql_error_metrics_verified": True,
                "catalog_down_gateway_http_status": 502,
                "snapshots": {"initial": healthy, "after_requests": measured, "catalog_stopped": down,
                              "catalog_restarted": restored},
            }
        finally:
            for process in reversed(processes):
                stop(process)
            mongo.drop_database(database)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, help="Optional JSON output for the demo")
    parser.add_argument("--hold-seconds", type=int, default=0,
                        help="Time to inspect the UI while the alert is firing and after recovery")
    args = parser.parse_args()
    if args.hold_seconds < 0:
        parser.error("--hold-seconds must be non-negative")
    evidence = json.dumps(run(args.hold_seconds), indent=2, ensure_ascii=False) + "\n"
    if args.evidence:
        args.evidence.write_text(evidence)
    print(evidence, end="")
