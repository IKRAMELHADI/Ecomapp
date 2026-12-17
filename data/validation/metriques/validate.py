"""Métriques Prometheus de la partie data : panne détectée en moins de 10 s (avant/après), débit, lag, reprise.

Lancer depuis la racine du dépôt : python data/validation/metriques/validate.py
Prérequis : Docker Desktop, AQUASAVE_JWT_SECRET, LAKE_API_SECRET, LAKE_STREAMING_SECRET et LAKE_EXPORTER_SECRET dans
l'environnement ou dans .env, Kafka (topics créés) et MinIO (comptes créés) démarrés : docker start market-kafka market-minio
Deux Prometheus temporaires collectent les mêmes cibles pendant les mêmes pannes : « avant » avec l'ancienne
configuration (5 s / 4 s / 5 s), « après » avec data/prometheus/. Ils sont supprimés à la fin.
"""
import json
import os
import random
import shutil
import statistics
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

JOB, KAFKA, PRODUCER = "market-spark-orders", "market-kafka", "market-producer-metriques"
PROM_IMAGE = "prom/prometheus:v3.5.0"
PROMS = {"avant": ("market-prometheus-avant", 9098), "apres": ("market-prometheus-preuve", 9099)}
URLS = {label: f"http://127.0.0.1:{port}" for label, (_, port) in PROMS.items()}
PROM_URL = URLS["apres"]
API = "http://127.0.0.1:8010"
API_METRICS = f"{API}/metrics"
TARGETS = {"market-spark-orders": "spark-orders:9108", "market-data-exporter": "data-exporter:9108",
           "market-dashboard-api": "dashboard-api:8000"}
EXPORTER = TARGETS["market-data-exporter"]
# Pire cas de « après » : collecte (3 s) + délai du job + évaluation (1 s), voir data/prometheus/prometheus.yml.
BOUND = {"spark-orders:9108": 5, "data-exporter:9108": 6, "dashboard-api:8000": 7, "kafka": 6}
ROUNDS, KAFKA_KILLS, ALERT_WAIT, RECOVERY_TIMEOUT = 3, 2, 30, 240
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
# Configuration du 03/12 au 12/12, gardée ici pour la comparaison.
OLD_CONFIG = """global:
  scrape_interval: 5s
  scrape_timeout: 4s
  evaluation_interval: 5s
rule_files:
  - alerts.yml
scrape_configs:
  - job_name: data-exporter
    static_configs:
      - targets: ["data-exporter:9108"]
  - job_name: spark
    static_configs:
      - targets: ["spark-orders:9108", "spark-alerts:9108", "ingest-raw:9108", "stage-events:9108"]
  - job_name: dashboard-api
    static_configs:
      - targets: ["dashboard-api:8000"]
"""

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())
SECRETS = [v for k, v in ENV.items() if v and (k in ("MINIO_ROOT_PASSWORD", "AQUASAVE_JWT_SECRET") or k.startswith("LAKE_"))]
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


def instant(text):
    # Docker et Prometheus écrivent en RFC 3339 UTC avec jusqu'à 9 décimales, que fromisoformat ne lit pas toujours.
    head, _, frac = text.strip().rstrip("Z").partition(".")
    return datetime.fromisoformat(head).replace(tzinfo=timezone.utc).timestamp() + float(f"0.{frac or 0}")


def finished_at(name):
    return instant(quiet(["docker", "inspect", "-f", "{{.State.FinishedAt}}", name]))


def kafka_total():
    out = quiet(["docker", "exec", KAFKA, "/opt/kafka/bin/kafka-get-offsets.sh",
                 "--bootstrap-server", "localhost:9092", "--topic", "orders.events"])
    return sum(int(line.split(":")[2]) for line in out.split() if line.startswith("orders.events:"))


