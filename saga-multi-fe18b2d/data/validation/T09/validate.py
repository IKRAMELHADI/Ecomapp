"""T09 : arrêt brutal du job Spark pendant l'envoi de commandes, reprise sur checkpoint, contrôle des pertes et doublons.

Lancer depuis la racine du dépôt : python data/validation/T09/validate.py
Prérequis : Docker Desktop. Python standard uniquement côté hôte.
"""
import json
import os
import secrets
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
RUN = OUT / f"run-{STAMP}"
RUN.mkdir(parents=True, exist_ok=False)

JOB = "market-spark-t09"
PRODUCER = "market-producer-t09"
TABLE = f"s3a://consumption/t09/{STAMP}/orders_per_minute"
CHECKPOINT = f"s3a://checkpoints/t09/{STAMP}"
ORDERS, RATE, DUPLICATES, REPLAYS, SEED = 3000, 25, 0.1, 0.05, 9
KILL_AFTER, OUTAGE, CATCH_UP_TIMEOUT = 30, 20, 300

ENV = dict(os.environ)
GENERATED = {}
if "MINIO_ROOT_PASSWORD" not in ENV and not (ROOT / ".env").exists():
    accounts = ["INGEST", "STAGING", "CURATED", "STREAMING", "API", "EXPORTER", "MAINTENANCE", "ANALYST"]
    GENERATED = {k: secrets.token_urlsafe(24) for k in ["MINIO_ROOT_PASSWORD", *(f"LAKE_{a}_SECRET" for a in accounts)]}
    ENV.update(MINIO_ROOT_USER="market_admin", **GENERATED)

STEPS = []

ORACLE = """
import json, sys
from confluent_kafka import Consumer, TopicPartition
from events import check_event, from_bytes
start, end = json.loads(sys.argv[1]), json.loads(sys.argv[2])
consumer = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "t09-oracle", "enable.auto.commit": False})
consumer.assign([TopicPartition("orders.events", int(p), o) for p, o in start.items()])
todo = sum(end[p] - start[p] for p in start)
orders, created, failed, read, invalid = {}, set(), set(), 0, 0
while read < todo:
    msg = consumer.poll(10)
    if msg is None:
        break
    if msg.error() or msg.offset() >= end[str(msg.partition())]:
        continue
    read += 1
    event = from_bytes(msg.value())
    if check_event(event):
        invalid += 1
        continue
    order_id = event["payload"]["order_id"]
    if event["event_type"] == "order_created":
        created.add(order_id)
    elif event["event_type"] == "order_failed":
        failed.add(order_id)
    elif event["event_type"] == "order_confirmed" and event["payload"].get("currency") == "EUR":
        orders[order_id] = event["payload"]["total_cents"]
consumer.close()
print(json.dumps({"messages_attendus": todo, "messages_lus": read, "invalides": invalid, "creees": len(created),
                  "refusees": len(failed), "commandes": len(orders), "ca_cents": sum(orders.values())}))
"""

TABLE_CHECK = """
import json, sys
from pyspark.sql import functions as F
from spark import spark_session
from stream_orders import current_windows
spark = spark_session("t09-lecture")
spark.sparkContext.setLogLevel("ERROR")
path = sys.argv[1]
totals = current_windows(spark.read.format("delta").load(path)).agg(
    F.sum("orders").alias("orders"), F.sum("revenue_cents").alias("revenue"), F.count("*").alias("windows")).first()
log = spark.read.json(path + "/_delta_log/*.json")
versions = [r.version for r in log.where("txn is not null").select("txn.version").collect()] if "txn" in log.columns else []
print(json.dumps({"commandes": totals.orders, "ca_cents": totals.revenue, "fenetres": totals.windows,
                  "lots_ecrits": len(versions), "lots_distincts": len(set(versions))}))
"""


def redact(text):
    for secret in GENERATED.values():
        text = text.replace(secret, "<secret masqué>")
    return text


