"""Alertes « échec de paiement » et « pic d'échecs de paiement » : alertes exactes malgré doublons, paiements republiés
et arrêt brutal ; délai événement → API avec la requête Spark, sans puis avec les réglages de latence, puis avec le
consommateur dédié (data/payment_failures.py) ; où passe le temps d'un lot ; temps de reprise ; débit.

Lancer depuis la racine du dépôt : python data/validation/payment-alerts/validate.py
Prérequis : Docker Desktop, JWT_SECRET, LAKE_API_SECRET et LAKE_STREAMING_SECRET dans l'environnement ou dans .env,
Kafka (topics créés) et MinIO (comptes créés) démarrés : docker start market-kafka market-minio
Le compte root de MinIO n'est pas utilisé : job, API et relectures passent par lake-streaming et lake-api.
Seuil du pic à 100 refus par minute pour la preuve (20 par défaut) : le flux de mesure, 2 commandes/s dont environ la
moitié au-dessus de 200 €, refuse environ 60 paiements par minute. Avec 20, chaque minute serait un pic.
Pas d'événement en retard ici, pour la même raison que la preuve de la rupture proche (data/validation/stock-alerts) ;
les retards sont couverts par data/tests/test_stream_payments.py.
"""
import json
import os
import re
import statistics
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
RUN = OUT / f"run-{STAMP}"

JOB, PRODUCER, API, POLLER, CONSUMER = "market-paiements-preuve", "market-producer-paiements-preuve", \
    "market-api-paiements-preuve", "market-sondeur-paiements", "market-refus-preuve"
NETWORK = ["--network", "ecomapp_default"]
PREFIX = f"consumption/preuve-paiements/{STAMP}"
CHECKPOINTS = f"checkpoints/preuve-paiements/{STAMP}"
THRESHOLD = 100
# 240 commandes refusées d'affilée à 2/s couvrent forcément une minute entière : 120 refus, un pic garanti.
MEASURE = {"count": 480, "rate": 2, "failure-burst": "150:240"}
SETTINGS = ("PAYMENTS_CACHE_BATCH", "PAYMENTS_DELTA_CHECKPOINT_INTERVAL", "PAYMENTS_AUTOCOMPACT_MIN_FILES")
# La référence écrit en clair les valeurs d'avant les réglages (10 et 50 sont les défauts de Delta) : elle reste
# « l'avant » même si les défauts du job changent.
BEFORE = dict(zip(SETTINGS, ("false", "10", "50")))
LEVERS = dict(zip(SETTINGS, ("true", "100", "200")))
# Graines 73 à 75 prises par les minutes au seuil et la rafale de la dernière phase. Avec le consommateur, le job
# Spark garde les pics et écrit ses refus dans une table à part : un seul écrivain par table, et de quoi comparer.
PHASES = [{"nom": "spark-ref", "refus": "spark", "lot_s": 2, "graine": 71, "arret": False, "env": BEFORE},
          {"nom": "spark-leviers", "refus": "spark", "lot_s": 2, "graine": 76, "arret": False, "env": LEVERS},
          {"nom": "consommateur", "refus": "consommateur", "lot_s": 2, "graine": 77, "arret": False, "env": {}},
          {"nom": "consommateur-arret", "refus": "consommateur", "lot_s": 2, "graine": 72, "arret": True, "env": {}}]
STREAMS = ("payment_failures", "payment_peaks")
SLOW_BATCH_MS = 2000
THROUGHPUT = {"count": 10000, "rate": 0, "seed": 75}
DUPLICATES, REPLAYS = 0.05, 0.05
KILL_AFTER, OUTAGE, CATCH_UP_TIMEOUT = 100, 10, 300
# Les mesures de délai écartent les refus envoyés autour de l'arrêt du job, avec cette marge.
MARGIN_S = 5
POLL_EVERY = 0.2
TARGET_P99_S, TARGET_RECOVERY_S = 2, 30

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())
SECRETS = [v for k, v in ENV.items() if v and (k == "JWT_SECRET" or k.startswith("LAKE_"))]
API_ACCOUNT = ["-e", "MINIO_ACCESS_KEY=lake-api", "-e", f"MINIO_SECRET_KEY={ENV.get('LAKE_API_SECRET', '')}"]
STREAMING_ACCOUNT = ["-e", "MINIO_ACCESS_KEY=lake-streaming",
                     "-e", f"MINIO_SECRET_KEY={ENV.get('LAKE_STREAMING_SECRET', '')}"]
STEPS = []

