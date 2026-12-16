"""Panier abandonné (fenêtre de session de 30 min) : sessions closes, alertes et taux d'abandon du jour exacts malgré
doublons, retards et arrêt brutal ; fraîcheur avec des lots de 30 s puis de 15 s ; temps de réponse de l'API ; taille
des fichiers Delta.

Lancer depuis la racine du dépôt : python data/validation/cart-abandonment/validate.py
Prérequis : Docker Desktop, AQUASAVE_JWT_SECRET, LAKE_API_SECRET et LAKE_STREAMING_SECRET dans l'environnement ou dans .env,
Kafka (topics créés) et MinIO (comptes créés) démarrés : docker start market-kafka market-minio
Le compte root de MinIO n'est pas utilisé : job, API et relectures passent par lake-streaming et lake-api.
Temps accéléré (60 s simulées par seconde réelle) : l'écart de 30 min de l'énoncé tient en 30 s réelles. Possible
seulement parce que chaque phase a son checkpoint, donc son watermark ; vers le job réel, ce temps le pousserait dans le
futur (voir data/produce_web.py).
Stock n'est pas lancé : INVENTORY_URL pointe vers un port fermé, le résumé répond sans attendre son délai de 2 s.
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

JOB, PRODUCER, API, POLLER = "market-paniers-preuve", "market-producer-paniers-preuve", "market-api-paniers-preuve", \
    "market-sondeur-paniers"
NETWORK = ["--network", "ecomapp_default"]
PREFIX = f"consumption/preuve-paniers/{STAMP}"
CHECKPOINTS = f"checkpoints/preuve-paniers/{STAMP}"
GAP_MINUTES, WATERMARK_MINUTES = 30, 10
SESSIONS = {"count": 300, "rate": 2, "speed": 60, "abandon": 0.3, "duplicates": 0.05}
PHASES = [{"nom": "lot-30s", "lot_s": 30, "graine": 81, "arret": True},
          {"nom": "lot-15s", "lot_s": 15, "graine": 82, "arret": False}]
LATE = 10
KILL_AFTER, OUTAGE, CLOSE_TIMEOUT = 90, 10, 300
# Les mesures de fraîcheur écartent les sessions closes autour de l'arrêt du job, avec cette marge.
MARGIN_S = 5
POLL_EVERY, API_CALLS = 0.5, 300
FIELDS = ("end", "updates", "checked_out", "items_count", "cart_total_cents", "customer_id")
TARGET_FRESHNESS_S, TARGET_API_P95_MS = 60, 500

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())
SECRETS = [v for k, v in ENV.items() if v and (k == "AQUASAVE_JWT_SECRET" or k.startswith("LAKE_"))]
API_ACCOUNT = ["-e", "MINIO_ACCESS_KEY=lake-api", "-e", f"MINIO_SECRET_KEY={ENV.get('LAKE_API_SECRET', '')}"]
STREAMING_ACCOUNT = ["-e", "MINIO_ACCESS_KEY=lake-streaming",
                     "-e", f"MINIO_SECRET_KEY={ENV.get('LAKE_STREAMING_SECRET', '')}"]
STEPS = []

# Tourne dans le réseau Docker : même horloge que le producteur et Kafka. Écrit la durée de chaque appel, et les alertes
# de panier nouvelles.
SONDEUR = """
import json, os, sys, time
from datetime import datetime, timedelta, timezone
import httpx, jwt
url, every, out = sys.argv[1], float(sys.argv[2]), sys.argv[3]
claims = {"iss": "aquasave-gateway", "aud": "aquasave-api", "iat": datetime.now(timezone.utc),
          "sub": "sondeur", "roles": ["analyst"], "exp": datetime.now(timezone.utc) + timedelta(hours=2)}
headers = {"Authorization": "Bearer " + jwt.encode(claims, os.environ["AQUASAVE_JWT_SECRET"], algorithm="HS256")}
known = set()
with httpx.Client(timeout=5) as client, open(out, "a", encoding="utf-8") as f:
    while True:
        asked = time.time()
        try:
            alerts = client.get(url, headers=headers).json()["alerts"]
            seen = time.time()
            f.write(json.dumps({"appel_ms": round((seen - asked) * 1000, 1)}) + "\\n")
            for a in alerts:
                if a["type"] == "panier_abandonne" and a["alert_id"] not in known:
                    known.add(a["alert_id"])
                    f.write(json.dumps({"t": seen, "alert_id": a["alert_id"], "value": a["value"],
                                        "severity": a["severity"], "threshold": a["threshold"]}) + "\\n")
            f.flush()
        except (httpx.HTTPError, KeyError, ValueError):
            pass
        time.sleep(max(0.0, every - (time.time() - asked)))
