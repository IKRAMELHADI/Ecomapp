"""Alerte « saturation proche » et remplissage des entrepôts : alertes et états exacts malgré doublons et arrêt brutal,
délai événement → API, part des saturations annoncées avant le plein, débit.

Lancer depuis la racine du dépôt : python data/validation/warehouse-fill/validate.py
Prérequis : Docker Desktop, AQUASAVE_JWT_SECRET, LAKE_API_SECRET et LAKE_STREAMING_SECRET dans l'environnement ou dans .env,
Kafka (topics créés) et MinIO (comptes créés) démarrés : docker start market-kafka market-minio
Le compte root de MinIO n'est pas utilisé : job, API et relectures passent par lake-streaming et lake-api.
Pas d'événement en retard ici, pour la même raison que la preuve de la rupture proche (data/validation/stock-alerts) ;
les retards sont couverts par data/tests/test_alerts.py.
L'état des entrepôts est comparé avant la rafale : ses événements partent tous au même instant, et à heure égale Spark
départage le dernier état par event_id, pas par l'ordre d'envoi.
La graine de la mesure donne au moins une minute dont le pic vaut exactement 90 %, quelle que soit l'heure de départ :
sans elle, la contre-épreuve « ≥ 90 » ne pourrait rien distinguer.
"""
import json
import os
import statistics
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
RUN = OUT / f"run-{STAMP}"

JOB, PRODUCER, API, POLLER = "market-entrepots-preuve", "market-producer-entrepots-preuve", \
    "market-api-entrepots-preuve", "market-sondeur-entrepots"
NETWORK = ["--network", "ecomapp_default"]
PREFIX = f"consumption/preuve-entrepots/{STAMP}"
TABLE = f"{PREFIX}/warehouse_fill"
CHECKPOINTS = f"checkpoints/preuve-entrepots/{STAMP}"
THRESHOLD = 90
MEASURE = {"count": 1500, "rate": 3, "seed": 62}
BURST = {"count": 20000, "rate": 0, "seed": 63}
DUPLICATES = 0.05
KILL_AFTER, OUTAGE, CATCH_UP_TIMEOUT = 420, 10, 300
# Les mesures ne gardent que ce qui précède l'arrêt du job, avec cette marge.
MARGIN_S = 5
POLL_EVERY = 0.5
TARGET_P95_S = 5

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())
SECRETS = [v for k, v in ENV.items() if v and (k == "AQUASAVE_JWT_SECRET" or k.startswith("LAKE_"))]
API_ACCOUNT = ["-e", "MINIO_ACCESS_KEY=lake-api", "-e", f"MINIO_SECRET_KEY={ENV.get('LAKE_API_SECRET', '')}"]
STEPS = []

# Tourne dans le réseau Docker : même horloge que le producteur et Kafka. N'écrit que les alertes nouvelles ou changées.
SONDEUR = """
import json, os, sys, time
from datetime import datetime, timedelta, timezone
import httpx, jwt
url, every, out = sys.argv[1], float(sys.argv[2]), sys.argv[3]
claims = {"iss": "aquasave-gateway", "aud": "aquasave-api", "iat": datetime.now(timezone.utc),
          "sub": "sondeur", "roles": ["logistics"], "exp": datetime.now(timezone.utc) + timedelta(hours=2)}
headers = {"Authorization": "Bearer " + jwt.encode(claims, os.environ["AQUASAVE_JWT_SECRET"], algorithm="HS256")}
known = {}
with httpx.Client(timeout=5) as client, open(out, "a", encoding="utf-8") as f:
    while True:
        asked = time.time()
        try:
            alerts = client.get(url, headers=headers).json()["alerts"]
            seen = time.time()
            for a in alerts:
                if a["type"] == "saturation_proche" and known.get(a["alert_id"]) != (a["value"], a["severity"]):
                    known[a["alert_id"]] = (a["value"], a["severity"])
                    f.write(json.dumps({"t": seen, "alert_id": a["alert_id"], "value": a["value"],
                                        "severity": a["severity"]}) + "\\n")
            f.flush()
        except (httpx.HTTPError, KeyError, ValueError):
            pass
        time.sleep(max(0.0, every - (time.time() - asked)))
"""

