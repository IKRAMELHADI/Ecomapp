"""Alerte « pic de commandes » : trafic normal sans alerte, puis pic, arrêt brutal du job pendant le pic et reprise.

Lancer depuis la racine du dépôt : python data/validation/alerts/validate.py
Prérequis : Docker Desktop, et MINIO_ROOT_USER, MINIO_ROOT_PASSWORD, LAKE_*_SECRET, AQUASAVE_JWT_SECRET dans l'environnement ou dans .env.
"""
import base64
import hashlib
import hmac
import json
import os
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
RUN = OUT / f"run-{STAMP}"

JOB = "market-alerts-preuve"
PRODUCER = "market-producer-preuve"
API = "market-api-preuve"
API_URL = "http://127.0.0.1:8011/v1/dashboard/alerts"
TABLE = f"consumption/preuve-alertes/{STAMP}/alerts"
STOCK_TABLE = f"consumption/preuve-alertes/{STAMP}/alerts_stock"
WAREHOUSE_TABLE = f"consumption/preuve-alertes/{STAMP}/warehouse_fill"
# Jamais créées : l'API sert les alertes de paiement de ce run seulement, c'est-à-dire aucune.
PAYMENTS = f"consumption/preuve-alertes/{STAMP}"
THRESHOLD = 900
NORMAL = {"count": 900, "rate": 5, "seed": 41}
PEAK = {"count": 2250, "rate": 25, "seed": 42}
DUPLICATES = 0.05
KILL_AFTER, OUTAGE, CATCH_UP_TIMEOUT = 30, 10, 300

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

ORACLE = """
import json, sys
from collections import defaultdict
from datetime import datetime
from confluent_kafka import Consumer, TopicPartition
from events import check_event, from_bytes
start, end, threshold = json.loads(sys.argv[1]), json.loads(sys.argv[2]), int(sys.argv[3])
consumer = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "preuve-alertes", "enable.auto.commit": False})
consumer.assign([TopicPartition("orders.events", int(p), o) for p, o in start.items()])
todo = sum(end[p] - start[p] for p in start)
seen, minutes, read = set(), defaultdict(list), 0
while read < todo:
    msg = consumer.poll(10)
    if msg is None:
        break
    if msg.error() or msg.offset() >= end[str(msg.partition())]:
        continue
    read += 1
    event = from_bytes(msg.value())
    if check_event(event) or event["event_type"] != "order_created" or event["event_id"] in seen:
        continue
    seen.add(event["event_id"])
    moment = datetime.fromisoformat(event["event_time"].replace("Z", "+00:00"))
    minutes[moment.strftime("%Y-%m-%dT%H:%MZ")].append(moment)
consumer.close()
alerts = {}
for minute, moments in minutes.items():
    if len(moments) > threshold:
        moments.sort()
        alerts[minute] = {"value": len(moments), "seuil_franchi": moments[threshold].isoformat()}
print(json.dumps({"messages_attendus": todo, "messages_lus": read, "commandes": len(seen),
                  "par_minute": {m: len(v) for m, v in sorted(minutes.items())}, "alertes": alerts}))
"""