"""

# /summary exige la table des KPI : une table vide, propre au run.
EMPTY_ORDERS = """
import os, sys
import pyarrow as pa
from deltalake import write_deltalake
opts = {"AWS_ENDPOINT_URL": "http://minio:9000", "AWS_ACCESS_KEY_ID": os.environ["MINIO_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SECRET_KEY"], "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true"}
ts = pa.timestamp("us", tz="UTC")
schema = pa.schema([("window_start", ts), ("window_end", ts), ("orders", pa.int64()), ("revenue_cents", pa.int64()),
                    ("updated_at", ts)])
write_deltalake(sys.argv[1], schema.empty_table(), storage_options=opts)
"""

# Retards envoyés après coup, une fois les sessions closes : une mise à jour des plus anciennes sessions abandonnées,
# datée une minute après leur dernier événement, des heures avant le watermark.
RETARDS = """
import json, sys
from datetime import datetime, timedelta
from events import make_event
from produce_orders import send
oracle, count = json.load(open(sys.argv[1], encoding="utf-8")), int(sys.argv[2])
when = lambda text: datetime.fromisoformat(text.replace("Z", "+00:00"))
old = sorted((s for s in oracle["closed"] if s["abandoned"]), key=lambda s: s["end"])[:count]
events = [make_event("cart_updated", s["session_id"],
                     {"session_id": s["session_id"], "customer_id": s["customer_id"], "items_count": s["items_count"] + 1,
                      "cart_total_cents": s["cart_total_cents"] + 990},
                     event_time=when(s["end"]) - timedelta(minutes=29)) for s in old]
errors, _ = send(events, "kafka:9092")
print(json.dumps({"retards": [e["event_id"] for e in events], "erreurs": errors}))
"""

# Référence indépendante du code Spark : relecture de Kafka dans l'ordre d'envoi, doublons exacts retirés, un
# événement plus vieux que le watermark (plus récent vu moins 10 min) écarté, puis des sessions coupées à chaque pause
# d'au moins l'écart. Une session close est une session dont la fin est passée sous le watermark final.
ORACLE = """
import json, sys
from datetime import datetime, timedelta, timezone
from confluent_kafka import Consumer, TopicPartition
from events import check_event, from_bytes
start, end = (json.loads(a) for a in sys.argv[1:3])
gap_minutes, wm_minutes = int(sys.argv[3]), int(sys.argv[4])
consumer = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "preuve-paniers", "enable.auto.commit": False})
consumer.assign([TopicPartition("web.events", int(p), o) for p, o in start.items()])
todo = sum(end[p] - start[p] for p in start)
records, read = [], 0
while read < todo:
    msg = consumer.poll(10)
    if msg is None:
        break
    if msg.error() or msg.offset() >= end[str(msg.partition())]:
        continue
    read += 1
    records.append((msg.timestamp()[1] / 1000, msg.partition(), msg.offset(), msg.value()))
consumer.close()
records.sort()
when = lambda text: datetime.fromisoformat(text.replace("Z", "+00:00"))
text = lambda t: t.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
wm = timedelta(minutes=wm_minutes)
carts, seen, late, newest, first_sent, rejected = [], set(), {}, None, {}, 0
for sent, _, _, value in records:
    event = from_bytes(value)
    if check_event(event):
        rejected += 1
        continue
    p = event["payload"]
    if event["event_type"] not in ("cart_updated", "checkout_started") or None in (
            p.get("session_id"), p.get("items_count"), p.get("cart_total_cents")):
        continue
    ts = when(event["event_time"])
    first_sent.setdefault(event["event_id"], sent)
    if newest is not None and ts < newest - wm:
        late[event["event_id"]] = event
        continue
    newest = ts if newest is None else max(newest, ts)
    if event["event_id"] in seen:
        continue
    seen.add(event["event_id"])
    carts.append({"id": event["event_id"], "type": event["event_type"], "ts": ts, "sent": first_sent[event["event_id"]],
                  **{k: p.get(k) for k in ("session_id", "customer_id", "items_count", "cart_total_cents")}})
final_wm = newest - wm


def sessions(events, gap, checkout=True):
    by_id = {}
    for e in events:
        by_id.setdefault(e["session_id"], []).append(e)
    found, started = {}, {}
    for sid, evs in by_id.items():
        evs.sort(key=lambda e: (e["ts"], e["id"]))
        groups = [[evs[0]]]
        for e in evs[1:]:
            if e["ts"] - groups[-1][-1]["ts"] >= gap:
                groups.append([])
            groups[-1].append(e)
        for g in groups:
            start_ts, end_ts = g[0]["ts"], g[-1]["ts"] + gap
            if end_ts >= final_wm:
                continue
            updates = sum(e["type"] == "cart_updated" for e in g)
            paid = checkout and any(e["type"] == "checkout_started" for e in g)
            last = max(g, key=lambda e: (e["ts"], e["id"]))
            abandoned = updates > 0 and not paid
            started[f"{sid}|{text(start_ts)}"] = min(e["sent"] for e in g)
            found[f"{sid}|{text(start_ts)}"] = {
                "end": text(end_ts), "updates": updates, "checked_out": paid, "items_count": last["items_count"],
                "cart_total_cents": last["cart_total_cents"], "customer_id": last["customer_id"],
                "alert_id": f"panier_abandonne:{sid}:{start_ts.strftime('%Y-%m-%dT%H:%MZ')}" if abandoned else None}
    return found, started


