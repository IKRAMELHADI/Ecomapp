"""Délai entre l'événement et le KPI servi par l'API, avec un lot toutes les 10 s puis toutes les 2 s.

Lancer depuis la racine du dépôt : python data/validation/streaming/validate.py
Prérequis : Docker Desktop, et MINIO_ROOT_USER, MINIO_ROOT_PASSWORD, LAKE_*_SECRET, AQUASAVE_JWT_SECRET dans l'environnement ou dans .env.
Stock n'est pas lancé : INVENTORY_URL pointe vers un port fermé, le résumé répond sans attendre son délai de 2 s.
"""
import json
import os
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
RUN = OUT / f"run-{STAMP}"

JOB, API, POLLER, PRODUCER = "market-kpi-preuve", "market-api-preuve", "market-sondeur", "market-producer-preuve"
TRIGGERS = [10, 2]
LOAD = {"count": 2400, "rate": 20, "duplicates": 0.05}
POLL_EVERY = 0.5
CATCH_UP_TIMEOUT = 300
TARGET_P95_S = 5

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())
SECRETS = [v for k, v in ENV.items() if v and (k in ("MINIO_ROOT_PASSWORD", "AQUASAVE_JWT_SECRET") or k.startswith("LAKE_"))]
# L'API et les relectures de table utilisent le compte de l'API Dashboard, en lecture seule sur consumption.
API_ACCOUNT = ["-e", "MINIO_ACCESS_KEY=lake-api", "-e", f"MINIO_SECRET_KEY={ENV.get('LAKE_API_SECRET', '')}"]
STEPS = []

# Tourne dans le réseau Docker : même horloge que le producteur, qui date les événements.
SONDEUR = """
import json, os, sys, time
from datetime import datetime, timedelta, timezone
import httpx, jwt
url, every, out = sys.argv[1], float(sys.argv[2]), sys.argv[3]
claims = {"iss": "aquasave-gateway", "aud": "aquasave-api", "iat": datetime.now(timezone.utc),
          "sub": "sondeur", "roles": ["analyst"], "exp": datetime.now(timezone.utc) + timedelta(hours=1)}
headers = {"Authorization": "Bearer " + jwt.encode(claims, os.environ["AQUASAVE_JWT_SECRET"], algorithm="HS256")}
with httpx.Client(timeout=5) as client, open(out, "a", encoding="utf-8") as f:
    while True:
        asked = time.time()
        try:
            body = client.get(url, headers=headers).json()
            f.write(json.dumps({"t": time.time(), "demande": asked, "orders": body["orders"]}) + "\\n")
            f.flush()
        except (httpx.HTTPError, KeyError, ValueError):
            pass
        time.sleep(max(0.0, every - (time.time() - asked)))
"""

ORACLE = """
import json, sys
from datetime import datetime
from confluent_kafka import Consumer, TopicPartition
from events import check_event, from_bytes
start, end = json.loads(sys.argv[1]), json.loads(sys.argv[2])
consumer = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "preuve-streaming", "enable.auto.commit": False})
consumer.assign([TopicPartition("orders.events", int(p), o) for p, o in start.items()])
todo = sum(end[p] - start[p] for p in start)
times, sent, read = {}, {}, 0
while read < todo:
    msg = consumer.poll(10)
    if msg is None:
        break
    if msg.error() or msg.offset() >= end[str(msg.partition())]:
        continue
    read += 1
    event = from_bytes(msg.value())
    if check_event(event) or event["event_type"] != "order_confirmed" or event["payload"].get("currency") != "EUR":
        continue
    times.setdefault(event["payload"]["order_id"], datetime.fromisoformat(event["event_time"].replace("Z", "+00:00")).timestamp())
    sent.setdefault(event["payload"]["order_id"], msg.timestamp()[1] / 1000)
consumer.close()
print(json.dumps({"messages_attendus": todo, "messages_lus": read, "heures": sorted(times.values()),
                  "envois": sorted(sent.values()), "ecart_envoi_s": sorted(sent[e] - times[e] for e in times)}))
"""

TABLE_CHECK = """
import json, os, sys
from deltalake import DeltaTable
opts = {"AWS_ENDPOINT_URL": "http://minio:9000", "AWS_ACCESS_KEY_ID": os.environ["MINIO_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SECRET_KEY"], "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true"}
dt = DeltaTable(sys.argv[1], storage_options=opts)
ops = [h["operation"] for h in dt.history()]
print(json.dumps({"version": dt.version(), "ecritures": ops.count("WRITE") + ops.count("MERGE"), "compactions": ops.count("OPTIMIZE"),
                  "fichiers": len(dt.file_uris())}))
"""