ENTREPOTS = """
import json, os, sys
from datetime import datetime, timedelta, timezone
import httpx, jwt
claims = {"iss": "aquasave-gateway", "aud": "aquasave-api", "iat": datetime.now(timezone.utc),
          "sub": "preuve", "roles": ["logistics"], "exp": datetime.now(timezone.utc) + timedelta(minutes=5)}
headers = {"Authorization": "Bearer " + jwt.encode(claims, os.environ["AQUASAVE_JWT_SECRET"], algorithm="HS256")}
response = httpx.get(sys.argv[1], headers=headers, timeout=10)
print(json.dumps({"code": response.status_code, **response.json()}))
"""

# Référence indépendante du code Spark et du producteur : relecture de Kafka, doublons retirés.
ORACLE = """
import json, sys
from datetime import datetime
from confluent_kafka import Consumer, TopicPartition
from events import check_event, from_bytes
start, mid, end = (json.loads(a) for a in sys.argv[1:4])
threshold = int(sys.argv[4])
consumer = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "preuve-entrepots", "enable.auto.commit": False})
consumer.assign([TopicPartition("logistics.events", int(p), o) for p, o in start.items()])
todo = sum(end[p] - start[p] for p in start)
seen, levels, read = set(), [], 0
while read < todo:
    msg = consumer.poll(10)
    if msg is None:
        break
    if msg.error() or msg.offset() >= end[str(msg.partition())]:
        continue
    read += 1
    event = from_bytes(msg.value())
    if check_event(event) or event["event_type"] != "warehouse_stock_updated" or event["event_id"] in seen:
        continue
    p = event["payload"]
    if any(k not in p for k in ("warehouse_id", "stock_quantity", "capacity_units")):
        continue
    seen.add(event["event_id"])
    stock, capacity = p["stock_quantity"], p["capacity_units"]
    levels.append({"warehouse": p["warehouse_id"], "partition": msg.partition(), "offset": msg.offset(),
                   "measure": msg.offset() < mid[str(msg.partition())], "minute": event["event_time"][:16] + "Z",
                   # Arrondi au pourcent supérieur, en entiers ; le seuil se compare sur le taux exact.
                   "pct": -(-stock * 100 // capacity), "high": stock * 100 > threshold * capacity,
                   "full": stock == capacity, "stock": stock, "capacity": capacity,
                   "event": datetime.fromisoformat(event["event_time"].replace("Z", "+00:00")).timestamp(),
                   "sent": msg.timestamp()[1] / 1000})
consumer.close()
# Un entrepôt est toujours dans la même partition (clé Kafka) : l'ordre des offsets est le sien.
levels.sort(key=lambda m: (m["partition"], m["offset"]))
peaks, last, first_high, states = {}, {}, {}, {}
for m in levels:
    key = f"saturation_proche:{m['warehouse']}:{m['minute']}"
    peaks[key] = max(peaks.get(key, m["pct"]), m["pct"])
    last[key] = m["pct"]
    if m["high"] and key not in first_high:
        first_high[key] = {"event": m["event"], "sent": m["sent"]}
    if m["measure"]:
        states[str(m["warehouse"])] = {"stock_quantity": m["stock"], "capacity_units": m["capacity"]}
saturations, high_since, full = [], {}, set()
for m in levels:
    w = m["warehouse"]
    if not m["high"]:
        high_since.pop(w, None)
    else:
        since = high_since.setdefault(w, m)
        if m["full"] and w not in full:
            saturations.append({"warehouse": w, "at_sent": m["sent"], "high_since_sent": since["sent"],
                                "high_since_minute": since["minute"]})
    if m["full"]:
        full.add(w)
    else:
        full.discard(w)
print(json.dumps({
    "messages_attendus": todo, "messages_lus": read, "etats_recus": len(levels),
    "alertes": {k: v for k, v in peaks.items() if v > threshold},
    "premier_passage": {k: v for k, v in first_high.items() if peaks[k] > threshold},
    "minutes_au_seuil": sum(v == threshold for v in peaks.values()),
    "contre_seuil": {k: v for k, v in peaks.items() if v >= threshold},
    "contre_derniere_valeur": {k: v for k, v in last.items() if v > threshold},
    "etats": states,
    "saturations": saturations,
}))
"""

