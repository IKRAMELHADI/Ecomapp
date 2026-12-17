"""Preuve d'observabilité sur la plateforme lancée par docker compose : trace Kong vers Catalogue,
métriques GraphQL, puis panne et retour du Catalogue suivis dans l'API Dashboard, Prometheus et Grafana.

Usage : python observability/demo.py [--hold-seconds 30] [--evidence preuve.json]
Le mot de passe du compte admin est lu dans .env. Le conteneur du Catalogue est arrêté puis relancé.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
QUERY = {"query": "{ products(active: true) { product_id name } }"}


def call(url, method="GET", body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        raw = error.read()
        try:
            return error.code, json.loads(raw)
        except ValueError:
            return error.code, None


def wait_for(check, description, timeout=60):
    # Une interrogation par seconde : le quota de Kong est de 120 appels par minute et par adresse.
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        try:
            value = check()
            if value:
                return value
        except (urllib.error.URLError, OSError, KeyError):
            pass
        time.sleep(1)
    raise RuntimeError(f"Délai dépassé : {description}")


def compose(*args):
    subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True, capture_output=True)


def run(base, prometheus, grafana, jaeger, hold_seconds):
    env = dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines()
               if "=" in line and not line.startswith("#"))
    token = {}

    def login():
        status, body = call(base + "/v1/auth/login", "POST",
                            {"username": "admin", "password": env["AQUASAVE_DEMO_PASSWORD"]})
        if status != 200:
            raise SystemExit(f"Connexion admin refusée ({status})")
        token["value"] = body["access_token"]

    def services():
        status, body = call(base + "/v1/dashboard/services", headers={"Authorization": f"Bearer {token['value']}"})
        if status == 401:
            login()
            return None
        return {item["id"]: item for item in body["services"]} if status == 200 else None

    def snapshot(expected, firing):
        items = services()
        if items and items["gateway"]["status"] == "ok" and items["catalog"]["status"] == expected \
                and items["catalog"]["alert_firing"] is firing:
            return items
        return None

    def graphql(body=QUERY, headers=None):
        return call(base + "/graphql", "POST", body, headers)

    def prom(expression):
        url = prometheus + "/api/v1/query?" + urllib.parse.urlencode({"query": expression})
        return call(url)[1]["data"]["result"]

    def grafana_state(expression, expected):
        url = grafana + "/api/datasources/proxy/uid/aquasave-prometheus/api/v1/query?" \
            + urllib.parse.urlencode({"query": expression})
        for row in call(url)[1]["data"]["result"]:
            if row["metric"].get("job") == "catalog" and int(float(row["value"][1])) == expected:
                return {"catalog_state": expected}
        return None

    def trace(trace_id):
        status, body = call(f"{jaeger}/api/traces/{trace_id}")
        if status != 200 or not body.get("data"):
            return None
        found = body["data"][0]
        spans = [{"service": found["processes"][span["processID"]]["serviceName"], "name": span["operationName"],
                  "id": span["spanID"], "parents": [ref["spanID"] for ref in span["references"]]}
                 for span in found["spans"]]
        kong = {span["id"] for span in spans if span["service"] == "aquasave-gateway"}
        catalog = [span for span in spans if span["service"] == "aquasave-catalog"]
        catalog_ids = {span["id"] for span in catalog}
        if any(kong.intersection(span["parents"]) for span in catalog) and any(
                span["name"] == "GraphQL query" and catalog_ids.intersection(span["parents"]) for span in catalog):
            return spans
        return None

    def graphql_errors():
        rows = prom('aquasave_graphql_operations_total{job="catalog",operation="query",outcome="error"}')
        return sum(float(row["value"][1]) for row in rows)

    login()
    status, dashboard = call(grafana + "/api/dashboards/uid/aquasave-platform")
    assert status == 200 and len(dashboard["dashboard"]["panels"]) >= 6, "tableau Grafana absent"
    state_expression = dashboard["dashboard"]["panels"][0]["targets"][0]["expr"]
    targets = {row["labels"]["job"]: row["health"] for row in call(prometheus + "/api/v1/targets")[1]["data"]["activeTargets"]}
    assert targets.get("catalog") == "up" and targets.get("gateway") == "up", f"cibles Prometheus : {targets}"

    healthy = wait_for(lambda: snapshot("ok", False), "Catalogue OK sans alerte")
    grafana_before = wait_for(lambda: grafana_state(state_expression, 2), "Grafana : Catalogue OK")
    print("Catalogue OK. Trace et métriques en cours.", file=sys.stderr, flush=True)

    trace_id = secrets.token_hex(16)
    status, body = graphql(headers={"traceparent": f"00-{trace_id}-{secrets.token_hex(8)}-01"})
    assert status == 200 and body["data"]["products"], "lecture MongoDB non observée"
    spans = wait_for(lambda: trace(trace_id), "spans Kong et Catalogue reliés dans Jaeger")

    errors_before = graphql_errors()
    status, body = graphql({"query": "{ unknownField }"})
    assert body and body.get("errors"), "erreur GraphQL attendue"
    errors_after = wait_for(lambda: graphql_errors() > errors_before and graphql_errors(), "erreur GraphQL dans Prometheus", 20)

    compose("stop", "catalog")
    stopped_at = time.monotonic()
    try:
        down = wait_for(lambda: snapshot("down", True), "Catalogue indisponible, alerte déclenchée")
        detected_seconds = round(time.monotonic() - stopped_at, 1)
        down_status, _ = graphql()
        assert down_status in (502, 503, 504), f"Kong devait répondre 502, 503 ou 504, pas {down_status}"
        gateway_down = wait_for(lambda: (lambda g: g if (g["error_ratio_5m"] or 0) > 0 else None)(services()["gateway"]),
                                "erreur de Kong visible dans Prometheus")
        grafana_down = wait_for(lambda: grafana_state(state_expression, 0), "Grafana : Catalogue indisponible")
        firing = [row["labels"] for row in call(prometheus + "/api/v1/alerts")[1]["data"]["alerts"]
                  if row["labels"]["alertname"] == "AquaSaveServiceUnavailable" and row["state"] == "firing"]
        print(f"Catalogue arrêté. Alerte déclenchée en {detected_seconds} s.", file=sys.stderr, flush=True)
        time.sleep(hold_seconds)
    finally:
        compose("start", "catalog")

    restored = wait_for(lambda: snapshot("ok", False), "Catalogue rétabli, alerte résolue")
    grafana_up = wait_for(lambda: grafana_state(state_expression, 2), "Grafana : Catalogue rétabli")
    status, body = wait_for(lambda: (lambda r: r if r[0] == 200 else None)(graphql()), "GraphQL rétabli via Kong")
    assert body["data"]["products"]
    print("Catalogue rétabli. Alerte résolue.", file=sys.stderr, flush=True)
    time.sleep(hold_seconds)
    return {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "grafana": {"uid": "aquasave-platform", "panels": len(dashboard["dashboard"]["panels"]),
                    "state_values": [grafana_before, grafana_down, grafana_up]},
        "trace_id": trace_id,
        "trace_spans": spans,
        "graphql_errors_counter": [errors_before, errors_after],
        "catalog_down_gateway_http_status": down_status,
        "alert_detected_seconds": detected_seconds,
        "alerts_firing": firing,
        "catalog": {"initial": healthy["catalog"], "stopped": down["catalog"], "restarted": restored["catalog"]},
        "gateway_stopped": gateway_down,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:5190")
    parser.add_argument("--prometheus", default="http://127.0.0.1:9090")
    parser.add_argument("--grafana", default="http://127.0.0.1:3000")
    parser.add_argument("--jaeger", default="http://127.0.0.1:16686")
    parser.add_argument("--evidence", type=Path, help="Fichier JSON où écrire la preuve")
    parser.add_argument("--hold-seconds", type=int, default=0,
                        help="Temps laissé pour regarder l'interface pendant la panne et après le retour")
    args = parser.parse_args()
    if args.hold_seconds < 0:
        parser.error("--hold-seconds doit être positif ou nul")
    proof = run(args.url.rstrip("/"), args.prometheus, args.grafana, args.jaeger, args.hold_seconds)
    text = json.dumps(proof, indent=2, ensure_ascii=False) + "\n"
    if args.evidence:
        args.evidence.write_text(text, encoding="utf-8")
    print(text, end="")