def redact(text):
    for secret in SECRETS:
        if secret:
            text = text.replace(secret, "<secret masqué>")
    return text


def run(key, cmd, check=True):
    p = subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    shown = redact(" ".join(c if len(c) < 200 else "<script python>" for c in cmd))
    (RUN / f"{len(STEPS) + 1:02d}-{key}.log").write_text(
        f"Commande : {shown}\nCode : {p.returncode}\nSTDOUT :\n{redact(p.stdout)}\nSTDERR :\n{redact(p.stderr)}", encoding="utf-8"
    )
    STEPS.append({"etape": key, "code": p.returncode})
    print(f"{key} : code {p.returncode}", flush=True)
    if check and p.returncode != 0:
        raise SystemExit(f"{key} en échec, voir {RUN}")
    return p.stdout


def quiet(cmd):
    return subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def last_json(text):
    return json.loads([line for line in text.splitlines() if line.startswith("{")][-1])


def kafka_total():
    out = quiet(["docker", "exec", "market-kafka", "/opt/kafka/bin/kafka-get-offsets.sh",
                 "--bootstrap-server", "localhost:9092", "--topic", "orders.events"])
    return {line.split(":")[1]: int(line.split(":")[2]) for line in out.split() if line.startswith("orders.events:")}


def batches(logs=None):
    rows = []
    for line in (logs if logs is not None else quiet(["docker", "logs", JOB])).splitlines():
        if line.startswith("batch="):
            fields = dict(p.split("=", 1) for p in line.split())
            rows.append({k: int(fields[k]) for k in ("input_rows", "offsets", "duration_ms")})
    return rows


def running(name):
    return quiet(["docker", "inspect", "-f", "{{.State.Running}}", name]).strip() == "true"


def percentile(values, q):
    ordered = sorted(values)
    return ordered[max(0, round(q * len(ordered)) - 1)]


def visibility(samples, moments):
    # La k-ième commande est visible dès que l'API en affiche au moins k.
    delays, i = [], 0
    for k, moment in enumerate(moments, start=1):
        while i < len(samples) and samples[i]["orders"] < k:
            i += 1
        if i == len(samples):
            break
        delays.append(samples[i]["t"] - moment)
    return delays