gap = timedelta(minutes=gap_minutes)
closed, started = sessions(carts, gap)
# Instant où chaque session peut se clore : premier événement de panier, dans l'ordre d'envoi, qui porte le watermark
# au-delà de sa fin.
order = sorted(carts, key=lambda e: e["sent"])
closing, newest_sent, i = {}, None, 0
for key in sorted(closed, key=lambda k: closed[k]["end"]):
    end_ts = when(closed[key]["end"])
    while i < len(order) and (newest_sent is None or newest_sent - wm <= end_ts):
        newest_sent = order[i]["ts"] if newest_sent is None else max(newest_sent, order[i]["ts"])
        last_sent = order[i]["sent"]
        i += 1
    closing[key] = last_sent
by_day = {}
for s in closed.values():
    d = by_day.setdefault(s["end"][:10], {"sessions": 0, "abandoned": 0})
    d["sessions"] += 1
    d["abandoned"] += s["alert_id"] is not None
for d in by_day.values():
    d["rate_pct"] = (2 * d["abandoned"] * 1000 + d["sessions"]) // (2 * d["sessions"]) / 10
starts = {}
for key in closed:
    starts.setdefault(key.split("|")[0], []).append(key)
print(json.dumps({
    "messages_attendus": todo, "messages_lus": read, "rejetes": rejected, "evenements_panier": len(carts),
    "retards": sorted(late), "sessions": closed, "par_jour": by_day, "cloture_envoi": closing,
    "debut_envoi": started, "sessions_reprises": sum(len(v) > 1 for v in starts.values()),
    "contre_ecart_20": sessions(carts, timedelta(minutes=20))[0],
    "contre_sans_caisse": {k: v["alert_id"] for k, v in sessions(carts, gap, checkout=False)[0].items()},
    "contre_retards_gardes": sessions(carts + [{"id": e["event_id"], "type": e["event_type"], "ts": when(e["event_time"]),
                                                "sent": 0, **{k: e["payload"].get(k) for k in
                                                             ("session_id", "customer_id", "items_count",
                                                              "cart_total_cents")}} for e in late.values()], gap)[0],
}))
"""

TABLE_CHECK = """
import json, os, sys
from deltalake import DeltaTable
opts = {"AWS_ENDPOINT_URL": "http://minio:9000", "AWS_ACCESS_KEY_ID": os.environ["MINIO_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SECRET_KEY"], "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true"}
dt = DeltaTable(sys.argv[1], storage_options=opts)
rows = dt.to_pyarrow_table().to_pylist()
text = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"
sessions = {}
for r in rows:
    sessions[f"{r['session_id']}|{text(r['window_start'])}"] = {
        "end": text(r["window_end"]), "updates": r["updates"], "checked_out": r["checked_out"],
        "items_count": r["items_count"], "cart_total_cents": r["cart_total_cents"], "customer_id": r["customer_id"],
        "alert_id": r["alert_id"]}
sizes = dt.get_add_actions(flatten=True).column("size_bytes").to_pylist()
print(json.dumps({
    "version": dt.version(), "lignes": len(rows), "sessions": sessions,
    "alertes": {r["alert_id"]: r["cart_total_cents"] for r in rows if r["alert_id"]},
    "gravites": sorted({str(r["severity"]) for r in rows if r["alert_id"]}),
    "sans_alerte_gravite": sorted({str(r["severity"]) for r in rows if not r["alert_id"]}),
    "fichiers": len(sizes), "taille_moyenne_octets": round(sum(sizes) / len(sizes)) if sizes else None,
}))
"""

# Temps de réponse de l'API, depuis le réseau Docker, appels l'un après l'autre après un appel de chauffe.
APPELS = """
import json, os, sys, time
from datetime import datetime, timedelta, timezone
import httpx, jwt
base, day, since, count = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
claims = {"iss": "aquasave-gateway", "aud": "aquasave-api", "iat": datetime.now(timezone.utc),
          "sub": "mesure", "roles": ["analyst"], "exp": datetime.now(timezone.utc) + timedelta(hours=1)}
