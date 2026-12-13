"""A1 à A3 : zone raw complète, staging et quarantaine exacts, rejets du KPI égaux à la quarantaine, malgré des arrêts brutaux.

Lancer depuis la racine du dépôt : python data/validation/raw-staging/validate.py
Prérequis : Docker Desktop, et MINIO_ROOT_USER, MINIO_ROOT_PASSWORD, LAKE_*_SECRET dans l'environnement ou dans .env.
Les trois jobs tournent sur des tables et checkpoints propres au run et relisent tout l'historique des topics.
"""
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
RUN = OUT / f"run-{STAMP}"

PREFIX = f"preuve-raw-staging/{STAMP}"
RAW = f"s3a://raw/{PREFIX}/kafka_events"
EVENTS = f"s3a://staging/{PREFIX}/events"
QUARANTINE = f"s3a://staging/{PREFIX}/quarantine_events"
KPI = f"s3a://consumption/{PREFIX}/orders_per_minute"
CHECKPOINTS = f"s3a://checkpoints/{PREFIX}"

JOBS = {
    "raw": ("market-raw-preuve", "ingest-raw", {"RAW_EVENTS_TABLE": RAW, "RAW_EVENTS_CHECKPOINT": f"{CHECKPOINTS}/raw"}),
    "staging": ("market-staging-preuve", "stage-events", {
        "RAW_EVENTS_TABLE": RAW, "STAGING_EVENTS_TABLE": EVENTS, "QUARANTINE_EVENTS_TABLE": QUARANTINE,
        "STAGING_EVENTS_CHECKPOINT": f"{CHECKPOINTS}/staging"}),
    "kpi": ("market-kpi-preuve", "spark-orders", {
        "ORDERS_PER_MINUTE_TABLE": KPI, "ORDERS_PER_MINUTE_CHECKPOINT": f"{CHECKPOINTS}/kpi"}),
}
PRODUCER = "market-producer-preuve"
ORDERS, RATE, DUPLICATES, INVALID, SEED = 3000, 50, 0.1, 0.05, 23
# Chaque job est tué à un moment différent de l'envoi, puis relancé 10 s plus tard.
TIMELINE = [(15, "kill", "kpi"), (25, "kill", "raw"), (25, "start", "kpi"), (35, "start", "raw"),
            (45, "kill", "staging"), (55, "start", "staging")]
CATCH_UP_TIMEOUT = 900
# Renvoyés à l'identique après l'envoi : des doublons qui tombent forcément dans un autre lot que l'original.
REPLAYED = 300

NOT_UTF8 = """
from confluent_kafka import Producer
p = Producer({"bootstrap.servers": "kafka:9092"})
for i in range(2):
    p.produce("web.events", key=f"preuve-{i}".encode(), value=b"\\xff\\xfe" + bytes([i]))
print(p.flush(10))
"""

REPLAY = """
import json, sys
from confluent_kafka import Consumer, Producer, TopicPartition
start, n = json.loads(sys.argv[1]), int(sys.argv[2])
c = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "preuve-rejeu", "enable.auto.commit": False})
c.assign([TopicPartition("orders.events", int(part), o) for part, o in start.items()])
p = Producer({"bootstrap.servers": "kafka:9092"})
sent = 0
while sent < n:
    msg = c.poll(10)
    if msg is None:
        break
    if not msg.error():
        p.produce("orders.events", key=msg.key(), value=msg.value())
        sent += 1
p.flush(10)
c.close()
print(sent)
"""

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())
SECRETS = [v for k, v in ENV.items() if v and (k == "MINIO_ROOT_PASSWORD" or k.startswith("LAKE_"))]
STEPS = []


def redact(text):
    for secret in SECRETS:
        text = text.replace(secret, "<secret masqué>")
    return text


def run(key, cmd, check=True):
    p = subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    shown = " ".join(c if len(c) < 200 else "<script python>" for c in cmd)
    (RUN / f"{len(STEPS) + 1:02d}-{key}.log").write_text(
        f"Commande : {redact(shown)}\nCode : {p.returncode}\nSTDOUT :\n{redact(p.stdout)}\nSTDERR :\n{redact(p.stderr)}",
        encoding="utf-8",
    )
    STEPS.append({"etape": key, "code": p.returncode})
    print(f"{key} : code {p.returncode}", flush=True)
    if check and p.returncode != 0:
        raise SystemExit(f"{key} en échec, voir {RUN}")
    return p.stdout