# Tourne dans le réseau Docker : même horloge que le producteur et Kafka. Écrit la durée de chaque appel, et les alertes
# de paiement nouvelles ou changées.
SONDEUR = """
import json, os, sys, time
from datetime import datetime, timedelta, timezone
import httpx, jwt
url, every, out = sys.argv[1], float(sys.argv[2]), sys.argv[3]
claims = {"sub": "sondeur", "roles": ["analyst"], "exp": datetime.now(timezone.utc) + timedelta(hours=2)}
headers = {"Authorization": "Bearer " + jwt.encode(claims, os.environ["JWT_SECRET"], algorithm="HS256")}
known = {}
with httpx.Client(timeout=5) as client, open(out, "a", encoding="utf-8") as f:
    while True:
        asked = time.time()
        try:
            alerts = client.get(url, headers=headers).json()["alerts"]
            seen = time.time()
            f.write(json.dumps({"appel_ms": round((seen - asked) * 1000, 1)}) + "\\n")
            for a in alerts:
                if a["type"] in ("echec_paiement", "pic_echecs_paiement") and \\
                        known.get(a["alert_id"]) != (a["value"], a["severity"]):
                    known[a["alert_id"]] = (a["value"], a["severity"])
                    f.write(json.dumps({"t": seen, "alert_id": a["alert_id"], "value": a["value"],
                                        "severity": a["severity"], "threshold": a["threshold"]}) + "\\n")
            f.flush()
        except (httpx.HTTPError, KeyError, ValueError):
            pass
        time.sleep(max(0.0, every - (time.time() - asked)))
"""

# L'API lit toujours la table des pics de commandes : une table vide, propre au run, lui évite de servir autre chose.
EMPTY_ALERTS = """
import os, sys
import pyarrow as pa
from deltalake import write_deltalake
opts = {"AWS_ENDPOINT_URL": "http://minio:9000", "AWS_ACCESS_KEY_ID": os.environ["MINIO_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SECRET_KEY"], "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true"}
ts = pa.timestamp("us", tz="UTC")
schema = pa.schema([("alert_id", pa.string()), ("type", pa.string()), ("severity", pa.string()), ("window_start", ts),
                    ("window_end", ts), ("value", pa.int64()), ("threshold", pa.int64()), ("message", pa.string()),
                    ("detected_at", ts), ("updated_at", ts)])
write_deltalake(sys.argv[1], schema.empty_table(), storage_options=opts)
"""

# Référence indépendante du code Spark et du producteur : relecture de Kafka, doublons exacts retirés, puis un paiement
# par payment_id.
ORACLE = """
import json, sys
from datetime import datetime
from confluent_kafka import Consumer, TopicPartition
from events import check_event, from_bytes
start, end = (json.loads(a) for a in sys.argv[1:3])
threshold = int(sys.argv[3])
consumer = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "preuve-paiements", "enable.auto.commit": False})
consumer.assign([TopicPartition("payments.events", int(p), o) for p, o in start.items()])
todo = sum(end[p] - start[p] for p in start)
payments, by_event, seen, read = {}, {}, set(), 0
while read < todo:
    msg = consumer.poll(10)
    if msg is None:
        break
    if msg.error() or msg.offset() >= end[str(msg.partition())]:
        continue
    read += 1
    event = from_bytes(msg.value())
    if check_event(event) or event["event_type"] not in ("payment_succeeded", "payment_failed"):
        continue
    p = event["payload"]
    if p.get("payment_id") is None or p.get("amount_cents") is None:
        continue
    sent = msg.timestamp()[1] / 1000
    pid, failed, minute = str(p["payment_id"]), event["event_type"] == "payment_failed", event["event_time"][:16] + "Z"
    first = payments.setdefault(pid, {"failed": failed, "minute": minute, "amount": p["amount_cents"], "sent": sent,
                                      "event": datetime.fromisoformat(event["event_time"].replace("Z", "+00:00")).timestamp(),
                                      "event_ids": set()})
    # Le premier exemplaire envoyé, doublon compris, est celui que Spark peut traiter le plus tôt.
    first["sent"] = min(first["sent"], sent)
    if event["event_id"] not in seen:
        seen.add(event["event_id"])
        first["event_ids"].add(event["event_id"])
        # Contre-épreuve : un paiement republié avec un nouvel event_id compterait deux fois.
        by_event[minute] = by_event.get(minute, 0) + failed
consumer.close()
minutes = {}
for v in payments.values():
    m = minutes.setdefault(v["minute"], {"paiements": 0, "refus": 0})
    m["paiements"] += 1
    m["refus"] += v["failed"]
refused = {f"echec_paiement:{k}": v for k, v in payments.items() if v["failed"]}
print(json.dumps({
    "messages_attendus": todo, "messages_lus": read, "paiements": len(payments),
    "refus": {k: v["amount"] for k, v in refused.items()},
    "refus_minutes": {k: v["minute"] for k, v in refused.items()},
    "premiers_envois": {k: {"event": v["event"], "sent": v["sent"]} for k, v in refused.items()},
    "minutes": minutes,
    "pics": {f"pic_echecs_paiement:{m}": v["refus"] for m, v in minutes.items() if v["refus"] > threshold},
    "refus_republies": sum(len(v["event_ids"]) > 1 for v in refused.values()),
    "minutes_au_seuil": sum(v["refus"] == threshold for v in minutes.values()),
    "contre_event_id": {m: n for m, n in by_event.items() if n},
    "contre_seuil": {f"pic_echecs_paiement:{m}": v["refus"] for m, v in minutes.items() if v["refus"] >= threshold},
}))
"""