def run(key, cmd, check=True):
    p = subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out, err = redact(p.stdout), redact(p.stderr)
    shown = " ".join(c if len(c) < 200 else "<script python>" for c in cmd)
    (RUN / f"{len(STEPS) + 1:02d}-{key}.log").write_text(
        f"Commande : {shown}\nCode : {p.returncode}\nSTDOUT :\n{out}\nSTDERR :\n{err}", encoding="utf-8"
    )
    STEPS.append({"etape": key, "code": p.returncode})
    print(f"{key} : code {p.returncode}", flush=True)
    if check and p.returncode != 0:
        raise SystemExit(f"{key} en échec, voir {RUN / f'{len(STEPS):02d}-{key}.log'}")
    return out


def quiet(cmd):
    return subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def last_json(text):
    return json.loads([line for line in text.splitlines() if line.startswith("{")][-1])


def kafka_offsets():
    out = quiet(["docker", "exec", "market-kafka", "/opt/kafka/bin/kafka-get-offsets.sh",
                 "--bootstrap-server", "localhost:9092", "--topic", "orders.events"])
    return {line.split(":")[1]: int(line.split(":")[2]) for line in out.split() if line.startswith("orders.events:")}


def docker_time(value):
    return datetime.fromisoformat(value[:26].rstrip("Z") + "+00:00")


def batches():
    rows = []
    for line in quiet(["docker", "logs", "--timestamps", JOB]).splitlines():
        ts, _, text = line.partition(" ")
        if text.startswith("batch="):
            fields = dict(part.split("=", 1) for part in text.split())
            rows.append({"ts": docker_time(ts), **{k: fields[k] for k in ("batch", "input_rows", "offsets", "duration_ms")}})
    return rows


def running(name):
    return quiet(["docker", "inspect", "-f", "{{.State.Running}}", name]).strip() == "true"


def sample(phase, start_total, t0, lag_rows):
    done = batches()
    processed = int(done[-1]["offsets"]) if done else start_total
    available = sum(kafka_offsets().values())
    lag_rows.append((round(time.monotonic() - t0, 1), phase, available - start_total, processed - start_total, available - processed))
    return available - processed