def get(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        return r.read().decode("utf-8")


def query(expr, url=PROM_URL):
    try:
        result = json.loads(get(f"{url}/api/v1/query?{urlencode({'query': expr})}"))["data"]["result"]
    except OSError:
        return None
    return float(result[0]["value"][1]) if result else None


def alerts(url=PROM_URL):
    try:
        return [a for a in json.loads(get(f"{url}/api/v1/alerts"))["data"]["alerts"] if a["state"] == "firing"]
    except OSError:
        return []


def firing(name, url=PROM_URL, **labels):
    return any(a["labels"]["alertname"] == name and all(a["labels"].get(k) == v for k, v in labels.items())
               for a in alerts(url))


def active_at(name, instance, url=PROM_URL):
    # Sans « for: », activeAt est l'évaluation où l'alerte s'est déclenchée : mesure exacte, sans sondage.
    for a in alerts(url):
        if a["labels"]["alertname"] == name and a["labels"].get("instance") == instance:
            return instant(a["activeAt"])
    return None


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


def recovered():
    for url in URLS.values():
        if any(query(f'up{{instance="{t}"}}', url) != 1 for t in TARGETS.values()):
            return False
        if query("aquasave_kafka_up", url) != 1:
            return False
        if any(a["labels"].get("instance") in TARGETS.values()
               and a["labels"]["alertname"] in ("DataServiceDown", "KafkaUnreachable") for a in alerts(url)):
            return False
    return True


def outage(n, container, alert, instance, target):
    run(f"panne-{n:02d}-{container}", ["docker", "kill", container])
    finished = finished_at(container)
    seen = {}
    deadline = time.monotonic() + ALERT_WAIT
    while len(seen) < len(URLS) and time.monotonic() < deadline:
        for label, url in URLS.items():
            if label not in seen:
                at = active_at(alert, instance, url)
                if at is not None:
                    seen[label] = at
        time.sleep(0.5)
    # Durée de la collecte qui échoue : un conteneur sorti du DNS fait attendre la collecte jusqu'à son délai.
    scrape = {label: query(f'max_over_time(scrape_duration_seconds{{instance="{instance}"}}[30s])', url)
              for label, url in URLS.items()}
    stayed_down = not running(container)
    run(f"relance-{n:02d}-{container}", ["docker", "start", container])
    wait(f"retour après la panne {n}", recovered, RECOVERY_TIMEOUT)
    row = {"panne": n, "cible": target, "conteneur": container, "alerte": alert, "reste_arrete": stayed_down}
    for label in URLS:
        row[f"{label}_s"] = round(seen[label] - finished, 2) if label in seen else None
        row[f"collecte_{label}_s"] = None if scrape[label] is None else round(scrape[label], 2)
    print(f"panne {n} {target} avant={row['avant_s']} apres={row['apres_s']}", flush=True)
    return row


def outages():
    # Décale chaque panne dans le cycle de collecte, pour ne pas toujours tomber juste après une collecte.
    shift = random.Random(7)
    plan = [(c, "DataServiceDown", t, t) for _ in range(ROUNDS) for c, t in TARGETS.items()]
    plan += [(KAFKA, "KafkaUnreachable", EXPORTER, "kafka")] * KAFKA_KILLS
    rows = []
    for n, (container, alert, instance, target) in enumerate(plan, 1):
        time.sleep(shift.uniform(0, 5))
        rows.append(outage(n, container, alert, instance, target))
    return rows


def summary(rows):
    out = {}
    for target in BOUND:
        part = [r for r in rows if r["cible"] == target]
        out[target] = {"pannes": len(part), "borne_apres_s": BOUND[target]}
        for label in URLS:
            values = [r[f"{label}_s"] for r in part if r[f"{label}_s"] is not None]
            out[target][label] = {"mediane_s": round(statistics.median(values), 2) if values else None,
                                  "max_s": max(values, default=None), "detectees": len(values)}
    return out


def main():
    missing = [k for k in ("AQUASAVE_JWT_SECRET", "LAKE_API_SECRET", "LAKE_STREAMING_SECRET", "LAKE_EXPORTER_SECRET")
               if not ENV.get(k)]
    if missing:
        raise SystemExit(f"variables absentes : {', '.join(missing)}")
    for name in (KAFKA, "market-minio"):
        if not running(name):
            raise SystemExit(f"{name} n'est pas démarré : docker start market-kafka market-minio")
    RUN.mkdir(parents=True)
    old = RUN / "prometheus-avant"
    old.mkdir()
    (old / "prometheus.yml").write_text(OLD_CONFIG, encoding="utf-8")
    shutil.copy(ROOT / "data" / "prometheus" / "alerts.yml", old / "alerts.yml")
    compose = ["docker", "compose"]
    quiet(["docker", "rm", "-f", PRODUCER, *(name for name, _ in PROMS.values())])
    run("build", compose + ["build", "spark-orders", "dashboard-api"])
    run("plateforme", compose + ["up", "-d", "--no-deps", "spark-orders", "data-exporter", "dashboard-api"])
    network = quiet(["docker", "inspect", "-f", "{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{end}}",
                     KAFKA]).strip()
    configs = {"avant": old, "apres": ROOT / "data" / "prometheus"}
    try:
        for label, (name, port) in PROMS.items():
            run(f"prometheus-{label}", ["docker", "run", "-d", "--name", name, "--network", network,
                                        "-p", f"127.0.0.1:{port}:9090", "-v", f"{configs[label]}:/etc/prometheus:ro",
                                        PROM_IMAGE])
        return measure(compose)
    finally:
        quiet(["docker", "rm", "-f", *(name for name, _ in PROMS.values())])


def measure(compose):
    wait("cibles collectées par les deux Prometheus", recovered, 240)
    wait("rattrapage initial du job des KPI", lambda: query(LAG) == 0, CATCH_UP_TIMEOUT)

    before_401 = api_refused()
    for _ in range(5):
        try:
            get(f"{API}/v1/dashboard/summary")
        except OSError:
            pass
    api_401 = api_refused() - before_401

    failures = outages()
    wait("rattrapage du job des KPI après les pannes", lambda: query(LAG) == 0, CATCH_UP_TIMEOUT)

    rows, events = [], {}
    run("producteur", compose + ["run", "-d", "--no-deps", "--name", PRODUCER, "spark-orders", "python",
                                 "produce_orders.py", "--count", str(COUNT), "--rate", str(RATE), "--seed", "11"])
    t0 = time.monotonic()

    def sample(phase):
        row = {"t_s": round(time.monotonic() - t0, 1), "phase": phase, "lag": query(LAG),
               "debit": query('sum(rate(aquasave_kafka_messages_total{topic="orders.events"}[20s]))'),
               "up": query('up{instance="spark-orders:9108"}')}
        rows.append(row)
        if events.get("DataServiceDown") is None:
            events["DataServiceDown"] = active_at("DataServiceDown", "spark-orders:9108")
        if "KafkaLagHigh" not in events and firing("KafkaLagHigh", stream="stream_orders"):
            events["KafkaLagHigh"] = time.monotonic()
        time.sleep(1)
        return row

    while time.monotonic() - t0 < BEFORE:
        rate = sample("avant")["debit"]
    usual_lag = max((r["lag"] or 0) for r in rows)
    run("arret", ["docker", "kill", JOB])
    killed = time.monotonic()
    finished = finished_at(JOB)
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
        # Le retard de la panne est rattrapé quand le lag retrouve son niveau d'avant la panne. « lag_nul » attend en
        # plus la fin de l'envoi, soit au moins AFTER secondes après la relance : il ne mesure pas la reprise.
        if row["lag"] is not None and row["lag"] <= usual_lag:
            times.setdefault("lag_rattrape", row["t_s"] - (started - t0))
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

    down_delay = events["DataServiceDown"] - finished if events.get("DataServiceDown") else None
    lag_delay = events["KafkaLagHigh"] - killed if "KafkaLagHigh" in events else None
    services = [r for r in failures if r["cible"] != "kafka"]
    kafka = [r for r in failures if r["cible"] == "kafka"]
    worst = lambda part: max((r["apres_s"] for r in part if r["apres_s"] is not None), default=None)
    checks = [
        (f"{len(services)} pannes de services détectées par « après » en moins de {TARGET_ALERT_S} s "
         f"(maximum {worst(services)} s)",
         all(r["apres_s"] is not None and r["apres_s"] < TARGET_ALERT_S for r in services)),
        (f"{len(kafka)} pannes de Kafka détectées par « après » en moins de {TARGET_ALERT_S} s "
         f"(maximum {worst(kafka)} s)",
         all(r["apres_s"] is not None and r["apres_s"] < TARGET_ALERT_S for r in kafka)),
        ("conteneurs restés arrêtés jusqu'à l'alerte (pas de relance par Docker)",
         all(r["reste_arrete"] for r in failures)),
        ("toutes les métriques attendues sont collectées", not missing),
        ("messages comptés par l'exporteur = offsets de Kafka", exported == in_kafka),
        (f"débit mesuré à 20 % près du débit envoyé ({MESSAGES_PER_S} messages/s)",
         rate is not None and abs(rate - MESSAGES_PER_S) <= 0.2 * MESSAGES_PER_S),
        ("5 appels sans jeton comptés en 4xx par l'API", api_401 == 5),
        ("API prête : elle lit la table des KPI (aquasave_service_ready = 1)", ready == 1),
        (f"panne de 60 s du job des KPI détectée par alerte en moins de {TARGET_ALERT_S} s",
         down_delay is not None and down_delay < TARGET_ALERT_S),
        (f"lag visible pendant la panne, alerte au-delà de {TARGET_LAG}", outage_lag > TARGET_LAG and lag_delay is not None),
        (f"après relance : lag revenu à son niveau d'avant la panne ({usual_lag:.0f} messages au plus)",
         "lag_rattrape" in times),
        ("après relance : lag revenu à 0 une fois l'envoi terminé et alertes levées", "alertes_levees" in times),
        (f"âge du KPI sous {TARGET_AGE_S} s après la reprise", age is not None and age < TARGET_AGE_S),
    ]
    state = "OK" if all(ok for _, ok in checks) else "ECHEC"
    r2 = lambda v: None if v is None else round(v, 1)
    results = {
        "lance_le": STAMP, "etat": state, "controles": [{"controle": c, "ok": ok} for c, ok in checks],
        "detection": {"par_cible": summary(failures), "pannes": failures},
        "charge": {"commandes": COUNT, "debit_envoye": RATE, "avant_s": BEFORE, "panne_s": OUTAGE, "apres_s": AFTER},
        "metriques_absentes": missing, "messages_exportes": exported, "messages_kafka": in_kafka,
        "debit_mesure": r2(rate), "appels_401_comptes": api_401,
        "alerte_panne_s": r2(down_delay), "alerte_lag_s": r2(lag_delay), "lag_max_panne": outage_lag,
        "lag_max_avant_panne": usual_lag,
        "reprise": {k: r2(v) for k, v in times.items()}, "relance_automatique_par_docker": restarted_alone,
        "age_kpi_s": r2(age), "api_prete": ready, "duree_lot_p95_s": r2(batch_p95), "etapes": STEPS,
    }
    (RUN / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    with (RUN / "serie.csv").open("w", encoding="utf-8") as f:
        f.write("t_s,phase,lag,debit,up\n")
        f.writelines(f"{r['t_s']},{r['phase']},{r['lag']},{r2(r['debit'])},{r['up']}\n" for r in rows)
    with (RUN / "pannes.csv").open("w", encoding="utf-8") as f:
        f.write("panne,cible,alerte,avant_s,apres_s,collecte_avant_s,collecte_apres_s\n")
        f.writelines(f"{r['panne']},{r['cible']},{r['alerte']},{r['avant_s']},{r['apres_s']},"
                     f"{r['collecte_avant_s']},{r['collecte_apres_s']}\n" for r in failures)
    write_report(results, checks)
    for c, ok in checks:
        print(f"metriques {'OK' if ok else 'ECHEC'} {c}", flush=True)
    print(f"metriques etat={state} rapport={RUN}", flush=True)
    return 0 if state == "OK" else 1


def write_report(r, checks):
    rep = r["reprise"]
    det = r["detection"]
    lines = [
        "# Métriques Prometheus de la partie data",
        "",
        f"Exécution UTC : {r['lance_le']}. Statut : **{r['etat']}**.",
        "",
        "Deux Prometheus temporaires collectent les mêmes cibles et évaluent les mêmes règles (`alerts.yml`) : "
        "« avant » avec l'ancienne configuration (collecte toutes les 5 s, délai 4 s, évaluation toutes les 5 s), "
        "« après » avec `data/prometheus/prometheus.yml` (collecte toutes les 3 s, délai de 1 à 3 s selon la cible, "
        f"évaluation toutes les 1 s). {ROUNDS} tours de pannes (`docker kill`) sur les trois cibles data, puis "
        f"{KAFKA_KILLS} pannes de Kafka. Le délai est l'heure de déclenchement de l'alerte (`activeAt`) moins l'heure "
        "d'arrêt du conteneur (`State.FinishedAt`), deux horloges de la même machine Docker.",
        "",
        f"Ensuite, {r['charge']['commandes']} commandes sont envoyées à {r['charge']['debit_envoye']}/s. "
        f"Après {r['charge']['avant_s']} s, le job des KPI est tué, reste arrêté {r['charge']['panne_s']} s pendant "
        "que l'envoi continue, puis est relancé. Cette partie est mesurée sur « après ».",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        "| Cible | Pannes | Avant : médiane / max | Après : médiane / max | Borne après |",
        "|---|---|---|---|---|",
        *[f"| {t} | {s['pannes']} | {s['avant']['mediane_s']} / {s['avant']['max_s']} s "
          f"| {s['apres']['mediane_s']} / {s['apres']['max_s']} s | {s['borne_apres_s']} s |"
          for t, s in det["par_cible"].items()],
        "",
        "| Panne | Cible | Alerte | Avant | Après | Collecte échouée avant / après |",
        "|---|---|---|---|---|---|",
        *[f"| {p['panne']} | {p['cible']} | {p['alerte']} | {p['avant_s']} s | {p['apres_s']} s "
          f"| {p['collecte_avant_s']} / {p['collecte_apres_s']} s |" for p in det["pannes"]],
        "",
        "| Mesure | Valeur |",
        "|---|---|",
        f"| Messages dans Kafka / comptés par l'exporteur | {r['messages_kafka']} / {r['messages_exportes']} |",
        f"| Débit mesuré par Prometheus | {r['debit_mesure']} messages/s |",
        f"| Panne de 60 s : délai jusqu'à `DataServiceDown` | {r['alerte_panne_s']} s |",
        f"| Panne de 60 s : délai jusqu'à `KafkaLagHigh` | {r['alerte_lag_s']} s |",
        f"| Lag maximal pendant la panne | {r['lag_max_panne']} messages |",
        f"| Après relance : cible de nouveau collectée | {rep.get('cible_revenue')} s |",
        f"| Lag maximal avant la panne | {r['lag_max_avant_panne']:.0f} messages |",
        f"| Après relance : lag revenu à son niveau d'avant la panne | {rep.get('lag_rattrape')} s |",
        f"| Après relance : lag à 0, envoi terminé | {rep.get('lag_nul')} s |",
        f"| Après relance : alertes levées | {rep.get('alertes_levees')} s |",
        f"| Âge du KPI après la reprise | {r['age_kpi_s']} s |",
        f"| Durée d'un lot, p95 (histogramme) | {r['duree_lot_p95_s']} s |",
        "",
        "Borne après = attente de la collecte suivante (3 s) + délai de collecte du job (Spark 1 s, exporteur 2 s, "
        "API 3 s) + évaluation (1 s). Pour Kafka, l'exporteur abandonne après 1 s et répond `aquasave_kafka_up 0`. "
        "La colonne « collecte échouée » est la plus longue collecte de la cible dans les 30 s : un conteneur arrêté "
        "sort du DNS de Docker et la collecte attend jusqu'à son délai. `KafkaLagHigh` attend en plus 15 s au-delà "
        "de 1 000 messages ; il est relevé par sondage.",
        "",
        "La reprise se lit sur le retour du lag à son niveau d'avant la panne : le retard accumulé est alors rattrapé. "
        f"L'envoi continue {r['charge']['apres_s']} s après la relance : le lag ne peut pas rester à 0 avant sa fin, et "
        "« lag à 0, envoi terminé » dépasse toujours cette durée. Le lag est collecté toutes les 3 s et relevé chaque seconde.",
        "",
        "Fichiers : `pannes.csv` (une ligne par panne), `serie.csv` (lag, débit et état de la cible chaque seconde), "
        "`prometheus-avant/` (configuration comparée), un `.log` par commande, `results.json`.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
