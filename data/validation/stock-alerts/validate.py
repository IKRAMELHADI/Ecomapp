"""Alerte « rupture proche » : alertes exactes malgré doublons et arrêt brutal, délai événement → API, part des
ruptures annoncées avant d'arriver, débit.

Lancer depuis la racine du dépôt : python data/validation/stock-alerts/validate.py
Prérequis : Docker Desktop, AQUASAVE_JWT_SECRET, LAKE_API_SECRET et LAKE_STREAMING_SECRET dans l'environnement ou dans .env,
Kafka (topics créés) et MinIO (comptes créés) démarrés : docker start market-kafka market-minio
Le compte root de MinIO n'est pas utilisé : job, API et relectures passent par lake-streaming et lake-api.
Pas d'événement en retard ici : Spark n'écarte un retardataire qu'une fois son watermark posé (3e lot), un retard
envoyé au démarrage rendrait la référence dépendante du moment. Les retards sont couverts par data/tests/test_alerts.py.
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

JOB, PRODUCER, API, POLLER = "market-stock-alertes-preuve", "market-producer-stock-preuve", "market-api-stock-preuve", \
    "market-sondeur-stock"
NETWORK = ["--network", "ecomapp_default"]
PREFIX = f"consumption/preuve-stock-alertes/{STAMP}"
TABLE = f"{PREFIX}/alerts_stock"
THRESHOLD = 5
MEASURE = {"count": 900, "rate": 3, "seed": 51}
BURST = {"count": 20000, "rate": 0, "seed": 52}
DUPLICATES = 0.05
KILL_AFTER, OUTAGE, CATCH_UP_TIMEOUT = 240, 10, 300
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
                if a["type"] == "rupture_proche" and known.get(a["alert_id"]) != (a["value"], a["severity"]):
                    known[a["alert_id"]] = (a["value"], a["severity"])
                    f.write(json.dumps({"t": seen, "alert_id": a["alert_id"], "value": a["value"],
                                        "severity": a["severity"]}) + "\\n")
            f.flush()
        except (httpx.HTTPError, KeyError, ValueError):
            pass
        time.sleep(max(0.0, every - (time.time() - asked)))
"""

# Référence indépendante du code Spark et du producteur : relecture de Kafka, doublons retirés.
ORACLE = """
import json, sys
from datetime import datetime
from confluent_kafka import Consumer, TopicPartition
from events import check_event, from_bytes
MOVES = ("stock_reserved", "stock_released", "stock_confirmed", "stock_adjusted")
start, end, threshold = json.loads(sys.argv[1]), json.loads(sys.argv[2]), int(sys.argv[3])
consumer = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "preuve-stock-alertes", "enable.auto.commit": False})
consumer.assign([TopicPartition("inventory.events", int(p), o) for p, o in start.items()])
todo = sum(end[p] - start[p] for p in start)
seen, moves, read = set(), [], 0
while read < todo:
    msg = consumer.poll(10)
    if msg is None:
        break
    if msg.error() or msg.offset() >= end[str(msg.partition())]:
        continue
    read += 1
    event = from_bytes(msg.value())
    if check_event(event) or event["event_type"] not in MOVES or event["event_id"] in seen:
        continue
    seen.add(event["event_id"])
    p = event["payload"]
    moves.append({"line": f"{p['product_id']}:{p['warehouse_id']}", "partition": msg.partition(), "offset": msg.offset(),
                  "minute": event["event_time"][:16] + "Z", "available": p["available_quantity"],
                  "event": datetime.fromisoformat(event["event_time"].replace("Z", "+00:00")).timestamp(),
                  "sent": msg.timestamp()[1] / 1000})
consumer.close()
# Une ligne produit/entrepôt est toujours dans la même partition (clé Kafka) : l'ordre des offsets est le sien.
moves.sort(key=lambda m: (m["partition"], m["offset"]))
lows, last, first_low = {}, {}, {}
for m in moves:
    key = f"rupture_proche:{m['line']}:{m['minute']}"
    lows[key] = min(lows.get(key, m["available"]), m["available"])
    last[key] = m["available"]
    if m["available"] <= threshold and key not in first_low:
        first_low[key] = {"event": m["event"], "sent": m["sent"]}
ruptures, low_since, at_zero = [], {}, set()
for m in moves:
    line = m["line"]
    if m["available"] > threshold:
        low_since.pop(line, None)
    else:
        since = low_since.setdefault(line, m)
        if m["available"] == 0 and line not in at_zero:
            ruptures.append({"line": line, "at_sent": m["sent"], "at_event": m["event"], "low_since_sent": since["sent"],
                             "low_since_minute": since["minute"]})
    if m["available"] > 0:
        at_zero.discard(line)
    else:
        at_zero.add(line)
print(json.dumps({
    "messages_attendus": todo, "messages_lus": read, "mouvements": len(moves),
    "lignes": len({m["line"] for m in moves}),
    "alertes": {k: v for k, v in lows.items() if v <= threshold},
    "premier_passage": {k: v for k, v in first_low.items() if lows[k] <= threshold},
    "contre_seuil": {k: v for k, v in lows.items() if v <= threshold - 1},
    "contre_derniere_valeur": {k: v for k, v in last.items() if v <= threshold},
    "ruptures": ruptures,
}))
"""