headers = {"Authorization": "Bearer " + jwt.encode(claims, os.environ["AQUASAVE_JWT_SECRET"], algorithm="HS256")}
out = {}
with httpx.Client(timeout=10) as client:
    for name, url in (("summary", f"{base}/v1/dashboard/summary?date={day}"),
                      ("alerts", f"{base}/v1/dashboard/alerts?since={since}&limit=500")):
        first = client.get(url, headers=headers)
        out[f"{name}_reponse"] = first.json()
        times, codes = [], set()
        for _ in range(count):
            asked = time.perf_counter()
            codes.add(client.get(url, headers=headers).status_code)
            times.append(round((time.perf_counter() - asked) * 1000, 1))
        out[name] = {"ms": times, "codes": sorted(codes)}
print(json.dumps(out))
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
                 "--bootstrap-server", "localhost:9092", "--topic", "web.events"])
    return {line.split(":")[1]: int(line.split(":")[2]) for line in out.split() if line.startswith("web.events:")}


def batches(logs=None):
    found = []
    for line in (logs if logs is not None else quiet(["docker", "logs", JOB])).splitlines():
        if line.startswith("batch=") and line.rstrip().endswith(" stream=cart_sessions"):
            fields = dict(p.split("=", 1) for p in line.split() if "=" in p)
            found.append({"batch": int(fields["batch"]), "input_rows": int(fields["input_rows"]),
                          "duration_ms": int(fields["duration_ms"]), "offsets": int(fields["offsets"]),
                          "dropped_late": int(fields["dropped_late"])})
    return found


def clock_offset():
    # Horloge des conteneurs moins celle de l'hôte : l'arrêt du job est daté sur l'hôte, les envois dans Docker.
    before = time.time()
    inside = float(quiet(["docker", "exec", POLLER, "python", "-c", "import time; print(time.time())"]))
    return inside - (before + time.time()) / 2


def table(prefix, key=None):
    cmd = ["docker", "run", "--rm", *NETWORK, *API_ACCOUNT, "market-dashboard-api", "python", "-c", TABLE_CHECK,
           f"s3://{prefix}/cart_sessions"]
    return last_json(run(key, cmd) if key else quiet(cmd))


def percentile(values, q):
    ordered = sorted(values)
    return ordered[max(0, round(q * len(ordered)) - 1)]


def stats(values, ndigits=2):
    if not values:
        return {"n": 0, "p50": None, "p95": None, "max": None}
    return {"n": len(values), "p50": round(statistics.median(values), ndigits),
            "p95": round(percentile(values, 0.95), ndigits), "max": round(max(values), ndigits)}


