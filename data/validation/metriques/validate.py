"""Métriques Prometheus de la partie data : débit, lag, panne du job des KPI détectée par alerte, reprise.

Lancer depuis la racine du dépôt : python data/validation/metriques/validate.py
Prérequis : Docker Desktop, et MINIO_ROOT_USER, MINIO_ROOT_PASSWORD, LAKE_*_SECRET, JWT_SECRET dans l'environnement ou dans .env.
Un Prometheus temporaire est lancé avec data/prometheus/ ; il est supprimé à la fin.
"""
import json
import os
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
RUN = OUT / f"run-{STAMP}"

JOB, PRODUCER, PROM = "market-spark-orders", "market-producer-metriques", "market-prometheus-preuve"
PROM_IMAGE = "prom/prometheus:v3.5.0"
PROM_URL = "http://127.0.0.1:9099"
API = "http://127.0.0.1:8010"
API_METRICS = f"{API}/metrics"
# 25 commandes/s, soit 50 messages/s (création, puis confirmation ou refus), comme les mesures du 03/12.
RATE, BEFORE, OUTAGE, AFTER = 25, 30, 60, 30
MESSAGES_PER_S = 2 * RATE
COUNT = RATE * (BEFORE + OUTAGE + AFTER)
TARGET_ALERT_S, TARGET_LAG, TARGET_AGE_S = 10, 1000, 60
CATCH_UP_TIMEOUT = 300
LAG = 'aquasave_kafka_lag_messages{stream="stream_orders",topic="orders.events"}'
EXPECTED = [
    "aquasave_kafka_up", "aquasave_kafka_messages_total", "aquasave_kafka_lag_messages",
    "aquasave_stream_checkpoint_timestamp_seconds", "aquasave_stream_input_rows_total",
    "aquasave_stream_rejected_events_total", "aquasave_stream_late_events_total",
    "aquasave_stream_batch_duration_seconds_bucket", "aquasave_stream_last_batch_timestamp_seconds",
    "aquasave_http_requests_total", "aquasave_http_request_duration_seconds_bucket", "aquasave_kpi_age_seconds",
    "aquasave_service_ready",
]

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())
SECRETS = [v for k, v in ENV.items() if v and (k in ("MINIO_ROOT_PASSWORD", "JWT_SECRET") or k.startswith("LAKE_"))]
STEPS = []


def redact(text):
    for secret in SECRETS:
        if secret:
            text = text.replace(secret, "<secret masqué>")
    return text


def run(key, cmd, check=True):
    p = subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    (RUN / f"{len(STEPS) + 1:02d}-{key}.log").write_text(
        f"Commande : {redact(' '.join(cmd))}\nCode : {p.returncode}\nSTDOUT :\n{redact(p.stdout)}\nSTDERR :\n{redact(p.stderr)}",
        encoding="utf-8",
    )
    STEPS.append({"etape": key, "code": p.returncode})
    print(f"{key} : code {p.returncode}", flush=True)
    if check and p.returncode != 0:
        raise SystemExit(f"{key} en échec, voir {RUN}")
    return p.stdout


def quiet(cmd):
    return subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def running(name):
    return quiet(["docker", "inspect", "-f", "{{.State.Running}}", name]).strip() == "true"


def kafka_total():
    out = quiet(["docker", "exec", "market-kafka", "/opt/kafka/bin/kafka-get-offsets.sh",
                 "--bootstrap-server", "localhost:9092", "--topic", "orders.events"])
    return sum(int(line.split(":")[2]) for line in out.split() if line.startswith("orders.events:"))