def measure(trigger):
    name = f"{STAMP}-{trigger}s"
    table = f"consumption/preuve-streaming/{name}/orders_per_minute"
    quiet(["docker", "rm", "-f", JOB, API, POLLER, PRODUCER])
    start = kafka_total()
    run(f"job-{trigger}s", ["docker", "compose", "run", "-d", "--no-deps", "--name", JOB,
                            "-e", f"ORDERS_PER_MINUTE_TABLE=s3a://{table}",
                            "-e", f"ORDERS_PER_MINUTE_CHECKPOINT=s3a://checkpoints/preuve-streaming/{name}",
                            "-e", f"ORDERS_STARTING_OFFSETS={json.dumps({'orders.events': start})}",
                            "-e", f"ORDERS_TRIGGER_SECONDS={trigger}", "spark-orders"])
    deadline = time.monotonic() + 180
    while "query started" not in quiet(["docker", "logs", JOB]):
        if time.monotonic() > deadline or not running(JOB):
            raise SystemExit("le job des KPI n'a pas démarré")
        time.sleep(2)
    network = ["--network", "ecomapp_default"]
    run(f"api-{trigger}s", ["docker", "run", "-d", "--name", API, *network, "-e", "MINIO_ENDPOINT=http://minio:9000",
                            *API_ACCOUNT, "-e", "AQUASAVE_JWT_SECRET", "-e", "INVENTORY_URL=http://127.0.0.1:9",
                            "-e", f"ORDERS_PER_MINUTE_TABLE=s3://{table}", "market-dashboard-api"])
    polls = RUN / f"sondes-{trigger}s.jsonl"
    polls.touch()
    today = datetime.now(timezone.utc).date().isoformat()
    run(f"sondeur-{trigger}s", ["docker", "run", "-d", "--name", POLLER, *network, "-e", "AQUASAVE_JWT_SECRET",
                                "-v", f"{RUN}:/out", "market-dashboard-api", "python", "-c", SONDEUR,
                                f"http://{API}:8000/v1/dashboard/summary?date={today}", str(POLL_EVERY), f"/out/{polls.name}"])
    time.sleep(5)

    run(f"producteur-{trigger}s", ["docker", "compose", "run", "-d", "--name", PRODUCER, "--no-deps", "spark-orders",
                                   "python", "produce_orders.py", *[f"--{k}={v}" for k, v in LOAD.items()],
                                   f"--seed={trigger}"])
    lags, caught_up = [], 0
    deadline = time.monotonic() + LOAD["count"] / LOAD["rate"] + CATCH_UP_TIMEOUT
    while caught_up < 3 and time.monotonic() < deadline:
        done = batches()
        lag = sum(kafka_total().values()) - (done[-1]["offsets"] if done else sum(start.values()))
        lags.append(max(lag, 0))
        caught_up = caught_up + 1 if lag <= 0 and not running(PRODUCER) else 0
        time.sleep(2)
    time.sleep(3)
    run(f"arret-sondeur-{trigger}s", ["docker", "stop", POLLER])
    end = kafka_total()

    run(f"producteur-logs-{trigger}s", ["docker", "logs", PRODUCER])
    job_logs = run(f"job-logs-{trigger}s", ["docker", "logs", JOB])
    oracle = last_json(run(f"reference-kafka-{trigger}s", ["docker", "compose", "run", "--rm", "--no-deps", "spark-orders",
                                                           "python", "-c", ORACLE, json.dumps(start), json.dumps(end)]))
    delta = last_json(run(f"table-{trigger}s", ["docker", "run", "--rm", *network, *API_ACCOUNT,
                                                "market-dashboard-api", "python", "-c",
                                                TABLE_CHECK, f"s3://{table}"]))
    quiet(["docker", "rm", "-f", JOB, API, POLLER, PRODUCER])

    samples = [json.loads(line) for line in polls.read_text(encoding="utf-8").splitlines() if line]
    events = oracle["heures"]
    delays, from_kafka = visibility(samples, events), visibility(samples, oracle["envois"])
    worked = [b for b in batches(job_logs) if b["input_rows"]]
    calls = [s["t"] - s["demande"] for s in samples]
    return {
        "intervalle_s": trigger,
        "table": table,
        "messages": oracle["messages_lus"],
        "messages_attendus": oracle["messages_attendus"],
        "commandes": len(events),
        "commandes_vues_par_l_api": max((s["orders"] for s in samples), default=0),
        "sondages": len(samples),
        "appel_api_p50_ms": round(1000 * statistics.median(calls)) if calls else None,
        "appel_api_p95_ms": round(1000 * percentile(calls, 0.95)) if calls else None,
        "delai_p50_s": round(statistics.median(delays), 2) if delays else None,
        "delai_p95_s": round(percentile(delays, 0.95), 2) if delays else None,
        "delai_max_s": round(max(delays), 2) if delays else None,
        "depuis_kafka_p50_s": round(statistics.median(from_kafka), 2) if from_kafka else None,
        "depuis_kafka_p95_s": round(percentile(from_kafka, 0.95), 2) if from_kafka else None,
        "ecart_envoi_median_s": round(statistics.median(oracle["ecart_envoi_s"]), 2),
        "lots_avec_donnees": len(worked),
        "duree_lot_mediane_ms": statistics.median(b["duration_ms"] for b in worked) if worked else None,
        "duree_lot_max_ms": max((b["duration_ms"] for b in worked), default=None),
        "lag_max": max(lags, default=0),
        "lag_final": lags[-1] if lags else None,
        "commits_ecriture": delta["ecritures"],
        "compactions": delta["compactions"],
        "fichiers": delta["fichiers"],
    }