TABLE_CHECK = """
import json, os, sys
from deltalake import DeltaTable
opts = {"AWS_ENDPOINT_URL": "http://minio:9000", "AWS_ACCESS_KEY_ID": os.environ["MINIO_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SECRET_KEY"], "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true"}
dt = DeltaTable(sys.argv[1], storage_options=opts)
rows = dt.to_pyarrow_table().to_pylist()
high = {}
for r in rows:
    if r["alert_id"] and (r["alert_id"] not in high or r["peak_fill_pct"] > high[r["alert_id"]]["peak_fill_pct"]):
        high[r["alert_id"]] = r
print(json.dumps({"version": dt.version(), "lignes": len(rows),
                  "alertes": {k: r["peak_fill_pct"] for k, r in high.items()},
                  "gravites": {k: r["severity"] for k, r in high.items()}}))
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
                 "--bootstrap-server", "localhost:9092", "--topic", "logistics.events"])
    return {line.split(":")[1]: int(line.split(":")[2]) for line in out.split() if line.startswith("logistics.events:")}


def batches(logs=None):
    # Le job fait aussi tourner les requêtes du pic et du stock : seules les lignes du remplissage comptent ici.
    found = []
    for line in (logs if logs is not None else quiet(["docker", "logs", JOB])).splitlines():
        if line.startswith("batch=") and line.rstrip().endswith(" stream=warehouse_fill"):
            fields = dict(p.split("=", 1) for p in line.split() if "=" in p)
            found.append({"batch": int(fields["batch"]), "input_rows": int(fields["input_rows"]),
                          "duration_ms": int(fields["duration_ms"]), "offsets": int(fields["offsets"]),
                          "processed_rate": float(fields["processed_rate"].removesuffix("/s"))})
    return found


def job_position():
    done = batches()
    return done[-1]["offsets"] if done else 0


def wait_caught_up(timeout):
    deadline, caught_up = time.monotonic() + timeout, 0
    while caught_up < 3 and time.monotonic() < deadline:
        caught_up = caught_up + 1 if job_position() >= sum(kafka_offsets().values()) else 0
        time.sleep(1)
    return caught_up >= 3


def clock_offset():
    # Horloge des conteneurs moins celle de l'hôte : l'arrêt du job est daté sur l'hôte, les événements dans Docker.
    before = time.time()
    inside = float(quiet(["docker", "exec", POLLER, "python", "-c", "import time; print(time.time())"]))
    return inside - (before + time.time()) / 2


def produce(phase, params, detach=False):
    name = ["-d", "--name", PRODUCER] if detach else ["--rm"]
    args = [f"--{k}={v}" for k, v in params.items()] + [f"--duplicates={DUPLICATES}", f"--fill-threshold={THRESHOLD}"]
    return run(f"producteur-{phase}", ["docker", "compose", "run", *name, "--no-deps", "spark-alerts", "python",
                                       "produce_stock.py", "--warehouses", *args])


def percentile(values, q):
    ordered = sorted(values)
    return ordered[max(0, round(q * len(ordered)) - 1)]


def stats(values):
    if not values:
        return {"n": 0, "p50_s": None, "p95_s": None, "max_s": None}
    return {"n": len(values), "p50_s": round(statistics.median(values), 2), "p95_s": round(percentile(values, 0.95), 2),
            "max_s": round(max(values), 2)}


def share(part, whole):
    return round(100 * part / whole, 1) if whole else None


def main():
    missing = [k for k in ("AQUASAVE_JWT_SECRET", "LAKE_API_SECRET", "LAKE_STREAMING_SECRET") if not ENV.get(k)]
    if missing:
        raise SystemExit(f"variables absentes : {', '.join(missing)}")
    for name in ("market-kafka", "market-minio"):
        if not running(name):
            raise SystemExit(f"{name} n'est pas démarré : docker start market-kafka market-minio")
    RUN.mkdir(parents=True, exist_ok=False)
    quiet(["docker", "rm", "-f", JOB, PRODUCER, API, POLLER])

    run("build", ["docker", "compose", "build", "spark-alerts", "dashboard-api"])
    start = kafka_offsets()
    started = datetime.now(timezone.utc)
    # Les quatre requêtes du job écrivent dans des tables et des checkpoints de preuve, jamais dans les réels.
    run("job", ["docker", "compose", "run", "-d", "--no-deps", "--name", JOB,
                "-e", f"ALERTS_TABLE=s3a://{PREFIX}/alerts",
                "-e", f"ALERTS_CHECKPOINT=s3a://{CHECKPOINTS}/alerts",
                "-e", "ALERTS_STARTING_OFFSETS=latest",
                "-e", f"ALERTS_STOCK_TABLE=s3a://{PREFIX}/alerts_stock",
                "-e", f"ALERTS_STOCK_CHECKPOINT=s3a://{CHECKPOINTS}/alerts_stock",
                "-e", "ALERTS_STOCK_STARTING_OFFSETS=latest",
                "-e", f"WAREHOUSE_FILL_TABLE=s3a://{TABLE}",
                "-e", f"WAREHOUSE_FILL_CHECKPOINT=s3a://{CHECKPOINTS}/warehouse_fill",
                "-e", f"WAREHOUSE_FILL_STARTING_OFFSETS={json.dumps({'logistics.events': start})}",
                "-e", f"CART_SESSIONS_TABLE=s3a://{PREFIX}/cart_sessions",
                "-e", f"CART_SESSIONS_CHECKPOINT=s3a://{CHECKPOINTS}/cart_sessions",
                "-e", "CART_SESSIONS_STARTING_OFFSETS=latest",
                "-e", f"WAREHOUSE_FILL_THRESHOLD_PCT={THRESHOLD}", "spark-alerts"])
    deadline = time.monotonic() + 180
    while quiet(["docker", "logs", JOB]).count("query started") < 4:
        if time.monotonic() > deadline or not running(JOB):
            raise SystemExit("le job d'alertes n'a pas démarré")
        time.sleep(2)
    run("api", ["docker", "run", "-d", "--name", API, *NETWORK, "-e", "MINIO_ENDPOINT=http://minio:9000", *API_ACCOUNT,
                "-e", "AQUASAVE_JWT_SECRET", "-e", f"ALERTS_TABLE=s3://{PREFIX}/alerts",
                "-e", f"ALERTS_STOCK_TABLE=s3://{PREFIX}/alerts_stock", "-e", f"WAREHOUSE_FILL_TABLE=s3://{TABLE}",
                "-e", f"PAYMENT_FAILURES_TABLE=s3://{PREFIX}/payment_failures",
                "-e", f"PAYMENT_PEAKS_TABLE=s3://{PREFIX}/payment_peaks",
                "-e", f"CART_SESSIONS_TABLE=s3://{PREFIX}/cart_sessions",
                "-e", f"WAREHOUSE_FILL_THRESHOLD_PCT={THRESHOLD}", "market-dashboard-api"])
    polls = RUN / "sondes.jsonl"
    polls.touch()
    since = (started - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:00Z")
    run("sondeur", ["docker", "run", "-d", "--name", POLLER, *NETWORK, "-e", "AQUASAVE_JWT_SECRET", "-v", f"{RUN}:/out",
                    "market-dashboard-api", "python", "-c", SONDEUR,
                    f"http://{API}:8000/v1/dashboard/alerts?since={since}&limit=500", str(POLL_EVERY), "/out/sondes.jsonl"])
    time.sleep(5)
    offset = clock_offset()

    measure_started = time.monotonic()
    produce("mesure", MEASURE, detach=True)
    killed = restarted = False
    while running(PRODUCER) or not restarted:
        elapsed = time.monotonic() - measure_started
        if not killed and elapsed >= KILL_AFTER:
            run("arret-brutal", ["docker", "kill", JOB])
            killed, killed_at = True, time.time() + offset
            killed_mono = time.monotonic()
        if killed and not restarted and time.monotonic() - killed_mono >= OUTAGE:
            run("relance", ["docker", "start", JOB])
            restarted = True
        if elapsed > MEASURE["count"] / MEASURE["rate"] + CATCH_UP_TIMEOUT:
            raise SystemExit("phase de mesure trop longue")
        time.sleep(1)
    run("producteur-mesure-logs", ["docker", "logs", PRODUCER])
    quiet(["docker", "rm", "-f", PRODUCER])
    measure_caught_up = wait_caught_up(CATCH_UP_TIMEOUT)
    mid = kafka_offsets()
    warehouses = last_json(run("entrepots-api", ["docker", "exec", POLLER, "python", "-c", ENTREPOTS,
                                                 f"http://{API}:8000/v1/dashboard/warehouses"]))

    # La rafale part toute au même instant : dans une minute à elle, sinon elle relève le pic des dernières minutes de la
    # mesure, dont celle qui culmine à 90 % (premier run, 13/12 : la contre-épreuve n'avait plus rien à distinguer).
    time.sleep(60 - (time.time() + offset) % 60 + 2)
    burst_from = len(batches())
    burst_start = time.monotonic()
    before_burst = sum(mid.values())
    produce("rafale", BURST)
    sent_s = time.monotonic() - burst_start
    burst_caught_up = wait_caught_up(CATCH_UP_TIMEOUT)
    burst_s = time.monotonic() - burst_start
    burst_messages = sum(kafka_offsets().values()) - before_burst
    time.sleep(5)
    run("arret-sondeur", ["docker", "stop", POLLER])

    end = kafka_offsets()
    job_logs = run("job-logs", ["docker", "logs", JOB])
    oracle = last_json(run("reference-kafka", ["docker", "compose", "run", "--rm", "--no-deps", "spark-alerts", "python",
                                               "-c", ORACLE, json.dumps(start), json.dumps(mid), json.dumps(end),
                                               str(THRESHOLD)]))
    table = last_json(run("table-delta", ["docker", "run", "--rm", *NETWORK, *API_ACCOUNT, "market-dashboard-api",
                                          "python", "-c", TABLE_CHECK, f"s3://{TABLE}"]))
    quiet(["docker", "rm", "-f", JOB, API, POLLER])

    samples = [json.loads(line) for line in polls.read_text(encoding="utf-8").splitlines() if line]
    first_seen, served, shown = {}, {}, {}
    for s in samples:
        first_seen.setdefault(s["alert_id"], s["t"])
        served[s["alert_id"]] = s["value"]
        _, warehouse, minute = s["alert_id"].split(":", 2)
        shown.setdefault(int(warehouse), []).append((minute, s["t"]))

    cutoff = killed_at - MARGIN_S
    from_event, from_kafka, unseen = [], [], 0
    for alert_id, crossed in oracle["premier_passage"].items():
        if crossed["sent"] >= cutoff:
            continue
        if alert_id not in first_seen:
            unseen += 1
            continue
        from_event.append(first_seen[alert_id] - crossed["event"])
        from_kafka.append(first_seen[alert_id] - crossed["sent"])

    saturations = []
    for s in oracle["saturations"]:
        if s["at_sent"] >= cutoff:
            continue
        # Annoncée : entre le passage au-dessus du seuil et le plein, l'API a affiché pour cet entrepôt une alerte
        # nouvelle ou plus haute. Une alerte restée affichée d'un épisode précédent ne compte pas.
        times = [t for minute, t in shown.get(s["warehouse"], [])
                 if minute >= s["high_since_minute"] and s["high_since_sent"] <= t < s["at_sent"]]
        warned = min(times) if times else None
        saturations.append({"entrepot": s["warehouse"], "avance_possible_s": round(s["at_sent"] - s["high_since_sent"], 2),
                            "annoncee": warned is not None,
                            "annoncee_avant_s": round(s["at_sent"] - warned, 2) if warned else None})
    sudden = [s for s in saturations if s["avance_possible_s"] == 0]
    gradual = [s for s in saturations if s["avance_possible_s"] > 0]
    ample = [s for s in saturations if s["avance_possible_s"] >= TARGET_P95_S]
    warned_ahead = [s["annoncee_avant_s"] for s in saturations if s["annoncee"]]
    before_full = {
        "saturations": len(saturations), "brutales": len(sudden), "progressives": len(gradual),
        "avec_au_moins_5_s": len(ample),
        "annoncees_pct": share(sum(s["annoncee"] for s in saturations), len(saturations)),
        "annoncees_progressives_pct": share(sum(s["annoncee"] for s in gradual), len(gradual)),
        "annoncees_au_moins_5_s_pct": share(sum(s["annoncee"] for s in ample), len(ample)),
        "avance_possible_mediane_s": round(statistics.median(s["avance_possible_s"] for s in gradual), 2) if gradual else None,
        "annoncee_avant_mediane_s": round(statistics.median(warned_ahead), 2) if warned_ahead else None,
    }

    listed = warehouses.get("warehouses", [])
    api_states = {str(w["warehouse_id"]): {"stock_quantity": w["stock_quantity"], "capacity_units": w["capacity_units"]}
                  for w in listed}
    consistent = all(
        w["fill_rate_pct"] == -(-w["stock_quantity"] * 1000 // w["capacity_units"]) / 10
        and (w["status"] == "saturation_proche") == (w["stock_quantity"] * 100 > THRESHOLD * w["capacity_units"])
        for w in listed
    )

    worked = [b for b in batches(job_logs) if b["input_rows"]]
    burst_batches = [b for b in batches(job_logs)[burst_from:] if b["input_rows"]]
    throughput = {
        "messages_rafale": burst_messages, "envoi_s": round(sent_s, 1), "rattrapage_s": round(burst_s, 1),
        "debit_bout_en_bout_msg_s": round(burst_messages / burst_s) if burst_s else None,
        "lots_rafale": len(burst_batches),
        "plus_gros_lot": max((b["input_rows"] for b in burst_batches), default=None),
        "duree_plus_gros_lot_ms": max(burst_batches, key=lambda b: b["input_rows"])["duration_ms"] if burst_batches else None,
        "debit_traitement_max_msg_s": max((b["processed_rate"] for b in burst_batches), default=None),
    }
    latency = {"depuis_evenement": stats(from_event), "depuis_envoi_kafka": stats(from_kafka), "jamais_vues": unseen}

    expected = oracle["alertes"]
    found = table["alertes"]
    checks = [
        ("messages relus dans Kafka = messages attendus", oracle["messages_lus"] == oracle["messages_attendus"]),
        ("alertes de la table = référence Kafka (pic par entrepôt et par minute), ni manquante ni en trop",
         found == expected),
        ("gravité critique si et seulement si le pic vaut 100 %",
         all((table["gravites"][k] == "critique") == (v >= 100) for k, v in found.items())),
        ("l'API sert les mêmes alertes que la table", served == found),
        ("/warehouses avant la rafale = dernier état de chaque entrepôt d'après Kafka, taux et statut cohérents",
         warehouses.get("code") == 200 and api_states == oracle["etats"] and consistent),
        ("job tué pendant l'envoi puis relancé, retard rattrapé", killed and restarted and measure_caught_up),
        ("rafale entièrement rattrapée", burst_caught_up),
        ("contre-épreuve : référence « pic ≥ 90 % » et référence « dernière valeur de la minute » différentes de la table",
         oracle["contre_seuil"] != found and oracle["contre_derniere_valeur"] != found),
        ("au moins une alerte critique et une saturation annoncée dans le scénario",
         any(v >= 100 for v in found.values()) and bool(warned_ahead)),
    ]
    results = {
        "execution_utc": STAMP, "seuil_pct": THRESHOLD, "mesure": MEASURE, "rafale": BURST, "doublons": DUPLICATES,
        "arret_apres_s": KILL_AFTER, "duree_panne_s": OUTAGE, "marge_avant_arret_s": MARGIN_S, "table": TABLE,
        "ecart_horloge_conteneurs_s": round(offset, 3), "arret_job_horloge_conteneurs": killed_at,
        "reference_kafka": {k: oracle[k] for k in ("messages_attendus", "messages_lus", "etats_recus", "minutes_au_seuil")},
        "alertes_attendues": len(expected), "alertes_critiques": sum(v >= 100 for v in expected.values()),
        "alertes_table": len(found), "lignes_table": table["lignes"], "version_table": table["version"],
        "entrepots_api": listed, "entrepots_reference": oracle["etats"],
        "lots_avec_donnees": len(worked), "delai_evenement_api": latency, "avant_le_plein": before_full,
        "debit": throughput, "saturations": saturations,
        "verifications": [{"verification": c, "ok": ok} for c, ok in checks], "etapes": STEPS,
    }
    results["statut"] = "OK" if all(ok for _, ok in checks) else "ECHEC"
    (RUN / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    ev, kf, bf = latency["depuis_evenement"], latency["depuis_envoi_kafka"], before_full
    lines = [
        "# Preuve de l'alerte « saturation proche » et du remplissage des entrepôts",
        "",
        f"Exécution UTC : {STAMP}. Statut : **{results['statut']}**.",
        "",
        f"Scénario : {MEASURE['count']} mises à jour du stock de 5 entrepôts à {MEASURE['rate']}/s, "
        f"{int(DUPLICATES * 100)} % de doublons, seuil {THRESHOLD} %. Le job est tué (`docker kill`) {KILL_AFTER} s après "
        f"le début de l'envoi, reste arrêté {OUTAGE} s, puis repart sur son checkpoint. L'état des entrepôts est lu dans "
        f"l'API une fois le retard rattrapé. Ensuite, une rafale de {BURST['count']} mises à jour envoyées sans limite "
        f"mesure le débit. Pas d'événement en retard (voir l'en-tête du script).",
        "",
        "Référence indépendante : relecture de Kafka sur la plage exacte, doublons retirés, pic du remplissage par "
        "entrepôt et par minute, dernier état de chaque entrepôt avant la rafale ; saturations reconstituées entrepôt "
        f"par entrepôt dans l'ordre des offsets. {oracle['minutes_au_seuil']} minute(s) culminent exactement à "
        f"{THRESHOLD} % : la contre-épreuve « ≥ » a de quoi échouer.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        f"Alertes : {len(expected)} attendues dont {results['alertes_critiques']} critiques, {len(found)} dans la table "
        f"({table['lignes']} lignes ajoutées), {len(served)} servies par l'API.",
        "",
        "## État des entrepôts servi par l'API (avant la rafale)",
        "",
        "| Entrepôt | Stock | Capacité | Remplissage | Statut |",
        "|---|---|---|---|---|",
        *[f"| {w['warehouse_id']} | {w['stock_quantity']} | {w['capacity_units']} | {w['fill_rate_pct']} % | {w['status']} |"
          for w in listed],
        "",
        f"## Délai entre l'événement et l'API (alertes levées avant l'arrêt du job, cible p95 < {TARGET_P95_S} s)",
        "",
        "| Depuis | Alertes | p50 | p95 | max | Cible |",
        "|---|---|---|---|---|---|",
        f"| l'heure de l'événement | {ev['n']} | {ev['p50_s']} s | {ev['p95_s']} s | {ev['max_s']} s | "
        f"{'atteinte' if ev['p95_s'] is not None and ev['p95_s'] < TARGET_P95_S else 'non atteinte'} |",
        f"| l'envoi dans Kafka | {kf['n']} | {kf['p50_s']} s | {kf['p95_s']} s | {kf['max_s']} s | "
        f"{'atteinte' if kf['p95_s'] is not None and kf['p95_s'] < TARGET_P95_S else 'non atteinte'} |",
        "",
        "Le sondeur interroge l'API toutes les 0,5 s depuis le réseau Docker, avec la même horloge que le producteur.",
        "",
        "## Saturations annoncées avant le plein (avant l'arrêt du job)",
        "",
        "Une saturation est annoncée quand, entre le passage de l'entrepôt au-dessus du seuil et l'envoi de la mise à "
        "jour qui le remplit, l'API affiche pour cet entrepôt une alerte nouvelle ou plus haute. Une grosse livraison "
        "qui remplit l'entrepôt d'un coup ne laisse aucune avance possible.",
        "",
        "| Saturations | Annoncées | Part |",
        "|---|---|---|",
        f"| toutes ({bf['saturations']}) | {sum(s['annoncee'] for s in saturations)} | {bf['annoncees_pct']} % |",
        f"| progressives, passées au-dessus du seuil avant le plein ({bf['progressives']}) | "
        f"{sum(s['annoncee'] for s in gradual)} | {bf['annoncees_progressives_pct']} % |",
        f"| avec au moins {TARGET_P95_S} s d'avance possible ({bf['avec_au_moins_5_s']}) | "
        f"{sum(s['annoncee'] for s in ample)} | {bf['annoncees_au_moins_5_s_pct']} % |",
        f"| brutales ({bf['brutales']}) | {sum(s['annoncee'] for s in sudden)} | sans avance possible |",
        "",
        f"Avance possible médiane (progressives) : {bf['avance_possible_mediane_s']} s. Avance réelle médiane de "
        f"l'annonce : {bf['annoncee_avant_mediane_s']} s.",
        "",
        "## Débit",
        "",
        f"Rafale de {throughput['messages_rafale']} messages (doublons compris), envoyée en {throughput['envoi_s']} s, "
        f"rattrapée {throughput['rattrapage_s']} s après le début de l'envoi : "
        f"**{throughput['debit_bout_en_bout_msg_s']} messages/s** de bout en bout. {throughput['lots_rafale']} lots ; "
        f"le plus gros : {throughput['plus_gros_lot']} messages en {throughput['duree_plus_gros_lot_ms']} ms "
        f"(débit de traitement max {throughput['debit_traitement_max_msg_s']} messages/s).",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for c, ok in checks:
        print(f"{'OK' if ok else 'ECHEC'} {c}", flush=True)
    print(f"saturation proche : {results['statut']} ({RUN.name})")
    return 0 if results["statut"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