TABLE_CHECK = """
import json, os, sys
from deltalake import DeltaTable
opts = {"AWS_ENDPOINT_URL": "http://minio:9000", "AWS_ACCESS_KEY_ID": os.environ["MINIO_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SECRET_KEY"], "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true"}
dt = DeltaTable(sys.argv[1], storage_options=opts)
rows = dt.to_pyarrow_table().to_pylist()
low = {}
for r in rows:
    if r["alert_id"] not in low or r["value"] < low[r["alert_id"]]["value"]:
        low[r["alert_id"]] = r
print(json.dumps({"version": dt.version(), "lignes": len(rows),
                  "alertes": {k: r["value"] for k, r in low.items()},
                  "gravites": {k: r["severity"] for k, r in low.items()}}))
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
                 "--bootstrap-server", "localhost:9092", "--topic", "inventory.events"])
    return {line.split(":")[1]: int(line.split(":")[2]) for line in out.split() if line.startswith("inventory.events:")}


def batches(logs=None):
    # Le job fait aussi tourner la requête du pic : seules les lignes de la requête de stock comptent ici.
    found = []
    for line in (logs if logs is not None else quiet(["docker", "logs", JOB])).splitlines():
        if line.startswith("batch=") and line.rstrip().endswith(" stream=alerts_stock"):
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
    args = [f"--{k}={v}" for k, v in params.items()] + [f"--duplicates={DUPLICATES}", f"--threshold={THRESHOLD}"]
    return run(f"producteur-{phase}", ["docker", "compose", "run", *name, "--no-deps", "spark-alerts", "python",
                                       "produce_stock.py", *args])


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
    run("job", ["docker", "compose", "run", "-d", "--no-deps", "--name", JOB,
                "-e", f"ALERTS_TABLE=s3a://{PREFIX}/alerts",
                "-e", f"ALERTS_CHECKPOINT=s3a://checkpoints/preuve-stock-alertes/{STAMP}/alerts",
                "-e", "ALERTS_STARTING_OFFSETS=latest",
                "-e", f"ALERTS_STOCK_TABLE=s3a://{TABLE}",
                "-e", f"ALERTS_STOCK_CHECKPOINT=s3a://checkpoints/preuve-stock-alertes/{STAMP}/alerts_stock",
                "-e", f"ALERTS_STOCK_STARTING_OFFSETS={json.dumps({'inventory.events': start})}",
                # Les requêtes du remplissage et des paniers tournent aussi : on les isole des tables et checkpoints
                # réels.
                "-e", f"WAREHOUSE_FILL_TABLE=s3a://{PREFIX}/warehouse_fill",
                "-e", f"WAREHOUSE_FILL_CHECKPOINT=s3a://checkpoints/preuve-stock-alertes/{STAMP}/warehouse_fill",
                "-e", "WAREHOUSE_FILL_STARTING_OFFSETS=latest",
                "-e", f"CART_SESSIONS_TABLE=s3a://{PREFIX}/cart_sessions",
                "-e", f"CART_SESSIONS_CHECKPOINT=s3a://checkpoints/preuve-stock-alertes/{STAMP}/cart_sessions",
                "-e", "CART_SESSIONS_STARTING_OFFSETS=latest",
                "-e", f"LOW_STOCK_THRESHOLD={THRESHOLD}", "spark-alerts"])
    deadline = time.monotonic() + 180
    while quiet(["docker", "logs", JOB]).count("query started") < 2:
        if time.monotonic() > deadline or not running(JOB):
            raise SystemExit("le job d'alertes n'a pas démarré")
        time.sleep(2)
    run("api", ["docker", "run", "-d", "--name", API, *NETWORK, "-e", "MINIO_ENDPOINT=http://minio:9000", *API_ACCOUNT,
                "-e", "AQUASAVE_JWT_SECRET", "-e", f"ALERTS_TABLE=s3://{PREFIX}/alerts", "-e", f"ALERTS_STOCK_TABLE=s3://{TABLE}",
                "-e", f"PAYMENT_FAILURES_TABLE=s3://{PREFIX}/payment_failures",
                "-e", f"PAYMENT_PEAKS_TABLE=s3://{PREFIX}/payment_peaks",
                "-e", f"CART_SESSIONS_TABLE=s3://{PREFIX}/cart_sessions", "market-dashboard-api"])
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

    burst_from = len(batches())
    burst_start = time.monotonic()
    before_burst = sum(kafka_offsets().values())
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
                                               "-c", ORACLE, json.dumps(start), json.dumps(end), str(THRESHOLD)]))
    table = last_json(run("table-delta", ["docker", "run", "--rm", *NETWORK, *API_ACCOUNT, "market-dashboard-api",
                                          "python", "-c", TABLE_CHECK, f"s3://{TABLE}"]))
    quiet(["docker", "rm", "-f", JOB, API, POLLER])

    samples = [json.loads(line) for line in polls.read_text(encoding="utf-8").splitlines() if line]
    first_seen, served, shown = {}, {}, {}
    for s in samples:
        first_seen.setdefault(s["alert_id"], s["t"])
        served[s["alert_id"]] = s["value"]
        _, product, warehouse, minute = s["alert_id"].split(":", 3)
        shown.setdefault(f"{product}:{warehouse}", []).append((minute, s["t"]))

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

    ruptures = []
    for r in oracle["ruptures"]:
        if r["at_sent"] >= cutoff:
            continue
        # Annoncée : entre le passage sous le seuil et la rupture, l'API a affiché pour cette ligne une alerte nouvelle
        # ou plus basse. Une alerte restée affichée d'un épisode précédent ne compte pas.
        times = [t for minute, t in shown.get(r["line"], [])
                 if minute >= r["low_since_minute"] and r["low_since_sent"] <= t < r["at_sent"]]
        warned = min(times) if times else None
        ruptures.append({"ligne": r["line"], "avance_possible_s": round(r["at_sent"] - r["low_since_sent"], 2),
                         "annoncee": warned is not None,
                         "annoncee_avant_s": round(r["at_sent"] - warned, 2) if warned else None})
    sudden = [r for r in ruptures if r["avance_possible_s"] == 0]
    gradual = [r for r in ruptures if r["avance_possible_s"] > 0]
    ample = [r for r in ruptures if r["avance_possible_s"] >= TARGET_P95_S]
    warned_ahead = [r["annoncee_avant_s"] for r in ruptures if r["annoncee"]]
    before_rupture = {
        "ruptures": len(ruptures), "brutales": len(sudden), "progressives": len(gradual),
        "avec_au_moins_5_s": len(ample),
        "annoncees_pct": share(sum(r["annoncee"] for r in ruptures), len(ruptures)),
        "annoncees_progressives_pct": share(sum(r["annoncee"] for r in gradual), len(gradual)),
        "annoncees_au_moins_5_s_pct": share(sum(r["annoncee"] for r in ample), len(ample)),
        "avance_possible_mediane_s": round(statistics.median(r["avance_possible_s"] for r in gradual), 2) if gradual else None,
        "annoncee_avant_mediane_s": round(statistics.median(warned_ahead), 2) if warned_ahead else None,
    }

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
        ("alertes de la table = référence Kafka (valeur la plus basse par ligne et par minute), ni manquante ni en trop",
         found == expected),
        ("gravité critique si et seulement si le disponible le plus bas vaut 0",
         all((table["gravites"][k] == "critique") == (v == 0) for k, v in found.items())),
        ("l'API sert les mêmes alertes que la table", served == found),
        ("job tué pendant l'envoi puis relancé, retard rattrapé", killed and restarted and measure_caught_up),
        ("rafale entièrement rattrapée", burst_caught_up),
        ("contre-épreuve : référence au seuil 4 et référence « dernière valeur de la minute » différentes de la table",
         oracle["contre_seuil"] != found and oracle["contre_derniere_valeur"] != found),
        ("au moins une alerte critique et une rupture annoncée dans le scénario",
         0 in found.values() and bool(warned_ahead)),
    ]
    results = {
        "execution_utc": STAMP, "seuil": THRESHOLD, "mesure": MEASURE, "rafale": BURST, "doublons": DUPLICATES,
        "arret_apres_s": KILL_AFTER, "duree_panne_s": OUTAGE, "marge_avant_arret_s": MARGIN_S, "table": TABLE,
        "ecart_horloge_conteneurs_s": round(offset, 3), "arret_job_horloge_conteneurs": killed_at,
        "reference_kafka": {k: oracle[k] for k in ("messages_attendus", "messages_lus", "mouvements", "lignes")},
        "alertes_attendues": len(expected), "alertes_critiques": sum(v == 0 for v in expected.values()),
        "alertes_table": len(found), "lignes_table": table["lignes"], "version_table": table["version"],
        "lots_avec_donnees": len(worked), "delai_evenement_api": latency, "avant_la_rupture": before_rupture,
        "debit": throughput, "ruptures": ruptures,
        "verifications": [{"verification": c, "ok": ok} for c, ok in checks], "etapes": STEPS,
    }
    results["statut"] = "OK" if all(ok for _, ok in checks) else "ECHEC"
    (RUN / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    ev, kf, br = latency["depuis_evenement"], latency["depuis_envoi_kafka"], before_rupture
    lines = [
        "# Preuve de l'alerte « rupture proche »",
        "",
        f"Exécution UTC : {STAMP}. Statut : **{results['statut']}**.",
        "",
        f"Scénario : {MEASURE['count']} mouvements de stock à {MEASURE['rate']}/s sur {oracle['lignes']} lignes "
        f"produit/entrepôt, {int(DUPLICATES * 100)} % de doublons, seuil {THRESHOLD}. Le job est tué (`docker kill`) "
        f"{KILL_AFTER} s après le début de l'envoi, reste arrêté {OUTAGE} s, puis repart sur son checkpoint. Ensuite, une rafale de "
        f"{BURST['count']} mouvements envoyés sans limite mesure le débit. Pas d'événement en retard (voir l'en-tête du script).",
        "",
        "Référence indépendante : relecture de Kafka sur la plage exacte, doublons retirés, disponible le plus bas par "
        "ligne et par minute ; ruptures reconstituées ligne par ligne dans l'ordre des offsets.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        f"Alertes : {len(expected)} attendues dont {results['alertes_critiques']} critiques, {len(found)} dans la table "
        f"({table['lignes']} lignes ajoutées), {len(served)} servies par l'API.",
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
        "## Ruptures annoncées avant d'arriver (avant l'arrêt du job)",
        "",
        "Une rupture est annoncée quand, entre le passage de la ligne sous le seuil et l'envoi du mouvement qui la met "
        "à 0, l'API affiche pour cette ligne une alerte nouvelle ou plus basse. Une rupture brutale (vente qui vide la "
        "ligne d'un coup) ne laisse aucune avance possible.",
        "",
        "| Ruptures | Annoncées | Part |",
        "|---|---|---|",
        f"| toutes ({br['ruptures']}) | {sum(r['annoncee'] for r in ruptures)} | {br['annoncees_pct']} % |",
        f"| progressives, passées sous le seuil avant 0 ({br['progressives']}) | "
        f"{sum(r['annoncee'] for r in gradual)} | {br['annoncees_progressives_pct']} % |",
        f"| avec au moins {TARGET_P95_S} s d'avance possible ({br['avec_au_moins_5_s']}) | "
        f"{sum(r['annoncee'] for r in ample)} | {br['annoncees_au_moins_5_s_pct']} % |",
        f"| brutales ({br['brutales']}) | {sum(r['annoncee'] for r in sudden)} | sans avance possible |",
        "",
        f"Avance possible médiane (progressives) : {br['avance_possible_mediane_s']} s. Avance réelle médiane de "
        f"l'annonce : {br['annoncee_avant_mediane_s']} s.",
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
    print(f"rupture proche : {results['statut']} ({RUN.name})")
    return 0 if results["statut"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