def phase(spec):
    tag = spec["nom"]
    prefix, checkpoints = f"{PREFIX}/{tag}", f"{CHECKPOINTS}/{tag}"
    quiet(["docker", "rm", "-f", JOB, PRODUCER, API, POLLER])
    run(f"table-kpi-{tag}", ["docker", "run", "--rm", *NETWORK, *STREAMING_ACCOUNT, "market-dashboard-api",
                             "python", "-c", EMPTY_ORDERS, f"s3://{prefix}/orders_per_minute"])
    start = kafka_offsets()
    started = datetime.now(timezone.utc)
    # Les quatre requêtes du job écrivent dans des tables et des checkpoints de preuve, jamais dans les réels.
    run(f"job-{tag}", ["docker", "compose", "run", "-d", "--no-deps", "--name", JOB,
                       "-e", f"ALERTS_TABLE=s3a://{prefix}/alerts",
                       "-e", f"ALERTS_CHECKPOINT=s3a://{checkpoints}/alerts",
                       "-e", "ALERTS_STARTING_OFFSETS=latest",
                       "-e", f"ALERTS_STOCK_TABLE=s3a://{prefix}/alerts_stock",
                       "-e", f"ALERTS_STOCK_CHECKPOINT=s3a://{checkpoints}/alerts_stock",
                       "-e", "ALERTS_STOCK_STARTING_OFFSETS=latest",
                       "-e", f"WAREHOUSE_FILL_TABLE=s3a://{prefix}/warehouse_fill",
                       "-e", f"WAREHOUSE_FILL_CHECKPOINT=s3a://{checkpoints}/warehouse_fill",
                       "-e", "WAREHOUSE_FILL_STARTING_OFFSETS=latest",
                       "-e", f"CART_SESSIONS_TABLE=s3a://{prefix}/cart_sessions",
                       "-e", f"CART_SESSIONS_CHECKPOINT=s3a://{checkpoints}/cart_sessions",
                       "-e", f"CART_SESSIONS_STARTING_OFFSETS={json.dumps({'web.events': start})}",
                       "-e", f"CART_TRIGGER_SECONDS={spec['lot_s']}", "spark-alerts"])
    deadline = time.monotonic() + 180
    while quiet(["docker", "logs", JOB]).count("query started") < 4:
        if time.monotonic() > deadline or not running(JOB):
            raise SystemExit(f"le job d'alertes n'a pas démarré ({tag})")
        time.sleep(2)
    # Les tables de paiement n'existent pas sous ce préfixe : sources « indisponible ».
    run(f"api-{tag}", ["docker", "run", "-d", "--name", API, *NETWORK, "-e", "MINIO_ENDPOINT=http://minio:9000",
                       *API_ACCOUNT, "-e", "AQUASAVE_JWT_SECRET", "-e", "INVENTORY_URL=http://127.0.0.1:9",
                       "-e", f"ORDERS_PER_MINUTE_TABLE=s3://{prefix}/orders_per_minute",
                       "-e", f"ALERTS_TABLE=s3://{prefix}/alerts", "-e", f"ALERTS_STOCK_TABLE=s3://{prefix}/alerts_stock",
                       "-e", f"WAREHOUSE_FILL_TABLE=s3://{prefix}/warehouse_fill",
                       "-e", f"PAYMENT_FAILURES_TABLE=s3://{prefix}/payment_failures",
                       "-e", f"PAYMENT_PEAKS_TABLE=s3://{prefix}/payment_peaks",
                       "-e", f"CART_SESSIONS_TABLE=s3://{prefix}/cart_sessions", "market-dashboard-api"])
    polls = RUN / f"sondes-{tag}.jsonl"
    polls.touch()
    since = (started - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:00Z")
    run(f"sondeur-{tag}", ["docker", "run", "-d", "--name", POLLER, *NETWORK, "-e", "AQUASAVE_JWT_SECRET", "-v", f"{RUN}:/out",
                           "market-dashboard-api", "python", "-c", SONDEUR,
                           f"http://{API}:8000/v1/dashboard/alerts?since={since}&limit=500", str(POLL_EVERY),
                           f"/out/{polls.name}"])
    time.sleep(5)
    offset = clock_offset()

    oracle_file = f"producteur-{tag}.json"
    args = [f"--{k}={v}" for k, v in SESSIONS.items()] + [f"--seed={spec['graine']}", "--late=0",
                                                          f"--oracle=/out/{oracle_file}"]
    send_started = time.monotonic()
    run(f"producteur-{tag}", ["docker", "compose", "run", "-d", "--name", PRODUCER, "--no-deps", "-v", f"{RUN}:/out",
                              "spark-alerts", "python", "produce_web.py", *args])
    killed_at = restarted_at = recovered_at = backlog = None

    def recovered():
        done = batches()
        return backlog is not None and bool(done) and done[-1]["offsets"] >= backlog

    while running(PRODUCER) or (spec["arret"] and restarted_at is None):
        elapsed = time.monotonic() - send_started
        if spec["arret"] and killed_at is None and elapsed >= KILL_AFTER:
            run(f"arret-brutal-{tag}", ["docker", "kill", JOB])
            killed_at, killed_mono = time.time() + offset, time.monotonic()
        if killed_at is not None and restarted_at is None and time.monotonic() - killed_mono >= OUTAGE:
            backlog = sum(kafka_offsets().values())
            run(f"relance-{tag}", ["docker", "start", JOB])
            restarted_at = time.time() + offset
        if restarted_at is not None and recovered_at is None and recovered():
            recovered_at = time.time() + offset
        if elapsed > CLOSE_TIMEOUT * 3:
            raise SystemExit(f"envoi trop long ({tag})")
        time.sleep(0.5)
    send_s = time.monotonic() - send_started
    run(f"producteur-{tag}-logs", ["docker", "logs", PRODUCER])
    quiet(["docker", "rm", "-f", PRODUCER])
    expected = json.loads((RUN / oracle_file).read_text(encoding="utf-8"))

    # Toutes les sessions closes servies, puis les retards envoyés après coup.
    deadline = time.monotonic() + CLOSE_TIMEOUT
    while table(prefix)["lignes"] < expected["sessions"] and time.monotonic() < deadline:
        if restarted_at is not None and recovered_at is None and recovered():
            recovered_at = time.time() + offset
        time.sleep(5)
    late_sent = last_json(run(f"retards-{tag}", ["docker", "compose", "run", "--rm", "--no-deps", "-v", f"{RUN}:/out",
                                                 "spark-alerts", "python", "-c", RETARDS, f"/out/{oracle_file}",
                                                 str(LATE)]))
    deadline = time.monotonic() + CLOSE_TIMEOUT
    while sum(b["dropped_late"] for b in batches()) < LATE and time.monotonic() < deadline:
        time.sleep(5)
    # Un lot de plus : un retard gardé à tort aurait eu le temps de changer la table.
    time.sleep(spec["lot_s"] + 5)

    end = kafka_offsets()
    sessions_day = max(expected["by_day"], key=lambda d: expected["by_day"][d]["sessions"])
    calls = last_json(run(f"appels-api-{tag}", ["docker", "run", "--rm", *NETWORK, "-e", "AQUASAVE_JWT_SECRET",
                                                "market-dashboard-api", "python", "-c", APPELS, f"http://{API}:8000",
                                                sessions_day, since, str(API_CALLS)]))
    summaries = {}
    for day in expected["by_day"]:
        body = last_json(run(f"resume-{tag}-{day}", ["docker", "run", "--rm", *NETWORK, "-e", "AQUASAVE_JWT_SECRET",
                                                     "market-dashboard-api", "python", "-c", APPELS,
                                                     f"http://{API}:8000", day, since, "0"]))["summary_reponse"]
        summaries[day] = {"abandoned": body["abandoned_carts"], "rate_pct": body["cart_abandonment_rate_pct"],
                          "source": body["sources"]["paniers"]["status"]}
    time.sleep(2)
    run(f"arret-sondeur-{tag}", ["docker", "stop", POLLER])
    job_logs = run(f"job-logs-{tag}", ["docker", "logs", JOB])
    oracle = last_json(run(f"reference-kafka-{tag}", ["docker", "compose", "run", "--rm", "--no-deps", "spark-alerts",
                                                      "python", "-c", ORACLE, json.dumps(start), json.dumps(end),
                                                      str(GAP_MINUTES), str(WATERMARK_MINUTES)]))
    final = table(prefix, f"table-delta-{tag}")
    quiet(["docker", "rm", "-f", JOB, API, POLLER])
    return analyse(spec, oracle, final, expected, late_sent, summaries, calls, polls, job_logs, killed_at, restarted_at,
                   recovered_at, send_s, prefix)


def analyse(spec, oracle, final, expected, late_sent, summaries, calls, polls, job_logs, killed_at, restarted_at,
            recovered_at, send_s, prefix):
    lines = [json.loads(line) for line in polls.read_text(encoding="utf-8").splitlines() if line]
    first_seen = {}
    for s in lines:
        if "alert_id" in s:
            first_seen.setdefault(s["alert_id"], s["t"])
    served = {s["alert_id"]: s["value"] for s in lines if "alert_id" in s}

    # Fraîcheur : de l'envoi de l'événement qui permet de clore une session abandonnée à son alerte dans l'API.
    freshness, unseen = [], 0
    for key, s in oracle["sessions"].items():
        if not s["alert_id"]:
            continue
        closing = oracle["cloture_envoi"][key]
        if killed_at is not None and killed_at - MARGIN_S <= closing and (
                recovered_at is None or closing < recovered_at + MARGIN_S):
            continue
        if s["alert_id"] not in first_seen:
            unseen += 1
            continue
        freshness.append(first_seen[s["alert_id"]] - closing)
    # Sessions ouvertes quand le job est tué : leur état a dû être relu sur le checkpoint.
    open_at_kill = 0 if killed_at is None else sum(
        1 for key in oracle["sessions"] if oracle["debut_envoi"][key] < killed_at < oracle["cloture_envoi"][key])

    worked = [b for b in batches(job_logs) if b["input_rows"]]
    dropped = sum(b["dropped_late"] for b in batches(job_logs))
    by_day = {d: {"abandoned": v["abandoned"], "rate_pct": v["rate_pct"], "source": "ok"}
              for d, v in oracle["par_jour"].items()}
    table_alerts = {v["alert_id"]: v["cart_total_cents"] for v in final["sessions"].values() if v["alert_id"]}
    producer = {f"{s['session_id']}|{s['start']}": s for s in expected["closed"]}
    paid = sum(1 for v in oracle["sessions"].values() if v["checked_out"])
    return {
        "nom": spec["nom"], "lot_s": spec["lot_s"], "graine": spec["graine"], "prefixe": prefix,
        "envoi_s": round(send_s, 1),
        "reference": {"messages_attendus": oracle["messages_attendus"], "messages_lus": oracle["messages_lus"],
                      "evenements_panier": oracle["evenements_panier"], "sessions": len(oracle["sessions"]),
                      "abandonnees": len(table_alerts), "payees": paid,
                      "sessions_reprises": oracle["sessions_reprises"], "retards": len(oracle["retards"])},
        "lignes_table": final["lignes"], "par_jour": by_day, "resume_api": summaries,
        "retards_ecartes_job": dropped, "retards_envoyes": len(late_sent["retards"]),
        "fraicheur_s": stats(freshness), "jamais_vues": unseen, "sessions_ouvertes_a_l_arret": open_at_kill,
        "appels_api_ms": {"summary": stats(calls["summary"]["ms"], 1), "alerts": stats(calls["alerts"]["ms"], 1),
                          "codes": sorted(set(calls["summary"]["codes"] + calls["alerts"]["codes"]))},
        "sondeur_ms": stats([s["appel_ms"] for s in lines if "appel_ms" in s], 1),
        "lots_avec_donnees": len(worked), "duree_lots_ms": stats([b["duration_ms"] for b in worked], 0),
        "fichiers_delta": final["fichiers"], "taille_moyenne_fichier_octets": final["taille_moyenne_octets"],
        "reprise": None if killed_at is None else {
            "rattrapage_apres_relance_s": round(recovered_at - restarted_at, 1) if recovered_at else None,
            "interruption_s": round(recovered_at - killed_at, 1) if recovered_at else None},
        "ok": {
            "kafka": oracle["messages_lus"] == oracle["messages_attendus"] and oracle["rejetes"] == 0,
            "sessions": final["sessions"] == oracle["sessions"] and final["lignes"] == len(oracle["sessions"]),
            "producteur": set(producer) == set(oracle["sessions"]) and all(
                tuple(producer[k][f] for f in FIELDS) == tuple(v[f] for f in FIELDS) for k, v in oracle["sessions"].items()),
            "alertes": final["gravites"] == ["attention"] and final["sans_alerte_gravite"] == ["None"]
                       and table_alerts == {v["alert_id"]: v["cart_total_cents"] for v in oracle["sessions"].values()
                                            if v["alert_id"]},
            "api_alertes": served == table_alerts,
            "resume": summaries == by_day,
            "retards": sorted(oracle["retards"]) == sorted(late_sent["retards"]) and dropped == LATE,
            "api_temps": max(stats(calls[n]["ms"], 1)["p95"] for n in ("summary", "alerts")) < TARGET_API_P95_MS
                         and calls["summary"]["codes"] == [200] and calls["alerts"]["codes"] == [200],
            "reprise": killed_at is None or (restarted_at is not None and recovered_at is not None),
            "contre_epreuves": oracle["contre_ecart_20"] != final["sessions"]
                               and oracle["contre_sans_caisse"] != {k: v["alert_id"] for k, v in final["sessions"].items()}
                               and oracle["contre_retards_gardes"] != final["sessions"],
            "scenario": paid > 0 and len(table_alerts) > 0 and oracle["sessions_reprises"] > 0
                        and (killed_at is None or open_at_kill > 0),
        },
    }


def verdict(stat, target):
    return "atteinte" if stat is not None and stat < target else "non atteinte"


def main():
    missing = [k for k in ("AQUASAVE_JWT_SECRET", "LAKE_API_SECRET", "LAKE_STREAMING_SECRET") if not ENV.get(k)]
    if missing:
        raise SystemExit(f"variables absentes : {', '.join(missing)}")
    for name in ("market-kafka", "market-minio"):
        if not running(name):
            raise SystemExit(f"{name} n'est pas démarré : docker start market-kafka market-minio")
    RUN.mkdir(parents=True, exist_ok=False)
    run("build", ["docker", "compose", "build", "spark-alerts", "dashboard-api"])
    phases = [phase(spec) for spec in PHASES]

    checks = []
    for p in phases:
        n = p["nom"]
        checks += [
            (f"{n} : messages relus dans Kafka = messages attendus, aucun rejet", p["ok"]["kafka"]),
            (f"{n} : sessions closes de la table = référence (fin, mises à jour, caisse, dernier panier), une ligne par "
             "session", p["ok"]["sessions"]),
            (f"{n} : référence = sessions attendues par le producteur", p["ok"]["producteur"]),
            (f"{n} : alertes = sessions abandonnées de la référence (valeur), gravité attention", p["ok"]["alertes"]),
            (f"{n} : l'API sert les mêmes alertes que la table", p["ok"]["api_alertes"]),
            (f"{n} : paniers abandonnés et taux du jour de /summary = référence, jour par jour", p["ok"]["resume"]),
            (f"{n} : {LATE} retards envoyés après coup écartés et comptés par le job, sessions inchangées",
             p["ok"]["retards"]),
            (f"{n} : /summary et /alerts p95 < {TARGET_API_P95_MS} ms sur {API_CALLS} appels chacun, tous en 200",
             p["ok"]["api_temps"]),
            (f"{n} : contre-épreuves, références à 20 min d'écart, sans passage en caisse et avec les retards gardés "
             "différentes de la table", p["ok"]["contre_epreuves"]),
            (f"{n} : scénario avec des sessions payées, abandonnées et reprises après une pause"
             + (", et des sessions ouvertes à l'arrêt" if p["reprise"] else ""), p["ok"]["scenario"]),
        ]
        if p["reprise"]:
            checks.append((f"{n} : job tué pendant l'envoi puis relancé, retard rattrapé", p["ok"]["reprise"]))
    results = {
        "execution_utc": STAMP, "ecart_min": GAP_MINUTES, "watermark_min": WATERMARK_MINUTES, "sessions": SESSIONS,
        "retards": LATE, "arret_apres_s": KILL_AFTER, "duree_panne_s": OUTAGE, "sondeur_s": POLL_EVERY,
        "phases": phases, "verifications": [{"verification": c, "ok": ok} for c, ok in checks], "etapes": STEPS,
    }
    results["statut"] = "OK" if all(ok for _, ok in checks) else "ECHEC"
    (RUN / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    write_report(results, checks)
    for c, ok in checks:
        print(f"{'OK' if ok else 'ECHEC'} {c}", flush=True)
    print(f"panier abandonné : {results['statut']} ({RUN.name})")
    return 0 if results["statut"] == "OK" else 1


def write_report(r, checks):
    a, b = r["phases"]
    rec = a["reprise"]
    rows = [f"| {p['lot_s']} s | {p['fraicheur_s']['n']} | {p['fraicheur_s']['p50']} s | {p['fraicheur_s']['p95']} s | "
            f"{p['fraicheur_s']['max']} s | {p['duree_lots_ms']['p50']} ms | "
            f"{verdict(p['fraicheur_s']['p95'], TARGET_FRESHNESS_S)} |" for p in (a, b)]
    api = [f"| {p['lot_s']} s | {p['appels_api_ms']['summary']['p50']} ms | {p['appels_api_ms']['summary']['p95']} ms | "
           f"{p['appels_api_ms']['alerts']['p50']} ms | {p['appels_api_ms']['alerts']['p95']} ms | "
           f"{p['fichiers_delta']} | {p['taille_moyenne_fichier_octets']} octets |" for p in (a, b)]
    lines = [
        "# Preuve de l'alerte « panier abandonné » et du taux d'abandon du jour",
        "",
        f"Exécution UTC : {r['execution_utc']}. Statut : **{r['statut']}**.",
        "",
        f"Scénario, deux fois : {SESSIONS['count']} sessions de navigation à {SESSIONS['rate']}/s, en temps accéléré "
        f"({SESSIONS['speed']} s simulées par seconde réelle), {int(SESSIONS['abandon'] * 100)} % de paniers abandonnés, "
        f"{int(SESSIONS['duplicates'] * 100)} % de doublons, et 10 % de sessions reprises après plus de {GAP_MINUTES} min. "
        f"Une fois les sessions closes, {LATE} mises à jour de sessions déjà closes sont envoyées, datées des heures "
        f"avant le watermark. Phase 1 : lots de {a['lot_s']} s ; le job est tué (`docker kill`) {KILL_AFTER} s après le "
        f"début de l'envoi, reste arrêté {OUTAGE} s et repart sur son checkpoint. Phase 2 : lots de {b['lot_s']} s. "
        "Chaque phase a ses tables, ses checkpoints et son API.",
        "",
        "Référence indépendante : relecture de Kafka dans l'ordre d'envoi, doublons exacts retirés, événements plus "
        f"vieux que le watermark ({WATERMARK_MINUTES} min) écartés, sessions coupées à chaque pause d'au moins "
        f"{GAP_MINUTES} min ; sessions closes, alertes et taux par jour de clôture.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        "| Phase | Sessions closes | Abandonnées | Payées | Reprises | Retards écartés | Jour : abandons, taux |",
        "|---|---|---|---|---|---|---|",
        *[f"| {p['lot_s']} s | {p['reference']['sessions']} | {p['reference']['abandonnees']} | "
          f"{p['reference']['payees']} | {p['reference']['sessions_reprises']} | {p['retards_ecartes_job']} | "
          + " ; ".join(f"{d} : {v['abandoned']}, {v['rate_pct']} %" for d, v in sorted(p["par_jour"].items())) + " |"
          for p in (a, b)],
        "",
        f"## Fraîcheur, avant et après (cible < {TARGET_FRESHNESS_S} s)",
        "",
        "De l'envoi de l'événement qui permet de clore une session abandonnée (le premier qui porte le watermark au-delà "
        "de sa fin) à son alerte dans l'API ; hors arrêt du job ; sondeur toutes les 0,5 s depuis le réseau Docker.",
        "",
        "| Lot | Sessions | p50 | p95 | max | Durée médiane d'un lot | Cible |",
        "|---|---|---|---|---|---|---|",
        *rows,
        "",
        f"## API et fichiers Delta (cible p95 < {TARGET_API_P95_MS} ms)",
        "",
        f"{API_CALLS} appels de chaque route, l'un après l'autre, à la fin de chaque phase.",
        "",
        "| Lot | /summary p50 | /summary p95 | /alerts p50 | /alerts p95 | Fichiers de cart_sessions | Taille moyenne |",
        "|---|---|---|---|---|---|---|",
        *api,
        "",
        "## Reprise après l'arrêt brutal",
        "",
        f"{a['sessions_ouvertes_a_l_arret']} sessions ouvertes à l'arrêt, closes ensuite à l'identique de la référence. "
        f"Retard rattrapé {rec['rattrapage_apres_relance_s']} s après la relance, soit {rec['interruption_s']} s après "
        "l'arrêt.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