def main():
    compose = ["docker", "compose"]
    infra_was_up = bool(quiet(compose + ["ps", "-q", "kafka"]).strip())
    quiet(["docker", "rm", "-f", JOB, PRODUCER])

    run("build", compose + ["build", "spark-orders"])
    run("infra", compose + ["up", "-d", "kafka", "kafka-init", "minio", "minio-init"])
    run("init", ["docker", "wait", "market-kafka-init", "market-minio-init"])

    start = kafka_offsets()
    start_total = sum(start.values())
    starting = json.dumps({"orders.events": {p: o for p, o in start.items()}})
    (RUN / "offsets-depart.json").write_text(json.dumps(start, indent=2), encoding="utf-8")

    run("job", compose + ["run", "-d", "--no-deps", "--name", JOB,
                          "-e", f"ORDERS_PER_MINUTE_TABLE={TABLE}", "-e", f"ORDERS_PER_MINUTE_CHECKPOINT={CHECKPOINT}",
                          "-e", f"ORDERS_STARTING_OFFSETS={starting}", "spark-orders"])
    deadline = time.monotonic() + 180
    while "query started" not in quiet(["docker", "logs", JOB]):
        if time.monotonic() > deadline or not running(JOB):
            raise SystemExit("le job Spark n'a pas démarré")
        time.sleep(2)

    run("producteur", compose + ["run", "-d", "--no-deps", "--name", PRODUCER, "spark-orders",
                                 "python", "produce_orders.py", "--count", str(ORDERS), "--rate", str(RATE),
                                 "--seed", str(SEED), "--duplicates", str(DUPLICATES), "--replays", str(REPLAYS)])
    t0 = time.monotonic()
    lag_rows = []

    while time.monotonic() - t0 < KILL_AFTER:
        sample("avant", start_total, t0, lag_rows)
        time.sleep(1)
    last_before = batches()[-1]["batch"] if batches() else None
    run("arret-brutal", ["docker", "kill", JOB])
    killed_at = time.monotonic()

    while time.monotonic() - killed_at < OUTAGE:
        sample("panne", start_total, t0, lag_rows)
        time.sleep(1)
    run("relance", ["docker", "start", JOB])
    started_at = docker_time(quiet(["docker", "inspect", "-f", "{{.State.StartedAt}}", JOB]).strip())

    caught_up = 0
    deadline = time.monotonic() + CATCH_UP_TIMEOUT
    while caught_up < 3 and time.monotonic() < deadline:
        lag = sample("reprise", start_total, t0, lag_rows)
        caught_up = caught_up + 1 if lag == 0 and not running(PRODUCER) else 0
        time.sleep(2)

    run("producteur-logs", ["docker", "logs", PRODUCER])
    end = kafka_offsets()
    (RUN / "offsets-fin.json").write_text(json.dumps(end, indent=2), encoding="utf-8")

    with (RUN / "lag.csv").open("w", encoding="utf-8") as f:
        f.write("t_s,phase,envoyes,lus_par_spark,lag\n")
        f.writelines(",".join(map(str, row)) + "\n" for row in lag_rows)
    all_batches = batches()
    (RUN / "spark-lots.log").write_text(
        "\n".join(f"{b['ts'].isoformat()} batch={b['batch']} input_rows={b['input_rows']} offsets={b['offsets']} "
                  f"duration_ms={b['duration_ms']}" for b in all_batches),
        encoding="utf-8",
    )

    oracle = last_json(run("reference-kafka", compose + ["run", "--rm", "--no-deps", "spark-orders", "python", "-c",
                                                          ORACLE, json.dumps(start), json.dumps(end)]))
    table = last_json(run("table-delta", compose + ["run", "--rm", "--no-deps", "spark-orders", "python", "-c",
                                                     TABLE_CHECK, TABLE]))

    after = [b for b in all_batches if b["ts"] > started_at]
    first_after = after[0] if after else None
    results = {
        "execution_utc": STAMP,
        "parametres": {"commandes": ORDERS, "debit_par_s": RATE, "doublons": DUPLICATES, "republiees": REPLAYS,
                       "graine": SEED,
                       "arret_apres_s": KILL_AFTER, "duree_panne_s": OUTAGE, "table": TABLE, "checkpoint": CHECKPOINT},
        "reference_kafka": oracle,
        "table_delta": table,
        "pertes": max(oracle["commandes"] - (table["commandes"] or 0), 0),
        "doublons_dans_la_table": max((table["commandes"] or 0) - oracle["commandes"], 0),
        "ca_identique": oracle["ca_cents"] == table["ca_cents"],
        "lot_reecrit": table["lots_ecrits"] - table["lots_distincts"],
        "dernier_lot_avant_arret": last_before,
        "premier_lot_apres_reprise": first_after["batch"] if first_after else None,
        "lignes_rattrapees_premier_lot": int(first_after["input_rows"]) if first_after else None,
        "reprise_s": round((first_after["ts"] - started_at).total_seconds(), 1) if first_after else None,
        "lag_max": max(row[4] for row in lag_rows),
        "lag_final": lag_rows[-1][4],
        "etapes": STEPS,
    }
    checks = [
        ("Messages relus dans Kafka = messages attendus", oracle["messages_lus"] == oracle["messages_attendus"]),
        ("Toute commande créée est confirmée ou refusée", oracle["creees"] == oracle["commandes"] + oracle["refusees"]),
        ("Aucune commande perdue", results["pertes"] == 0),
        ("Aucune commande comptée deux fois", results["doublons_dans_la_table"] == 0),
        ("Chiffre d'affaires identique à la référence", results["ca_identique"]),
        ("Aucun lot écrit deux fois dans Delta (txnVersion distincts)", results["lot_reecrit"] == 0),
        ("Retard entièrement rattrapé (lag final = 0)", results["lag_final"] == 0),
    ]
    results["verifications"] = [{"verification": name, "ok": ok} for name, ok in checks]
    results["statut"] = "OK" if all(ok for _, ok in checks) else "ECHEC"
    (RUN / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    write_report(results)

    quiet(["docker", "rm", "-f", JOB, PRODUCER])
    if not infra_was_up:
        quiet(compose + ["stop", "kafka", "minio"])
    print(f"T09 : {results['statut']} ({RUN.name})")


def write_report(r):
    p, o, t = r["parametres"], r["reference_kafka"], r["table_delta"]
    lines = [
        "# T09 — Arrêt brutal et reprise du job Spark (C2.2 / C2.4)",
        "",
        f"Exécution UTC : {r['execution_utc']}. Statut : **{r['statut']}**.",
        "",
        f"Scénario : {p['commandes']} commandes envoyées à {p['debit_par_s']}/s dans `orders.events`, chacune suivie de sa "
        f"confirmation ou de son refus de paiement (au-dessus de 200 €), avec {int(p['doublons'] * 100)} % de doublons et "
        f"{int(p['republiees'] * 100)} % de confirmations republiées avec un nouvel `event_id` (graine {p['graine']}). "
        "Le KPI ne compte que les commandes payées et confirmées. Le job est tué (`docker kill`, sans arrêt propre) "
        f"{p['arret_apres_s']} s après le début de l'envoi, reste arrêté {p['duree_panne_s']} s pendant que l'envoi continue, "
        "puis est relancé sur le même checkpoint.",
        "",
        f"Table : `{p['table']}`. Checkpoint : `{p['checkpoint']}`. Table et checkpoint dédiés à ce run.",
        "",
        "Référence indépendante : relecture directe de Kafka entre les offsets de départ et de fin, une commande "
        "confirmée par `order_id` distinct.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c['verification']} | {'OK' if c['ok'] else 'ÉCHEC'} |" for c in r["verifications"]],
        "",
        "| Mesure | Référence Kafka | Table Delta |",
        "|---|---|---|",
        f"| Messages | {o['messages_lus']} lus sur {o['messages_attendus']} | — |",
        f"| Commandes créées | {o['creees']} | — |",
        f"| Commandes refusées au paiement | {o['refusees']} | — |",
        f"| Commandes confirmées distinctes | {o['commandes']} | {t['commandes']} |",
        f"| Chiffre d'affaires (centimes) | {o['ca_cents']} | {t['ca_cents']} |",
        f"| Lots écrits dans Delta | — | {t['lots_ecrits']} ({t['lots_distincts']} distincts) |",
        "",
        "| Reprise | Valeur |",
        "|---|---|",
        f"| Dernier lot journalisé avant l'arrêt | {r['dernier_lot_avant_arret']} |",
        f"| Premier lot journalisé après la relance | {r['premier_lot_apres_reprise']} |",
        f"| Lignes rattrapées par ce lot | {r['lignes_rattrapees_premier_lot']} |",
        f"| Délai relance du conteneur → premier lot terminé | {r['reprise_s']} s |",
        f"| Lag maximal mesuré (messages) | {r['lag_max']} |",
        f"| Lag final | {r['lag_final']} |",
        "",
        "Le délai de reprise inclut le démarrage de la JVM et de Spark dans le conteneur.",
        "",
        "Le journal des lots passe par un écouteur asynchrone : un lot terminé juste avant l'arrêt peut ne pas y "
        "figurer. La table Delta fait foi : chaque lot y est enregistré par son numéro (`txnVersion`).",
        "",
        "Fichiers : `lag.csv` (lag échantillonné : messages dans Kafka moins offsets traités par Spark), "
        "`spark-lots.log` (un lot par ligne), `offsets-depart.json`, `offsets-fin.json`, un `.log` par commande lancée, "
        "`results.json`.",
    ]
    if GENERATED:
        lines += ["", "Identifiants MinIO temporaires générés pour ce run, masqués dans les journaux."]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