TABLE_CHECK = """
import json, os, sys
from collections import Counter
from deltalake import DeltaTable
from pyarrow import fs
opts = {"AWS_ENDPOINT_URL": "http://minio:9000", "AWS_ACCESS_KEY_ID": os.environ["MINIO_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SECRET_KEY"], "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true"}
s3 = fs.S3FileSystem(endpoint_override="minio:9000", scheme="http", access_key=os.environ["MINIO_ACCESS_KEY"],
                     secret_key=os.environ["MINIO_SECRET_KEY"], region="us-east-1")
failures, peaks = (DeltaTable(uri, storage_options=opts) for uri in sys.argv[1:3])
other = DeltaTable(sys.argv[3], storage_options=opts).to_pyarrow_table().to_pylist() if len(sys.argv) > 3 else None
def journal(uri, table):
    log = s3.get_file_info(fs.FileSelector(uri.removeprefix("s3://") + "/_delta_log"))
    return {"versions": table.version() + 1, "operations": dict(Counter(h["operation"] for h in table.history())),
            "checkpoints": sum(i.base_name.endswith(".checkpoint.parquet") for i in log),
            "fichiers_actifs": len(table.file_uris()), "proprietes": table.metadata().configuration}
refused = failures.to_pyarrow_table().to_pylist()
rows = peaks.to_pyarrow_table().to_pylist()
minutes, alerts = {}, {}
for r in rows:
    key = r["window_start"].strftime("%Y-%m-%dT%H:%MZ")
    # Une ligne par lot et par minute mise à jour : la valeur courante est la plus haute.
    if key not in minutes or (r["failures"], r["payments"]) > (minutes[key]["refus"], minutes[key]["paiements"]):
        minutes[key] = {"paiements": r["payments"], "refus": r["failures"]}
    if r["alert_id"]:
        alerts[r["alert_id"]] = max(alerts.get(r["alert_id"], 0), r["failures"])
print(json.dumps({
    "versions": [failures.version(), peaks.version()], "lignes_refus": len(refused), "lignes_pics": len(rows),
    "refus": {r["alert_id"]: r["value"] for r in refused},
    "refus_minutes": {r["alert_id"]: r["window_start"].strftime("%Y-%m-%dT%H:%MZ") for r in refused},
    "gravites_refus": sorted({r["severity"] for r in refused}), "seuils_refus": sorted({str(r["threshold"]) for r in refused}),
    "minutes": minutes, "pics": alerts, "gravites_pics": sorted({r["severity"] for r in rows if r["alert_id"]}),
    "journal": {"payment_failures": journal(sys.argv[1], failures), "payment_peaks": journal(sys.argv[2], peaks)},
    "refus_spark": None if other is None else {r["alert_id"]: r["value"] for r in other},
    "lignes_refus_spark": None if other is None else len(other),
}))
"""


def redact(text):
    for secret in SECRETS:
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


def running(name):
    return quiet(["docker", "inspect", "-f", "{{.State.Running}}", name]).strip() == "true"


def kafka_offsets():
    out = quiet(["docker", "exec", "market-kafka", "/opt/kafka/bin/kafka-get-offsets.sh",
                 "--bootstrap-server", "localhost:9092", "--topic", "payments.events"])
    return {line.split(":")[1]: int(line.split(":")[2]) for line in out.split() if line.startswith("payments.events:")}


def batches(stream, logs):
    found = []
    for line in logs.splitlines():
        if line.startswith("batch=") and line.rstrip().endswith(f" stream={stream}"):
            fields = dict(p.split("=", 1) for p in line.split() if "=" in p)
            found.append({"batch": int(fields["batch"]), "input_rows": int(fields["input_rows"]),
                          "duration_ms": int(fields["duration_ms"]), "offsets": int(fields["offsets"]),
                          "processed_rate": float(fields["processed_rate"].removesuffix("/s")),
                          "detail": {k: int(v) for k, v in (s.split(":") for s in fields["detail"].split(","))}})
    return found


def stream_logs(spec):
    # Les refus se lisent dans le journal de celui qui écrit leur table.
    job = quiet(["docker", "logs", JOB])
    return {"payment_failures": quiet(["docker", "logs", CONSUMER]) if spec["refus"] == "consommateur" else job,
            "payment_peaks": job}


def done_batches(spec):
    return {s: batches(s, logs) for s, logs in stream_logs(spec).items()}


def job_position(spec):
    return min(d[-1]["offsets"] if d else 0 for d in done_batches(spec).values())


def wait_caught_up(spec, timeout):
    deadline, caught_up = time.monotonic() + timeout, 0
    while caught_up < 3 and time.monotonic() < deadline:
        caught_up = caught_up + 1 if job_position(spec) >= sum(kafka_offsets().values()) else 0
        time.sleep(0.5)
    return caught_up >= 3


def clock_offset():
    # Horloge des conteneurs moins celle de l'hôte : l'arrêt du job est daté sur l'hôte, les événements dans Docker.
    before = time.time()
    inside = float(quiet(["docker", "exec", POLLER, "python", "-c", "import time; print(time.time())"]))
    return inside - (before + time.time()) / 2


def produce(key, params, detach=False):
    name = ["-d", "--name", PRODUCER] if detach else ["--rm"]
    args = [f"--{k}={v}" for k, v in params.items()] + ["--payments", f"--duplicates={DUPLICATES}",
                                                        f"--payment-replays={REPLAYS}"]
    return run(f"producteur-{key}", ["docker", "compose", "run", *name, "--no-deps", "spark-payments", "python",
                                     "produce_orders.py", *args])