def main():
    missing = [k for k in ("MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD", "LAKE_API_SECRET", "AQUASAVE_JWT_SECRET") if not ENV.get(k)]
    if missing:
        raise SystemExit(f"variables absentes : {', '.join(missing)}")
    RUN.mkdir(parents=True, exist_ok=False)
    run("build", ["docker", "compose", "build", "spark-orders", "dashboard-api"])
    run("infra", ["docker", "compose", "up", "-d", "kafka", "kafka-init", "minio", "minio-init"])
    run("init", ["docker", "wait", "market-kafka-init", "market-minio-init"])

    results = [measure(t) for t in TRIGGERS]
    checks = [(f"{r['intervalle_s']} s : toutes les commandes de Kafka vues par l'API",
               r["messages"] == r["messages_attendus"] and r["commandes_vues_par_l_api"] == r["commandes"]) for r in results]
    checks += [(f"{r['intervalle_s']} s : retard rattrapé", r["lag_final"] == 0) for r in results]
    # Un appel plus long que le pas du sondeur espace les sondages et s'ajoute à chaque délai : la mesure serait faussée.
    checks += [(f"{r['intervalle_s']} s : appel à l'API plus court que le pas du sondeur ({POLL_EVERY} s) au p95",
                r["appel_api_p95_ms"] is not None and r["appel_api_p95_ms"] < 1000 * POLL_EVERY) for r in results]
    state = "OK" if all(ok for _, ok in checks) else "ECHEC"
    payload = {"execution_utc": STAMP, "charge": LOAD, "sondage_s": POLL_EVERY, "mesures": results,
               "verifications": [{"verification": c, "ok": ok} for c, ok in checks], "statut": state, "etapes": STEPS}
    (RUN / "results.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    rows = [
        ("Délai événement → API, p50", "delai_p50_s", "s"),
        ("Délai événement → API, p95", "delai_p95_s", "s"),
        ("Délai événement → API, max", "delai_max_s", "s"),
        ("Délai envoi Kafka → API, p50", "depuis_kafka_p50_s", "s"),
        ("Délai envoi Kafka → API, p95", "depuis_kafka_p95_s", "s"),
        ("Écart médian heure d'événement → envoi Kafka", "ecart_envoi_median_s", "s"),
        ("Durée d'un appel à l'API, p50", "appel_api_p50_ms", "ms"),
        ("Durée d'un appel à l'API, p95", "appel_api_p95_ms", "ms"),
        ("Lots avec données", "lots_avec_donnees", ""),
        ("Durée d'un lot, médiane", "duree_lot_mediane_ms", "ms"),
        ("Durée d'un lot, max", "duree_lot_max_ms", "ms"),
        ("Lag Kafka maximal (messages)", "lag_max", ""),
        ("Commits d'écriture dans Delta", "commits_ecriture", ""),
        ("Compactions automatiques", "compactions", ""),
        ("Fichiers de la table à la fin", "fichiers", ""),
    ]
    lines = [
        "# Délai entre l'événement et le KPI, avant et après",
        "",
        f"Exécution UTC : {STAMP}. Statut : **{state}**.",
        "",
        f"Pour chaque intervalle : {LOAD['count']} commandes à {LOAD['rate']}/s ({int(LOAD['duplicates'] * 100)} % de doublons), "
        f"un job des KPI et une API dédiés. Un sondeur placé dans le réseau Docker interroge l'API toutes les {POLL_EVERY} s. "
        "La k-ième commande (par heure d'événement, d'après Kafka) est visible dès que l'API affiche au moins k commandes : "
        "son délai est l'heure de ce sondage moins son heure d'événement.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        "| Mesure | " + " | ".join(f"Lot toutes les {r['intervalle_s']} s" for r in results) + " |",
        "|---|" + "---|" * len(results),
        *[f"| {label} | " + " | ".join(f"{r[key]} {unit}".strip() for r in results) + " |" for label, key, unit in rows],
        "",
        f"Cibles de l'énoncé : événement → écran p95 < {TARGET_P95_S} s (logistique), fraîcheur < 60 s (analyse), "
        "lag < 1 000 messages (exploitation).",
        "",
        "| Cible | " + " | ".join(f"{r['intervalle_s']} s" for r in results) + " |",
        "|---|" + "---|" * len(results),
        f"| p95 < {TARGET_P95_S} s (depuis l'envoi Kafka) | "
        + " | ".join("atteinte" if r["depuis_kafka_p95_s"] < TARGET_P95_S else "non atteinte" for r in results) + " |",
        "| fraîcheur < 60 s | " + " | ".join("atteinte" if r["delai_max_s"] < 60 else "non atteinte" for r in results) + " |",
        "| lag < 1 000 | " + " | ".join("atteinte" if r["lag_max"] < 1000 else "non atteinte" for r in results) + " |",
        "",
        f"Le sondage toutes les {POLL_EVERY} s ajoute jusqu'à {POLL_EVERY} s à chaque délai mesuré. Le producteur de test date "
        "ses commandes avant de se connecter à Kafka : l'écart entre l'heure d'événement et l'envoi réel est mesuré à part, "
        "et la cible est jugée sur le délai depuis l'envoi Kafka (horodatage du message). Le service Stock ne fait pas "
        "partie de cette preuve : l'API reçoit une adresse qui refuse la connexion, pour ne pas mesurer son attente de 2 s.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"streaming : {state} ({RUN.name})")
    return 0 if state == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