def quiet(cmd):
    return subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def end_offsets(time="-1"):
    # -1 : offsets de fin ; -2 : premiers offsets encore gardés, la rétention de Kafka effaçant les plus anciens.
    out = quiet(["docker", "exec", "market-kafka", "/opt/kafka/bin/kafka-get-offsets.sh", "--bootstrap-server", "localhost:9092",
                 "--time", time])
    offsets = {}
    for line in out.split():
        topic, partition, offset = line.rsplit(":", 2)
        if not topic.startswith("__"):
            offsets.setdefault(topic, {})[partition] = int(offset)
    return offsets


def total(offsets, topic=None):
    return sum(o for t, parts in offsets.items() if topic in (None, t) for o in parts.values())


def batches(log, prefix="batch="):
    # Un lot rejoué après un arrêt brutal est journalisé deux fois : on garde sa dernière ligne.
    return {f["batch"]: f for f in (dict(part.split("=", 1) for part in line.split() if "=" in part)
                                    for line in log.splitlines() if line.startswith(prefix))}


def logs(job):
    return quiet(["docker", "logs", JOBS[job][0]])


def caught_up(offsets, first):
    raw, kpi = batches(logs("raw")), batches(logs("kpi"))
    staged = sum(int(b["lus"]) for b in batches(logs("staging"), "staging batch=").values())
    # >= pour le staging : si raw contient des doublons, la preuve doit échouer au contrôle, pas attendre sans fin.
    return (max((int(b["offsets"]) for b in raw.values()), default=0) == total(offsets)
            and max((int(b["offsets"]) for b in kpi.values()), default=0) == total(offsets, "orders.events")
            and staged >= total(offsets) - total(first))


def wait(ok, timeout):
    deadline = time.monotonic() + timeout
    while not ok():
        if time.monotonic() > deadline:
            return False
        time.sleep(5)
    return True


def start_job(job):
    name, service, env = JOBS[job]
    flags = [f for k, v in env.items() for f in ("-e", f"{k}={v}")]
    run(f"job-{job}", ["docker", "compose", "run", "-d", "--no-deps", "--name", name, *flags, service])