def next_minute(offset):
    # Deux secondes après le début de la minute suivante, à l'heure des conteneurs : une minute sans autre paiement.
    time.sleep(60 - (time.time() + offset) % 60 + 2)


def percentile(values, q):
    ordered = sorted(values)
    return ordered[max(0, round(q * len(ordered)) - 1)]


def stats(values, ndigits=2):
    if not values:
        return {"n": 0, "p50": None, "p95": None, "p99": None, "max": None}
    return {"n": len(values), "p50": round(statistics.median(values), ndigits),
            "p95": round(percentile(values, 0.95), ndigits), "p99": round(percentile(values, 0.99), ndigits),
            "max": round(max(values), ndigits)}


def step_stats(done):
    worked = [b["detail"] for b in done if b["input_rows"]]
    if not worked:
        return None
    # Spark : addBatch, état, journal et commit des offsets. Consommateur : écriture, compaction, validation des offsets.
    add = [d.get("addBatch", d.get("ecriture", 0) + d.get("compaction", 0)) for d in worked]
    return {"lots": len(worked), "ecriture_ms": {"p50": round(statistics.median(add)), "p90": percentile(add, 0.9),
                                                "max": max(add)},
            "lots_lents": sum(a > SLOW_BATCH_MS for a in add),
            "etat_ms_p50": round(statistics.median(d.get("etat", 0) for d in worked)),
            "offsets_ms_p50": round(statistics.median(d.get("walCommit", 0) + d.get("commitOffsets", 0) + d.get("offsets", 0)
                                                      for d in worked))}