TABLE_CHECK = """
import json, os, sys
from deltalake import DeltaTable
opts = {"AWS_ENDPOINT_URL": "http://minio:9000", "AWS_ACCESS_KEY_ID": os.environ["MINIO_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SECRET_KEY"], "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true"}
dt = DeltaTable(sys.argv[1], storage_options=opts)
rows = dt.to_pyarrow_table().to_pylist()
print(json.dumps({"version": dt.version(), "alertes": [
    {"alert_id": r["alert_id"], "value": r["value"], "detected_at": r["detected_at"].isoformat()} for r in rows]}))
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


def kafka_offsets():
    out = quiet(["docker", "exec", "market-kafka", "/opt/kafka/bin/kafka-get-offsets.sh",
                 "--bootstrap-server", "localhost:9092", "--topic", "orders.events"])
    return {line.split(":")[1]: int(line.split(":")[2]) for line in out.split() if line.startswith("orders.events:")}


def job_position():
    # Le job fait aussi tourner la requête des alertes de stock : seules les lignes du pic comptent ici.
    lines = [line for line in quiet(["docker", "logs", JOB]).splitlines()
             if line.startswith("batch=") and line.endswith(" stream=alerts")]
    return int(dict(p.split("=", 1) for p in lines[-1].split())["offsets"]) if lines else 0


def running(name):
    return quiet(["docker", "inspect", "-f", "{{.State.Running}}", name]).strip() == "true"


def token():
    b64 = lambda raw: base64.urlsafe_b64encode(raw).rstrip(b"=")
    head = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    claims = {"iss": "aquasave-gateway", "aud": "aquasave-api", "sub": "preuve-alertes", "roles": ["analyst"],
              "iat": int(time.time()), "exp": int(time.time()) + 3600}
    body = b64(json.dumps(claims).encode())
    sig = b64(hmac.new(ENV["AQUASAVE_JWT_SECRET"].encode(), head + b"." + body, hashlib.sha256).digest())
    return (head + b"." + body + b"." + sig).decode()


def api_alerts(since):
    url = f"{API_URL}?since={since.strftime('%Y-%m-%dT%H:%M:%SZ')}&limit=500"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token()}"})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.loads(response.read())["alerts"]
    except OSError:
        return None


def produce(phase, params, detach=False):
    name = ["-d", "--name", PRODUCER] if detach else ["--rm"]
    args = [f"--{k}={v}" for k, v in params.items()] + [f"--duplicates={DUPLICATES}"]
    return run(f"producteur-{phase}", ["docker", "compose", "run", *name, "--no-deps", "spark-alerts", "python",
                                       "produce_orders.py", *args])


def main():
    missing = [k for k in ("MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD", "LAKE_API_SECRET", "AQUASAVE_JWT_SECRET") if not ENV.get(k)]
    if missing:
        raise SystemExit(f"variables absentes : {', '.join(missing)}")
    RUN.mkdir(parents=True, exist_ok=False)
    compose = ["docker", "compose"]
    quiet(["docker", "rm", "-f", JOB, PRODUCER, API])

    run("build", compose + ["build", "spark-alerts", "dashboard-api"])
    run("infra", compose + ["up", "-d", "kafka", "kafka-init", "minio", "minio-init"])
    run("init", ["docker", "wait", "market-kafka-init", "market-minio-init"])

    start = kafka_offsets()
    started = datetime.now(timezone.utc)
    run("job", compose + ["run", "-d", "--no-deps", "--name", JOB,
                          "-e", f"ALERTS_TABLE=s3a://{TABLE}", "-e", f"ALERTS_CHECKPOINT=s3a://checkpoints/preuve-alertes/{STAMP}",
                          "-e", f"ALERTS_STARTING_OFFSETS={json.dumps({'orders.events': start})}",
                          "-e", f"ORDER_PEAK_PER_MINUTE={THRESHOLD}",
                          # Les requêtes du stock, du remplissage et des paniers tournent aussi : on les isole des
                          # tables et checkpoints réels.
                          "-e", f"ALERTS_STOCK_TABLE=s3a://{STOCK_TABLE}",
                          "-e", f"ALERTS_STOCK_CHECKPOINT=s3a://checkpoints/preuve-alertes/{STAMP}-stock",
                          "-e", "ALERTS_STOCK_STARTING_OFFSETS=latest",
                          "-e", f"WAREHOUSE_FILL_TABLE=s3a://{WAREHOUSE_TABLE}",
                          "-e", f"WAREHOUSE_FILL_CHECKPOINT=s3a://checkpoints/preuve-alertes/{STAMP}-warehouse",
                          "-e", "WAREHOUSE_FILL_STARTING_OFFSETS=latest",
                          "-e", f"CART_SESSIONS_TABLE=s3a://consumption/preuve-alertes/{STAMP}/cart_sessions",
                          "-e", f"CART_SESSIONS_CHECKPOINT=s3a://checkpoints/preuve-alertes/{STAMP}-carts",
                          "-e", "CART_SESSIONS_STARTING_OFFSETS=latest", "spark-alerts"])
    deadline = time.monotonic() + 180
    while "query started" not in quiet(["docker", "logs", JOB]):
        if time.monotonic() > deadline or not running(JOB):
            raise SystemExit("le job d'alertes n'a pas démarré")
        time.sleep(2)
    run("api", ["docker", "run", "-d", "--name", API, "--network", "ecomapp_default", "-p", "127.0.0.1:8011:8000",
                "-e", "MINIO_ENDPOINT=http://minio:9000", *API_ACCOUNT, "-e", "AQUASAVE_JWT_SECRET",
                "-e", f"ALERTS_TABLE=s3://{TABLE}", "-e", f"PAYMENT_FAILURES_TABLE=s3://{PAYMENTS}/payment_failures",
                "-e", f"PAYMENT_PEAKS_TABLE=s3://{PAYMENTS}/payment_peaks",
                "-e", f"CART_SESSIONS_TABLE=s3://consumption/preuve-alertes/{STAMP}/cart_sessions",
                "market-dashboard-api"])

    produce("normal", NORMAL)
    after_normal = api_alerts(started) or []

    peak_started = time.monotonic()
    produce("pic", PEAK, detach=True)
    seen_at, killed, restarted = {}, False, False
    deadline = time.monotonic() + CATCH_UP_TIMEOUT + 120
    caught_up = 0
    while caught_up < 3 and time.monotonic() < deadline:
        elapsed = time.monotonic() - peak_started
        if not killed and elapsed >= KILL_AFTER:
            run("arret-brutal", ["docker", "kill", JOB])
            killed, killed_at = True, time.monotonic()
        if killed and not restarted and time.monotonic() - killed_at >= OUTAGE:
            run("relance", ["docker", "start", JOB])
            restarted = True
        for a in api_alerts(started) or []:
            seen_at.setdefault(a["alert_id"], datetime.now(timezone.utc))
        if restarted and not running(PRODUCER):
            caught_up = caught_up + 1 if job_position() >= sum(kafka_offsets().values()) else 0
        time.sleep(1)

    end = kafka_offsets()
    run("producteur-pic-logs", ["docker", "logs", PRODUCER])
    run("job-logs", ["docker", "logs", JOB])
    oracle = last_json(run("reference-kafka", compose + ["run", "--rm", "--no-deps", "spark-alerts", "python", "-c", ORACLE,
                                                          json.dumps(start), json.dumps(end), str(THRESHOLD)]))
    table = last_json(run("table-delta", ["docker", "run", "--rm", "--network", "ecomapp_default", *API_ACCOUNT,
                                          "market-dashboard-api", "python", "-c", TABLE_CHECK,
                                          f"s3://{TABLE}"]))
    served = api_alerts(started) or []

    expected = {f"pic_commandes:{m}": a["value"] for m, a in oracle["alertes"].items()}
    found = {a["alert_id"]: a["value"] for a in table["alertes"]}
    delays = []
    for minute, a in sorted(oracle["alertes"].items()):
        alert_id, crossed = f"pic_commandes:{minute}", datetime.fromisoformat(a["seuil_franchi"])
        row = next((r for r in table["alertes"] if r["alert_id"] == alert_id), None)
        detected = datetime.fromisoformat(row["detected_at"]).replace(tzinfo=timezone.utc) if row else None
        delays.append({"alerte": alert_id, "valeur": a["value"], "seuil_franchi": crossed.isoformat(),
                       "detection_s": round((detected - crossed).total_seconds(), 1) if detected else None,
                       "visible_api_s": round((seen_at[alert_id] - crossed).total_seconds(), 1) if alert_id in seen_at else None})
    normal_max = max((n for m, n in oracle["par_minute"].items() if f"pic_commandes:{m}" not in expected), default=0)

    checks = [
        ("messages relus dans Kafka = messages attendus", oracle["messages_lus"] == oracle["messages_attendus"]),
        ("aucune alerte pendant le trafic normal", after_normal == [] and normal_max <= THRESHOLD),
        ("au moins une minute au-delà du seuil pendant le pic", len(expected) >= 1),
        ("alertes de la table = minutes au-delà du seuil d'après Kafka, mêmes valeurs", found == expected),
        ("une seule alerte par minute", len(table["alertes"]) == len(found)),
        ("l'API sert les mêmes alertes que la table", {a["alert_id"]: a["value"] for a in served} == found),
        ("job tué pendant le pic puis relancé", killed and restarted),
        ("retard entièrement rattrapé", caught_up >= 3),
    ]
    results = {
        "execution_utc": STAMP, "seuil": THRESHOLD, "normal": NORMAL, "pic": PEAK, "doublons": DUPLICATES,
        "arret_apres_s": KILL_AFTER, "duree_panne_s": OUTAGE, "table": TABLE,
        "reference_kafka": {k: oracle[k] for k in ("messages_attendus", "messages_lus", "commandes")},
        "commandes_par_minute": oracle["par_minute"], "max_trafic_normal": normal_max,
        "alertes_attendues": expected, "alertes_table": found, "version_table": table["version"], "delais": delays,
        "verifications": [{"verification": c, "ok": ok} for c, ok in checks], "etapes": STEPS,
    }
    results["statut"] = "OK" if all(ok for _, ok in checks) else "ECHEC"
    (RUN / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = [
        "# Preuve des alertes : pic de commandes",
        "",
        f"Exécution UTC : {STAMP}. Statut : **{results['statut']}**.",
        "",
        f"Scénario : {NORMAL['count']} commandes à {NORMAL['rate']}/s (trafic normal), puis {PEAK['count']} à {PEAK['rate']}/s "
        f"(pic), {int(DUPLICATES * 100)} % de doublons. Seuil : {THRESHOLD} commandes par minute. Le job est tué "
        f"(`docker kill`) {KILL_AFTER} s après le début du pic, reste arrêté {OUTAGE} s, puis repart sur son checkpoint.",
        "",
        "Référence indépendante : relecture de Kafka, commandes distinctes par minute d'après leur heure d'événement.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        "| Minute | Commandes (Kafka) | Alerte |",
        "|---|---|---|",
        *[f"| {m} | {n} | {found.get('pic_commandes:' + m, '—')} |" for m, n in oracle["par_minute"].items()],
        "",
        "| Alerte | Seuil franchi (heure d'événement) | Détection par Spark | Visible dans l'API |",
        "|---|---|---|---|",
        *[f"| {d['alerte']} | {d['seuil_franchi']} | {d['detection_s']} s | {d['visible_api_s']} s |" for d in delays],
        "",
        "La détection se mesure avec les horloges des conteneurs (producteur et Spark). La visibilité dans l'API est "
        "mesurée depuis l'hôte, qui interroge l'API toutes les une à deux secondes.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    quiet(["docker", "rm", "-f", JOB, PRODUCER, API])
    print(f"alertes : {results['statut']} ({RUN.name})")
    return 0 if results["statut"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