def get(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        return r.read().decode("utf-8")


def query(expr):
    try:
        result = json.loads(get(f"{PROM_URL}/api/v1/query?{urlencode({'query': expr})}"))["data"]["result"]
    except OSError:
        return None
    return float(result[0]["value"][1]) if result else None


def firing(name, **labels):
    try:
        alerts = json.loads(get(f"{PROM_URL}/api/v1/alerts"))["data"]["alerts"]
    except OSError:
        return False
    return any(a["state"] == "firing" and a["labels"]["alertname"] == name
               and all(a["labels"].get(k) == v for k, v in labels.items()) for a in alerts)


def api_refused():
    for line in get(API_METRICS).splitlines():
        if line.startswith("aquasave_http_requests_total{") and 'route="/v1/dashboard/summary"' in line and 'status_class="4xx"' in line:
            return float(line.rsplit(" ", 1)[1])
    return 0.0


def wait(what, ok, timeout):
    deadline = time.monotonic() + timeout
    while not ok():
        if time.monotonic() > deadline:
            raise SystemExit(f"{what} : délai dépassé, voir {RUN}")
        time.sleep(1)


def main():
    RUN.mkdir(parents=True)
    compose = ["docker", "compose"]
    quiet(["docker", "rm", "-f", PRODUCER, PROM])
    run("build", compose + ["build", "spark-orders", "dashboard-api"])
    run("plateforme", compose + ["up", "-d", "kafka", "kafka-init", "minio", "minio-init",
                                 "spark-orders", "data-exporter", "dashboard-api"])
    network = quiet(["docker", "inspect", "-f", "{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{end}}",
                     "market-kafka"]).strip()
    run("prometheus", ["docker", "run", "-d", "--name", PROM, "--network", network, "-p", "127.0.0.1:9099:9090",
                       "-v", f"{ROOT / 'data' / 'prometheus'}:/etc/prometheus:ro", PROM_IMAGE])

    for target in ("spark-orders:9108", "data-exporter:9108", "dashboard-api:8000"):
        wait(f"cible {target}", lambda: query(f'up{{instance="{target}"}}') == 1, 240)
    wait("rattrapage initial du job des KPI", lambda: query(LAG) == 0, CATCH_UP_TIMEOUT)

    before_401 = api_refused()
    for _ in range(5):
        try:
            get(f"{API}/v1/dashboard/summary")
        except OSError:
            pass
    api_401 = api_refused() - before_401

    rows, events = [], {}
    run("producteur", compose + ["run", "-d", "--no-deps", "--name", PRODUCER, "spark-orders", "python",
                                 "produce_orders.py", "--count", str(COUNT), "--rate", str(RATE), "--seed", "11"])
    t0 = time.monotonic()

    def sample(phase):
        row = {"t_s": round(time.monotonic() - t0, 1), "phase": phase, "lag": query(LAG),
               "debit": query('sum(rate(aquasave_kafka_messages_total{topic="orders.events"}[20s]))'),
               "up": query('up{instance="spark-orders:9108"}')}
        rows.append(row)
        for name, labels in (("DataServiceDown", {"instance": "spark-orders:9108"}),
                             ("KafkaLagHigh", {"stream": "stream_orders"})):
            if name not in events and firing(name, **labels):
                events[name] = time.monotonic()
        time.sleep(1)
        return row

    while time.monotonic() - t0 < BEFORE:
        rate = sample("avant")["debit"]
    run("arret", ["docker", "kill", JOB])
    killed = time.monotonic()
    restarted_alone = False
    while time.monotonic() - killed < OUTAGE:
        sample("panne")
        restarted_alone = restarted_alone or running(JOB)
    run("relance", ["docker", "start", JOB])
    started = time.monotonic()
    times = {}
    deadline = started + CATCH_UP_TIMEOUT
    while time.monotonic() < deadline:
        row = sample("reprise")
        if row["up"] == 1:
            times.setdefault("cible_revenue", time.monotonic() - started)
        if row["lag"] == 0 and not running(PRODUCER):
            times.setdefault("lag_nul", time.monotonic() - started)
        if "lag_nul" in times and not firing("DataServiceDown", instance="spark-orders:9108") \
                and not firing("KafkaLagHigh", stream="stream_orders"):
            times["alertes_levees"] = time.monotonic() - started
            break

    time.sleep(6)
    exported = query('sum(aquasave_kafka_messages_total{topic="orders.events"})')
    in_kafka = kafka_total()
    names = json.loads(get(f"{PROM_URL}/api/v1/label/__name__/values"))["data"]
    missing = [n for n in EXPECTED if n not in names]
    age = query('aquasave_kpi_age_seconds{table="orders_per_minute"}')
    ready = query('aquasave_service_ready{instance="dashboard-api:8000"}')
    outage_lag = max((r["lag"] or 0) for r in rows if r["phase"] == "panne")
    batch_p95 = query('histogram_quantile(0.95, sum by (le) (rate(aquasave_stream_batch_duration_seconds_bucket'
                      '{stream="stream_orders"}[2m])))')
    quiet(["docker", "rm", "-f", PROM])

    down_delay = events["DataServiceDown"] - killed if "DataServiceDown" in events else None
    lag_delay = events["KafkaLagHigh"] - killed if "KafkaLagHigh" in events else None
    checks = [
        ("toutes les métriques attendues sont collectées", not missing),
        ("messages comptés par l'exporteur = offsets de Kafka", exported == in_kafka),
        (f"débit mesuré à 20 % près du débit envoyé ({MESSAGES_PER_S} messages/s)",
         rate is not None and abs(rate - MESSAGES_PER_S) <= 0.2 * MESSAGES_PER_S),
        ("5 appels sans jeton comptés en 4xx par l'API", api_401 == 5),
        ("API prête : elle lit la table des KPI (aquasave_service_ready = 1)", ready == 1),
        (f"panne du job des KPI détectée par alerte en moins de {TARGET_ALERT_S} s",
         down_delay is not None and down_delay < TARGET_ALERT_S),
        (f"lag visible pendant la panne, alerte au-delà de {TARGET_LAG}", outage_lag > TARGET_LAG and lag_delay is not None),
        ("après relance : lag revenu à 0 et alertes levées", "alertes_levees" in times),
        (f"âge du KPI sous {TARGET_AGE_S} s après la reprise", age is not None and age < TARGET_AGE_S),
    ]
    state = "OK" if all(ok for _, ok in checks) else "ECHEC"
    r2 = lambda v: None if v is None else round(v, 1)
    results = {
        "lance_le": STAMP, "etat": state, "controles": [{"controle": c, "ok": ok} for c, ok in checks],
        "charge": {"commandes": COUNT, "debit_envoye": RATE, "avant_s": BEFORE, "panne_s": OUTAGE},
        "metriques_absentes": missing, "messages_exportes": exported, "messages_kafka": in_kafka,
        "debit_mesure": r2(rate), "appels_401_comptes": api_401,
        "alerte_panne_s": r2(down_delay), "alerte_lag_s": r2(lag_delay), "lag_max_panne": outage_lag,
        "reprise": {k: r2(v) for k, v in times.items()}, "relance_automatique_par_docker": restarted_alone,
        "age_kpi_s": r2(age), "api_prete": ready, "duree_lot_p95_s": r2(batch_p95), "etapes": STEPS,
    }
    (RUN / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    with (RUN / "serie.csv").open("w", encoding="utf-8") as f:
        f.write("t_s,phase,lag,debit,up\n")
        f.writelines(f"{r['t_s']},{r['phase']},{r['lag']},{r2(r['debit'])},{r['up']}\n" for r in rows)
    write_report(results, checks)
    for c, ok in checks:
        print(f"metriques {'OK' if ok else 'ECHEC'} {c}", flush=True)
    print(f"metriques etat={state} rapport={RUN}", flush=True)
    return 0 if state == "OK" else 1


def write_report(r, checks):
    rep = r["reprise"]
    lines = [
        "# Métriques Prometheus de la partie data",
        "",
        f"Exécution UTC : {r['lance_le']}. Statut : **{r['etat']}**.",
        "",
        f"Un Prometheus temporaire collecte toutes les 5 s les cibles de `data/prometheus/prometheus.yml` et évalue "
        f"`alerts.yml`. {r['charge']['commandes']} commandes sont envoyées à {r['charge']['debit_envoye']}/s. "
        f"Après {r['charge']['avant_s']} s, le job des KPI est tué (`docker kill`), reste arrêté "
        f"{r['charge']['panne_s']} s pendant que l'envoi continue, puis est relancé.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        "| Mesure | Valeur |",
        "|---|---|",
        f"| Messages dans Kafka / comptés par l'exporteur | {r['messages_kafka']} / {r['messages_exportes']} |",
        f"| Débit mesuré par Prometheus | {r['debit_mesure']} messages/s |",
        f"| Délai entre l'arrêt du job et l'alerte `DataServiceDown` | {r['alerte_panne_s']} s |",
        f"| Délai entre l'arrêt du job et l'alerte `KafkaLagHigh` | {r['alerte_lag_s']} s |",
        f"| Lag maximal pendant la panne | {r['lag_max_panne']} messages |",
        f"| Après relance : cible de nouveau collectée | {rep.get('cible_revenue')} s |",
        f"| Après relance : lag revenu à 0 | {rep.get('lag_nul')} s |",
        f"| Après relance : alertes levées | {rep.get('alertes_levees')} s |",
        f"| Âge du KPI après la reprise | {r['age_kpi_s']} s |",
        f"| Durée d'un lot, p95 (histogramme) | {r['duree_lot_p95_s']} s |",
        "",
        "Les délais d'alerte comprennent l'intervalle de collecte (5 s) et celui d'évaluation des règles (5 s). "
        "`KafkaLagHigh` attend en plus 15 s au-delà de 1 000 messages. Le lag est lu dans le checkpoint du job, "
        "c'est pourquoi il reste mesuré pendant la panne.",
        "",
        "Fichiers : `serie.csv` (lag, débit et état de la cible chaque seconde), un `.log` par commande, `results.json`.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