def phase(spec):
    tag = spec["nom"]
    prefix, checkpoints = f"{PREFIX}/{tag}", f"{CHECKPOINTS}/{tag}"
    dedicated = spec["refus"] == "consommateur"
    engines = [JOB, CONSUMER] if dedicated else [JOB]
    # Sous un chemin que le catalogue décrit déjà (consumption/preuve-paiements/*/payment_failures).
    spark_failures = "spark/payment_failures" if dedicated else "payment_failures"
    quiet(["docker", "rm", "-f", JOB, CONSUMER, PRODUCER, API, POLLER])
    run(f"table-alertes-{tag}", ["docker", "run", "--rm", *NETWORK, *STREAMING_ACCOUNT, "market-dashboard-api",
                                 "python", "-c", EMPTY_ALERTS, f"s3://{prefix}/alerts"])
    start = kafka_offsets()
    started = datetime.now(timezone.utc)
    run(f"job-{tag}", ["docker", "compose", "run", "-d", "--no-deps", "--name", JOB,
                       "-e", f"PAYMENT_FAILURES_TABLE=s3a://{prefix}/{spark_failures}",
                       "-e", f"PAYMENT_FAILURES_CHECKPOINT=s3a://{checkpoints}/{spark_failures}",
                       "-e", f"PAYMENT_PEAKS_TABLE=s3a://{prefix}/payment_peaks",
                       "-e", f"PAYMENT_PEAKS_CHECKPOINT=s3a://{checkpoints}/payment_peaks",
                       "-e", f"PAYMENTS_STARTING_OFFSETS={json.dumps({'payments.events': start})}",
                       "-e", f"PAYMENTS_TRIGGER_SECONDS={spec['lot_s']}",
                       *[arg for k, v in spec["env"].items() for arg in ("-e", f"{k}={v}")],
                       "-e", f"PAYMENT_FAILURE_PEAK_PER_MINUTE={THRESHOLD}", "spark-payments"])
    if dedicated:
        run(f"consommateur-{tag}", ["docker", "compose", "run", "-d", "--no-deps", "--name", CONSUMER,
                                    "-e", f"PAYMENT_FAILURES_TABLE=s3://{prefix}/payment_failures",
                                    "-e", f"PAYMENT_FAILURES_GROUP=preuve-paiements-{STAMP}-{tag}",
                                    "-e", f"PAYMENT_FAILURES_STARTING_OFFSETS={json.dumps({'payments.events': start})}",
                                    "spark-payments", "python", "payment_failures.py"])
    deadline = time.monotonic() + 180
    while quiet(["docker", "logs", JOB]).count("query started") < 2 or (
            dedicated and "refus de paiement groupe=" not in quiet(["docker", "logs", CONSUMER])):
        if time.monotonic() > deadline or not all(running(e) for e in engines):
            raise SystemExit(f"le job des paiements n'a pas démarré ({tag})")
        time.sleep(2)
    # Les tables de stock, d'entrepôts et de paniers n'existent pas sous ce préfixe : sources « indisponible ».
    run(f"api-{tag}", ["docker", "run", "-d", "--name", API, *NETWORK, "-e", "MINIO_ENDPOINT=http://minio:9000",
                       *API_ACCOUNT, "-e", "JWT_SECRET", "-e", f"ALERTS_TABLE=s3://{prefix}/alerts",
                       "-e", f"ALERTS_STOCK_TABLE=s3://{prefix}/alerts_stock",
                       "-e", f"WAREHOUSE_FILL_TABLE=s3://{prefix}/warehouse_fill",
                       "-e", f"PAYMENT_FAILURES_TABLE=s3://{prefix}/payment_failures",
                       "-e", f"PAYMENT_PEAKS_TABLE=s3://{prefix}/payment_peaks",
                       "-e", f"CART_SESSIONS_TABLE=s3://{prefix}/cart_sessions", "market-dashboard-api"])
    polls = RUN / f"sondes-{tag}.jsonl"
    polls.touch()
    since = (started - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:00Z")
    run(f"sondeur-{tag}", ["docker", "run", "-d", "--name", POLLER, *NETWORK, "-e", "JWT_SECRET", "-v", f"{RUN}:/out",
                           "market-dashboard-api", "python", "-c", SONDEUR,
                           f"http://{API}:8000/v1/dashboard/alerts?since={since}&limit=500", str(POLL_EVERY),
                           f"/out/{polls.name}"])
    time.sleep(5)
    offset = clock_offset()

    measure_started = time.monotonic()
    produce(f"mesure-{tag}", {**MEASURE, "seed": spec["graine"]}, detach=True)
    killed_at = restarted_at = None
    while running(PRODUCER) or (spec["arret"] and restarted_at is None):
        elapsed = time.monotonic() - measure_started
        if spec["arret"] and killed_at is None and elapsed >= KILL_AFTER:
            run(f"arret-brutal-{tag}", ["docker", "kill", *engines])
            killed_at, killed_mono = time.time() + offset, time.monotonic()
        if killed_at is not None and restarted_at is None and time.monotonic() - killed_mono >= OUTAGE:
            run(f"relance-{tag}", ["docker", "start", *engines])
            restarted_at = time.time() + offset
        if elapsed > MEASURE["count"] / MEASURE["rate"] + CATCH_UP_TIMEOUT:
            raise SystemExit(f"phase de mesure trop longue ({tag})")
        time.sleep(0.5)
    run(f"producteur-mesure-{tag}-logs", ["docker", "logs", PRODUCER])
    quiet(["docker", "rm", "-f", PRODUCER])
    measure_caught_up = wait_caught_up(spec, CATCH_UP_TIMEOUT)
    measure_end = time.time() + offset
    # Les lots du flux de mesure seulement : ceux de la rafale de débit, bien plus gros, fausseraient la comparaison.
    measured = {s: len(done) for s, done in done_batches(spec).items()}

    throughput = burst_caught_up = None
    if spec["arret"]:
        # Une minute de refus au seuil pile, puis une juste au-dessus : la contre-épreuve « ≥ » a de quoi échouer.
        for n, count in enumerate((THRESHOLD, THRESHOLD + 1)):
            next_minute(offset)
            produce(f"minute-{count}-refus", {"count": count, "rate": 0, "seed": 73 + n, "failure-burst": f"0:{count}"})
        wait_caught_up(spec, CATCH_UP_TIMEOUT)
        next_minute(offset)
        before_burst = sum(kafka_offsets().values())
        burst_from = len(done_batches(spec)["payment_failures"])
        burst_start = time.monotonic()
        produce("rafale", THROUGHPUT)
        sent_s = time.monotonic() - burst_start
        burst_caught_up = wait_caught_up(spec, CATCH_UP_TIMEOUT)
        burst_s = time.monotonic() - burst_start
        burst_messages = sum(kafka_offsets().values()) - before_burst
        burst_batches = [b for b in done_batches(spec)["payment_failures"][burst_from:] if b["input_rows"]]
        throughput = {
            "messages_rafale": burst_messages, "envoi_s": round(sent_s, 1), "rattrapage_s": round(burst_s, 1),
            "debit_bout_en_bout_msg_s": round(burst_messages / burst_s) if burst_s else None,
            "lots_rafale": len(burst_batches),
            "plus_gros_lot": max((b["input_rows"] for b in burst_batches), default=None),
            "debit_traitement_max_msg_s": max((b["processed_rate"] for b in burst_batches), default=None),
        }
    time.sleep(5)
    run(f"arret-sondeur-{tag}", ["docker", "stop", POLLER])

    end = kafka_offsets()
    job_logs = run(f"job-logs-{tag}", ["docker", "logs", JOB])
    done = {"payment_failures": batches("payment_failures", run(f"consommateur-logs-{tag}", ["docker", "logs", CONSUMER])
                                        if dedicated else job_logs),
            "payment_peaks": batches("payment_peaks", job_logs)}
    oracle = last_json(run(f"reference-kafka-{tag}", ["docker", "compose", "run", "--rm", "--no-deps", "spark-payments",
                                                      "python", "-c", ORACLE, json.dumps(start), json.dumps(end),
                                                      str(THRESHOLD)]))
    table = last_json(run(f"tables-delta-{tag}", ["docker", "run", "--rm", *NETWORK, *API_ACCOUNT, "market-dashboard-api",
                                                  "python", "-c", TABLE_CHECK, f"s3://{prefix}/payment_failures",
                                                  f"s3://{prefix}/payment_peaks",
                                                  *([f"s3://{prefix}/{spark_failures}"] if dedicated else [])]))
    quiet(["docker", "rm", "-f", JOB, CONSUMER, API, POLLER])
    return analyse(spec, oracle, table, polls, job_logs, done, killed_at, restarted_at, measure_end, measure_caught_up,
                   throughput, burst_caught_up, prefix, measured)


def analyse(spec, oracle, table, polls, job_logs, done, killed_at, restarted_at, measure_end, measure_caught_up,
            throughput, burst_caught_up, prefix, measured):
    lines = [json.loads(line) for line in polls.read_text(encoding="utf-8").splitlines() if line]
    calls = [s["appel_ms"] for s in lines if "appel_ms" in s]
    seen = [s for s in lines if "alert_id" in s]
    first_seen, served = {}, {}
    for s in seen:
        first_seen.setdefault(s["alert_id"], s["t"])
        served[s["alert_id"]] = s["value"]

    # Reprise : jusqu'à ce que l'API montre tous les refus envoyés pendant la panne.
    backlog = [k for k, v in oracle["premiers_envois"].items()
               if killed_at is not None and killed_at <= v["sent"] < restarted_at]
    recovered_at = max((first_seen[k] for k in backlog), default=None) if backlog and all(
        k in first_seen for k in backlog) else None
    recovery = None
    if killed_at is not None:
        recovery = {"refus_pendant_la_panne": len(backlog),
                    "reprise_s": round(recovered_at - restarted_at, 2) if recovered_at else None,
                    "interruption_s": round(recovered_at - killed_at, 2) if recovered_at else None}

    from_event, from_kafka, unseen = [], [], 0
    for alert_id, first in oracle["premiers_envois"].items():
        sent = first["sent"]
        if sent >= measure_end:
            continue
        if killed_at is not None and killed_at - MARGIN_S <= sent and (recovered_at is None or sent < recovered_at + MARGIN_S):
            continue
        if alert_id not in first_seen:
            unseen += 1
            continue
        from_event.append(first_seen[alert_id] - first["event"])
        from_kafka.append(first_seen[alert_id] - sent)

    # La rafale de débit met des milliers de refus dans une même minute : l'API n'en sert que les 500 plus récents.
    burst_minute = max(oracle["minutes"], key=lambda m: oracle["minutes"][m]["paiements"]) if throughput else None
    expected_served = {k: v for k, v in table["refus"].items() if table["refus_minutes"][k] != burst_minute}
    expected_served.update(table["pics"])
    served_outside = {k: v for k, v in served.items()
                      if not (k.startswith("echec_paiement:") and oracle["refus_minutes"].get(k) == burst_minute)}

    worked = [b for b in done["payment_failures"] if b["input_rows"]]
    # Ligne de démarrage du job, une par démarrage : elle doit dire les réglages demandés à la phase.
    started = set(re.findall(r"cache=(\S+) checkpoint_delta=(\S+) compaction_min=(\S+)", job_logs))
    read = dict(zip(SETTINGS, started.pop())) if len(started) == 1 else {}
    asked = {k: str(v == "true") if k == SETTINGS[0] else v for k, v in spec["env"].items()}
    interval = spec["env"].get(SETTINGS[1])
    return {
        "nom": spec["nom"], "refus_ecrits_par": spec["refus"], "lot_s": spec["lot_s"], "graine": spec["graine"],
        "prefixe": prefix, "reglages_demandes": spec["env"], "reglages_lus": read,
        "etapes_lots": {s: step_stats(done[s][:measured[s]]) for s in STREAMS},
        "lignes_refus_spark": table["lignes_refus_spark"],
        "journal_delta": table["journal"],
        "reference": {k: oracle[k] for k in ("messages_attendus", "messages_lus", "paiements", "refus_republies",
                                             "minutes_au_seuil")},
        "refus_attendus": len(oracle["refus"]), "refus_table": len(table["refus"]), "lignes_refus": table["lignes_refus"],
        "pics_attendus": oracle["pics"], "pics_table": table["pics"], "minutes_rafale": burst_minute,
        "delai_evenement_api_s": stats(from_event), "delai_envoi_kafka_api_s": stats(from_kafka), "jamais_vues": unseen,
        "appels_api_ms": stats(calls, 1), "lots_avec_donnees": len(worked),
        "duree_lots_ms": stats([b["duration_ms"] for b in worked], 0), "reprise": recovery, "debit": throughput,
        "ok": {
            "kafka": oracle["messages_lus"] == oracle["messages_attendus"],
            "egal_spark": table["refus_spark"] is None or (table["refus_spark"] == table["refus"]
                                                          and table["lignes_refus_spark"] == table["lignes_refus"]),
            "reglages": bool(read) and all(read[k] == v for k, v in asked.items()) and (interval is None or all(
                j["proprietes"].get("delta.checkpointInterval") == interval for j in table["journal"].values())),
            "refus": table["refus"] == oracle["refus"] and table["lignes_refus"] == len(oracle["refus"]),
            "minutes": table["minutes"] == oracle["minutes"] and table["pics"] == oracle["pics"],
            "gravites": table["gravites_refus"] == ["attention"] and table["seuils_refus"] == ["None"]
                        and table["gravites_pics"] in (["critique"], []),
            "api": served_outside == expected_served,
            "reprise": killed_at is None or (restarted_at is not None and measure_caught_up and recovered_at is not None),
            "rafale": throughput is None or bool(burst_caught_up),
            "contre_epreuves": oracle["contre_event_id"] != {m: v["refus"] for m, v in table["minutes"].items() if v["refus"]}
                               and (not spec["arret"] or oracle["contre_seuil"] != table["pics"]),
            "scenario": oracle["refus_republies"] > 0 and bool(oracle["pics"])
                        and (not spec["arret"] or oracle["minutes_au_seuil"] > 0),
        },
    }


def verdict(stat, target):
    return "atteinte" if stat is not None and stat < target else "non atteinte"


def main():
    missing = [k for k in ("JWT_SECRET", "LAKE_API_SECRET", "LAKE_STREAMING_SECRET") if not ENV.get(k)]
    if missing:
        raise SystemExit(f"variables absentes : {', '.join(missing)}")
    for name in ("market-kafka", "market-minio"):
        if not running(name):
            raise SystemExit(f"{name} n'est pas démarré : docker start market-kafka market-minio")
    RUN.mkdir(parents=True, exist_ok=False)
    run("build", ["docker", "compose", "build", "spark-payments", "dashboard-api"])
    phases = [phase(spec) for spec in PHASES]

    checks = []
    for p in phases:
        n = p["nom"]
        checks += [
            (f"{n} : réglages lus par le job = réglages de la phase, intervalle de checkpoint posé sur les deux tables",
             p["ok"]["reglages"]),
            (f"{n} : messages relus dans Kafka = messages attendus", p["ok"]["kafka"]),
            (f"{n} : alertes de refus de la table = référence (montant par payment_id), une ligne par refus",
             p["ok"]["refus"]),
            (f"{n} : paiements et refus par minute de la table = référence, pics = référence", p["ok"]["minutes"]),
            (f"{n} : gravité attention et seuil nul pour les refus, critique pour les pics", p["ok"]["gravites"]),
            (f"{n} : l'API sert les mêmes alertes que les tables"
             + (" (hors refus de la minute de la rafale de débit)" if p["debit"] else ""), p["ok"]["api"]),
            (f"{n} : contre-épreuve, référence dédoublonnée par event_id"
             + (" et référence « ≥ seuil »" if p["reprise"] else "") + " différentes des tables", p["ok"]["contre_epreuves"]),
            (f"{n} : scénario avec des refus republiés, un pic" + (" et une minute au seuil pile" if p["reprise"] else ""),
             p["ok"]["scenario"]),
        ]
        if p["refus_ecrits_par"] == "consommateur":
            checks.append((f"{n} : refus écrits par le consommateur = refus écrits à part par la requête Spark",
                           p["ok"]["egal_spark"]))
        if p["reprise"]:
            checks += [(f"{n} : job tué pendant l'envoi puis relancé, tous les refus de la panne servis ensuite",
                        p["ok"]["reprise"]),
                       (f"{n} : rafale de débit entièrement rattrapée", p["ok"]["rafale"])]
    results = {
        "execution_utc": STAMP, "seuil_par_minute": THRESHOLD, "mesure": MEASURE, "rafale": THROUGHPUT,
        "doublons": DUPLICATES, "paiements_republies": REPLAYS, "arret_apres_s": KILL_AFTER, "duree_panne_s": OUTAGE,
        "sondeur_s": POLL_EVERY, "phases": phases,
        "verifications": [{"verification": c, "ok": ok} for c, ok in checks], "etapes": STEPS,
    }
    results["statut"] = "OK" if all(ok for _, ok in checks) else "ECHEC"
    (RUN / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    write_report(results, checks)
    for c, ok in checks:
        print(f"{'OK' if ok else 'ECHEC'} {c}", flush=True)
    print(f"alertes de paiement : {results['statut']} ({RUN.name})")
    return 0 if results["statut"] == "OK" else 1


def write_report(r, checks):
    phases = r["phases"]
    last = next(p for p in phases if p["reprise"])
    rec, thr = last["reprise"], last["debit"]
    rows, steps, logs = [], [], []
    for p in phases:
        ev, kf = p["delai_evenement_api_s"], p["delai_envoi_kafka_api_s"]
        rows.append(f"| {p['nom']} | {ev['n']} | {ev['p50']} s | {ev['p95']} s | {ev['p99']} s | {ev['max']} s | "
                    f"{kf['p99']} s | {p['duree_lots_ms']['p50']} ms | {p['appels_api_ms']['p50']} ms | "
                    f"{p['appels_api_ms']['p95']} ms | {verdict(ev['p99'], TARGET_P99_S)} |")
        for stream in STREAMS:
            s, j = p["etapes_lots"][stream], p["journal_delta"][stream]
            if s:
                steps.append(f"| {p['nom']} | {stream} | {s['lots']} | {s['ecriture_ms']['p50']} ms | "
                             f"{s['ecriture_ms']['p90']} ms | {s['ecriture_ms']['max']} ms | {s['lots_lents']} | "
                             f"{s['etat_ms_p50']} ms | {s['offsets_ms_p50']} ms |")
            logs.append(f"| {p['nom']} | {stream} | {j['versions']} | {j['operations'].get('WRITE', 0)} | "
                        f"{j['operations'].get('OPTIMIZE', 0)} | {j['checkpoints']} | {j['fichiers_actifs']} |")
    lines = [
        "# Preuve des alertes « échec de paiement » et « pic d'échecs de paiement »",
        "",
        f"Exécution UTC : {r['execution_utc']}. Statut : **{r['statut']}**.",
        "",
        f"Scénario, une fois par phase : {MEASURE['count']} commandes avec leur paiement à {MEASURE['rate']}/s, dont 240 "
        f"refusées d'affilée (pic), {int(DUPLICATES * 100)} % de doublons et {int(REPLAYS * 100)} % de paiements "
        f"republiés avec un nouvel event_id. Seuil du pic : {THRESHOLD} refus par minute (voir l'en-tête du script). "
        "Chaque phase a ses tables, ses checkpoints et son API.",
        "",
        "Qui écrit les alertes de refus, et les réglages lus dans la ligne de démarrage du job Spark. Avec le "
        "consommateur (`data/payment_failures.py`), le job Spark garde les pics et écrit ses refus dans une table à "
        "part, comparée à celle du consommateur.",
        "",
        "| Phase | Refus écrits par | Lot Spark | Lot gardé en mémoire | Checkpoint du journal Delta, en versions | "
        "Seuil de compaction, en fichiers |",
        "|---|---|---|---|---|---|",
        *[f"| {p['nom']} | {p['refus_ecrits_par']} | {p['lot_s']} s | "
          + " | ".join(p["reglages_lus"].get(k, "illisible") for k in SETTINGS) + " |" for p in phases],
        "",
        f"Phase {last['nom']} : le job Spark et le consommateur sont tués (`docker kill`) {KILL_AFTER} s après le début "
        f"de l'envoi, restent arrêtés {OUTAGE} s et repartent, l'un sur son checkpoint, l'autre sur ses offsets et sa "
        f"table. Puis une minute de {THRESHOLD} refus, une de {THRESHOLD + 1}, et une rafale de {THROUGHPUT['count']} "
        "commandes envoyées sans limite pour le débit.",
        "",
        "Référence indépendante : relecture de Kafka sur la plage exacte de chaque phase, doublons exacts retirés, un "
        "paiement par payment_id ; refus, paiements et refus par minute, pics au-dessus du seuil.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        "| Phase | Refus attendus / dans la table | Lignes de refus | Pics attendus / dans la table | Refus republiés |",
        "|---|---|---|---|---|",
        *[f"| {p['nom']} | {p['refus_attendus']} / {p['refus_table']} | {p['lignes_refus']} | "
          f"{len(p['pics_attendus'])} / {len(p['pics_table'])} | {p['reference']['refus_republies']} |" for p in phases],
        "",
        f"## Délai entre l'événement et l'API, avant et après (cible p99 < {TARGET_P99_S} s)",
        "",
        "Refus du flux de mesure, hors arrêt du job ; sondeur toutes les 0,2 s depuis le réseau Docker.",
        "",
        "| Phase | Refus | p50 | p95 | p99 | max | p99 depuis l'envoi Kafka | Durée médiane d'un lot | Appel API p50 | "
        "Appel API p95 | Cible |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
        *rows,
        "",
        "## Où passe le temps d'un lot",
        "",
        "Lots non vides du flux de mesure, d'après le journal de celui qui écrit la table. Écriture : traitement et "
        "écriture Delta pour Spark (addBatch), écriture et compaction pour le consommateur. Offsets : journal et commit "
        "des offsets du checkpoint pour Spark, validation des offsets Kafka pour le consommateur. Lots lents : écriture "
        f"au-dessus de {SLOW_BATCH_MS} ms.",
        "",
        "| Phase | Requête | Lots | Écriture p50 | Écriture p90 | Écriture max | Lots lents | État p50 | Offsets p50 |",
        "|---|---|---|---|---|---|---|---|---|",
        *steps,
        "",
        "Journal Delta de chaque table en fin de phase (minutes au seuil et rafale comprises pour la dernière) :",
        "",
        "| Phase | Table | Versions | Écritures | Compactions | Checkpoints du journal | Fichiers actifs |",
        "|---|---|---|---|---|---|---|",
        *logs,
        "",
        f"## Reprise après l'arrêt brutal (cible < {TARGET_RECOVERY_S} s)",
        "",
        f"{rec['refus_pendant_la_panne']} refus envoyés pendant la panne. Tous servis par l'API {rec['reprise_s']} s après "
        f"la relance, soit {rec['interruption_s']} s après l'arrêt : cible "
        f"{verdict(rec['reprise_s'], TARGET_RECOVERY_S)}.",
        "",
        "## Débit",
        "",
        f"Rafale de {thr['messages_rafale']} paiements (doublons compris), envoyée en {thr['envoi_s']} s, rattrapée "
        f"{thr['rattrapage_s']} s après le début de l'envoi : **{thr['debit_bout_en_bout_msg_s']} paiements/s** de bout "
        f"en bout. {thr['lots_rafale']} lots ; le plus gros : {thr['plus_gros_lot']} messages (débit de traitement max "
        f"{thr['debit_traitement_max_msg_s']} messages/s).",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