def main():
    missing = [k for k in ("MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD", "LAKE_INGEST_SECRET", "LAKE_STAGING_SECRET",
                           "LAKE_STREAMING_SECRET") if not ENV.get(k)]
    if missing:
        raise SystemExit(f"variables manquantes (environnement ou .env) : {', '.join(missing)}")
    RUN.mkdir(parents=True)
    compose = ["docker", "compose"]
    infra_was_up = bool(quiet(compose + ["ps", "-q", "kafka"]).strip())
    quiet(["docker", "rm", "-f", PRODUCER, *(j[0] for j in JOBS.values())])

    run("build", compose + ["build", "spark-orders"])
    run("infra", compose + ["up", "-d", "kafka", "kafka-init", "minio", "minio-init"])
    run("init", ["docker", "wait", "market-kafka-init", "market-minio-init"])

    first, start = end_offsets("-2"), end_offsets()
    for job in JOBS:
        start_job(job)
    t = time.monotonic()
    history_ok = wait(lambda: caught_up(start, first), CATCH_UP_TIMEOUT)
    history_s = round(time.monotonic() - t, 1)
    print(f"historique rattrapé : {history_ok} en {history_s} s", flush=True)

    run("producteur", compose + ["run", "-d", "--no-deps", "--name", PRODUCER, "spark-orders", "python", "produce_orders.py",
                                 "--count", str(ORDERS), "--rate", str(RATE), "--seed", str(SEED),
                                 "--duplicates", str(DUPLICATES), "--invalid", str(INVALID)])
    t0 = time.monotonic()
    run("non-utf8", compose + ["run", "--rm", "--no-deps", "spark-orders", "python", "-c", NOT_UTF8])
    for at, action, job in TIMELINE:
        time.sleep(max(at - (time.monotonic() - t0), 0))
        run(f"{action}-{job}", ["docker", action, JOBS[job][0]])

    producer_code = int(run("fin-producteur", ["docker", "wait", PRODUCER]).strip())
    run("producteur-logs", ["docker", "logs", PRODUCER])
    replayed = int(run("rejeu", compose + ["run", "--rm", "--no-deps", "spark-orders", "python", "-c", REPLAY,
                                           json.dumps(start["orders.events"]), str(REPLAYED)]).strip().splitlines()[-1])
    end = end_offsets()
    t = time.monotonic()
    final_ok = wait(lambda: caught_up(end, first), CATCH_UP_TIMEOUT)
    final_s = round(time.monotonic() - t, 1)

    for job in JOBS:
        (RUN / f"job-{job}.log").write_text(redact(logs(job)), encoding="utf-8")
    kpi_log = batches(logs("kpi"))
    mount = f"{OUT / 'check.py'}:/app/check_raw_staging.py:ro"
    # Le compte du staging est le seul qui lit à la fois raw et staging.
    found = json.loads(run("controle", compose + [
        "run", "--rm", "--no-deps", "-v", mount, "stage-events", "python", "check_raw_staging.py",
        RAW, EVENTS, QUARANTINE, json.dumps(start), json.dumps(end), f"{CHECKPOINTS}/kpi"]).strip().splitlines()[-1])
    quiet(["docker", "rm", "-f", PRODUCER, *(j[0] for j in JOBS.values())])
    if not infra_was_up:
        quiet(compose + ["stop", "kafka", "minio"])

    k, raw, stg, q = found["kafka"], found["raw"], found["staging"], found["quarantaine"]
    # Un job tué entre la validation d'un lot et sa ligne de journal laisse un lot sans compte : il est signalé à part.
    expected_rejects = found["kpi"]["rejets_par_lot"]
    logged = {b: int(kpi_log[b].get("rejetes", 0)) for b in expected_rejects if b in kpi_log}
    unlogged = sorted(set(expected_rejects) - set(kpi_log), key=int)
    kpi_gaps = [{"lot": b, "job": n, "reference": expected_rejects[b]} for b, n in logged.items() if n != expected_rejects[b]]
    kpi_rejects = sum(logged.values())
    dropped = k["valides"] - stg["lignes"]
    checks = [
        ("A1 : tous les messages de Kafka relus", k["messages_lus"] == k["messages_attendus"]),
        ("A1 : aucun message absent, en trop ou en double en raw", raw["absents"] == raw["en_trop"] == raw["doublons"] == 0),
        ("A1 : contenu identique à Kafka, octet pour octet (empreinte)", raw["contenu_different"] == 0),
        ("A1 : les messages non UTF-8 sont gardés tels quels", raw["non_utf8_gardes"] == k["non_utf8"] >= 2),
        ("A2 : bilan exact, Kafka = staging + quarantaine + doublons écartés",
         k["messages_lus"] == stg["lignes"] + q["lignes"] + dropped and dropped == k["valides"] - k["event_id_distincts"]),
        ("A2 : staging = exactement les event_id valides, une fois chacun", stg["absents"] == stg["en_trop"] == stg["doublons"] == 0),
        ("A2 : quarantaine = exactement les messages invalides", q["absents"] == q["en_trop"] == q["doublons"] == 0),
        ("A2 : mêmes motifs de rejet que la référence", q["motifs_identiques"]),
        ("A3 : rejets comptés par le job des KPI = référence, lot par lot", bool(logged) and kpi_gaps == []),
        ("A3 : rejets de référence de tous les lots validés = quarantaine de orders.events",
         sum(expected_rejects.values()) == q["orders"] == k["invalides_orders"]),
        ("le producteur a tout envoyé sans erreur, et les messages rejoués sont partis",
         producer_code == 0 and replayed == REPLAYED),
        ("les trois jobs ont tout rattrapé après les arrêts", final_ok),
    ]
    state = "OK" if all(ok for _, ok in checks) else "ECHEC"
    results = {
        "execution_utc": STAMP, "etat": state, "controles": [{"controle": c, "ok": ok} for c, ok in checks],
        "parametres": {"commandes": ORDERS, "debit_par_s": RATE, "doublons": DUPLICATES, "invalides": INVALID,
                       "graine": SEED, "arrets": TIMELINE, "tables": {"raw": RAW, "staging": EVENTS,
                                                                      "quarantaine": QUARANTINE, "kpi": KPI}},
        "historique_rattrape_s": history_s if history_ok else None, "rattrapage_final_s": final_s if final_ok else None,
        "producteur_code": producer_code, "messages_rejoues": replayed, "rejets_kpi": kpi_rejects,
        "lots_kpi": {"journalises": len(logged), "ecarts": kpi_gaps,
                     "non_journalises": {b: expected_rejects[b] for b in unlogged}},
        "doublons_ecartes": dropped, **found, "etapes": STEPS,
    }
    (RUN / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(results, checks)
    for c, ok in checks:
        print(f"raw-staging {'OK' if ok else 'ECHEC'} {c}", flush=True)
    print(f"raw-staging etat={state} rapport={RUN}", flush=True)
    return 0 if state == "OK" else 1


def write_report(r, checks):
    k, run_, raw, stg, q = r["kafka"], r["run"], r["raw"], r["staging"], r["quarantaine"]
    lines = [
        "# Zone raw, staging et rejets du KPI (A1 à A3)",
        "",
        f"Exécution UTC : {r['execution_utc']}. Statut : **{r['etat']}**.",
        "",
        "Trois jobs (raw, staging, KPI) tournent sur des tables et des checkpoints propres au run et relisent tout "
        f"l'historique des topics. Pendant le run, {run_['messages']} messages sont ajoutés, dont {run_['invalides']} invalides "
        f"({ORDERS} commandes à {RATE}/s, {int(DUPLICATES * 100)} % de doublons, {int(INVALID * 100)} % de messages cassés, "
        f"2 messages non UTF-8 dans `web.events`, puis {r['messages_rejoues']} messages déjà envoyés renvoyés à l'identique, "
        "pour avoir des doublons dans un autre lot que l'original). Chaque job est tué (`docker kill`) à un moment différent de l'envoi, "
        "puis relancé 10 s plus tard. Les tables sont ensuite comparées à une relecture complète de Kafka.",
        "",
        "La référence applique la même fonction `event_errors` que le staging : la preuve vérifie que le pipeline ne perd, "
        "ne double et ne mélange aucun message. La justesse des règles elles-mêmes est couverte par les tests unitaires.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        "| Mesure | Valeur |",
        "|---|---|",
        f"| Messages dans Kafka / lignes en raw | {k['messages_lus']} / {raw['lignes']} |",
        f"| Absents, en trop, en double, différents en raw | {raw['absents']}, {raw['en_trop']}, {raw['doublons']}, {raw['contenu_different']} |",
        f"| Valides / event_id distincts / lignes en staging | {k['valides']} / {k['event_id_distincts']} / {stg['lignes']} |",
        f"| Doublons écartés par le staging | {r['doublons_ecartes']} |",
        f"| Invalides / lignes en quarantaine | {k['invalides']} / {q['lignes']} |",
        f"| Rejets du KPI / quarantaine de `orders.events` | {r['rejets_kpi']} / {q['orders']} |",
        f"| Lots du KPI comparés à la référence / écarts | {r['lots_kpi']['journalises']} / {len(r['lots_kpi']['ecarts'])} |",
        f"| Lots validés mais non journalisés (rejets de référence) | "
        f"{', '.join(f'{b} ({n})' for b, n in r['lots_kpi']['non_journalises'].items()) or 'aucun'} |",
        f"| Motifs en quarantaine | {', '.join(f'{m} : {n}' for m, n in sorted(q['motifs'].items()))} |",
        f"| Rattrapage de l'historique au démarrage | {r['historique_rattrape_s']} s |",
        f"| Rattrapage après la fin de l'envoi | {r['rattrapage_final_s']} s |",
        "",
        "Fichiers : les logs des trois jobs (`job-*.log`), un `.log` par commande, `results.json`.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
