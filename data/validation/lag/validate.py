"""Effet d'un réglage sur le lag du job des KPI : intervalle entre deux lots, puis nombre de partitions Kafka.

Lancer depuis la racine du dépôt : python data/validation/lag/validate.py
Prérequis : Docker Desktop, et MINIO_ROOT_USER, MINIO_ROOT_PASSWORD, LAKE_*_SECRET dans l'environnement ou dans .env.
Chaque configuration lit son propre topic, créé pour le run, et écrit dans sa propre table. Le lag est mesuré toutes
les 0,5 s comme le fait data-exporter. Deux charges : un débit soutenu, puis une rafale qui mesure le débit maximal.
"""
import json
import os
import re
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
RUN = OUT / f"run-{STAMP}"

JOB, SAMPLER = "market-kpi-lag", "market-lag-sondeur"
# (nom, partitions, intervalle entre deux lots en secondes)
CONFIGS = [("p3-10s", 3, 10), ("p3-2s", 3, 2), ("p12-2s", 12, 2)]
# Deux messages par commande (création, puis confirmation ou refus) : même charge en messages que les mesures du 04/12.
WARMUP = {"count": 150, "rate": 0}
SUSTAINED = {"count": 6000, "rate": 75, "duplicates": 0.05}
BURST = {"count": 30000, "rate": 0}
EVERY = 0.5
TARGET_LAG = 1000
DRAIN_TIMEOUT = 300

TABLE_CHECK = """
import json, os, sys
from deltalake import DeltaTable
opts = {"AWS_ENDPOINT_URL": "http://minio:9000", "AWS_ACCESS_KEY_ID": os.environ["MINIO_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SECRET_KEY"], "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true"}
latest = {}
for r in DeltaTable(sys.argv[1], storage_options=opts).to_pyarrow_table().to_pylist():
    latest[r["window_start"]] = max(latest.get(r["window_start"], 0), r["orders"])
print(json.dumps({"commandes": sum(latest.values())}))
"""

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())
SECRETS = [v for k, v in ENV.items() if v and (k == "MINIO_ROOT_PASSWORD" or k.startswith("LAKE_"))]
API_ACCOUNT = ["-e", "MINIO_ACCESS_KEY=lake-api", "-e", f"MINIO_SECRET_KEY={ENV.get('LAKE_API_SECRET', '')}"]
STEPS = []


def redact(text):
    for secret in SECRETS:
        text = text.replace(secret, "<secret masqué>")
    return text


def run(key, cmd, check=True):
    p = subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    shown = redact(" ".join(c if len(c) < 200 else "<script python>" for c in cmd))
    (RUN / f"{len(STEPS) + 1:02d}-{key}.log").write_text(
        f"Commande : {shown}\nCode : {p.returncode}\nSTDOUT :\n{redact(p.stdout)}\nSTDERR :\n{redact(p.stderr)}", encoding="utf-8")
    STEPS.append({"etape": key, "code": p.returncode})
    print(f"{key} : code {p.returncode}", flush=True)
    if check and p.returncode != 0:
        raise SystemExit(f"{key} en échec, voir {RUN}")
    return p.stdout


def quiet(cmd):
    return subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def samples():
    rows = []
    for line in quiet(["docker", "logs", SAMPLER]).splitlines():
        parts = line.split()
        if len(parts) == 4 and parts[0].replace(".", "").isdigit():
            rows.append({"t": float(parts[0]), "fin": int(parts[1]), "traites": int(parts[2]), "lag": int(parts[3])})
    return rows


def produce(key, load, seed, topic):
    out = run(key, ["docker", "compose", "run", "--rm", "--no-deps", "spark-orders", "python", "produce_orders.py",
                    *[f"--{k}={v}" for k, v in load.items()], f"--seed={seed}", f"--topic={topic}"])
    stats = dict(line.split(" : ", 1) for line in out.splitlines() if " : " in line)
    return int(stats["Commandes confirmées"]), int(stats["Messages envoyés"])


def job_batches():
    # (lignes lues, durée en ms) de chaque lot terminé, d'après les journaux du job.
    return [(int(m[1]), int(m[2])) for m in re.finditer(r"^batch=\d+ input_rows=(\d+) .*?duration_ms=(\d+)",
                                                         quiet(["docker", "logs", JOB]), re.M)]


def wait_drained(sent_total):
    deadline = time.monotonic() + DRAIN_TIMEOUT
    while time.monotonic() < deadline:
        rows = samples()
        if len(rows) >= 3 and all(r["fin"] >= sent_total and r["lag"] == 0 for r in rows[-3:]):
            return True
        time.sleep(1)
    return False


def phase(rows):
    # Fin de l'envoi : dernière mesure où le topic a grandi. Vidange : jusqu'à la première mesure sans retard après.
    grew = [i for i in range(1, len(rows)) if rows[i]["fin"] > rows[i - 1]["fin"]]
    if not grew:
        return None
    first, last = grew[0] - 1, grew[-1]
    drained = next((r["t"] for r in rows[last:] if r["lag"] == 0), None)
    during = rows[first:last + 1]
    lags = [r["lag"] for r in during]
    return {
        "mesures": len(during),
        "envoi_s": round(rows[last]["t"] - rows[first]["t"], 1),
        "lag_max": max(rows[i]["lag"] for i in range(first, len(rows))),
        "lag_median": statistics.median(lags),
        "part_au_dessus_cible": round(sum(1 for v in lags if v > TARGET_LAG) / len(lags), 3),
        "vidange_s": round(drained - rows[last]["t"], 1) if drained else None,
        "debut_a_zero_s": round(drained - rows[first]["t"], 1) if drained else None,
    }


def measure(name, partitions, trigger):
    label = f"{STAMP}-{name}"
    topic, table, folder = f"preuve-lag-{label}", f"consumption/preuve-lag/{label}/orders_per_minute", f"preuve-lag/{label}"
    quiet(["docker", "rm", "-f", JOB, SAMPLER])
    run(f"topic-{name}", ["docker", "exec", "market-kafka", "/opt/kafka/bin/kafka-topics.sh", "--bootstrap-server",
                          "localhost:9092", "--create", "--topic", topic, "--partitions", str(partitions),
                          "--replication-factor", "1"])
    run(f"job-{name}", ["docker", "compose", "run", "-d", "--no-deps", "--name", JOB, "-e", f"ORDERS_TOPIC={topic}",
                        "-e", f"ORDERS_PER_MINUTE_TABLE=s3a://{table}", "-e", f"ORDERS_PER_MINUTE_CHECKPOINT=s3a://checkpoints/{folder}",
                        "-e", f"ORDERS_TRIGGER_SECONDS={trigger}", "spark-orders"])
    deadline = time.monotonic() + 180
    while "query started" not in quiet(["docker", "logs", JOB]):
        if time.monotonic() > deadline:
            raise SystemExit("le job des KPI n'a pas démarré")
        time.sleep(2)
    run(f"sondeur-{name}", ["docker", "compose", "run", "-d", "--no-deps", "--name", SAMPLER, "-e", "PYTHONPATH=/app",
                            "-v", "./data/validation/lag:/validation", "--entrypoint", "python", "data-exporter",
                            "/validation/sampler.py", topic, folder, str(EVERY)])

    # Échauffement : le premier lot démarre les processus Python de Spark, ce qui fausserait la première mesure.
    orders, sent = produce(f"echauffement-{name}", WARMUP, 1, topic)
    wait_drained(sent)
    marks, lots = [len(samples())], [len(job_batches())]
    o, m = produce(f"soutenu-{name}", SUSTAINED, 2, topic)
    orders, sent = orders + o, sent + m
    sustained_ok = wait_drained(sent)
    marks.append(len(samples()))
    lots.append(len(job_batches()))
    o, m = produce(f"rafale-{name}", BURST, 3, topic)
    orders, sent = orders + o, sent + m
    burst_ok = wait_drained(sent)
    rows, worked = samples(), job_batches()

    run(f"job-logs-{name}", ["docker", "logs", JOB])
    (RUN / f"lag-{name}.csv").write_text("t,fin,traites,lag\n" + "".join(
        f"{r['t']},{r['fin']},{r['traites']},{r['lag']}\n" for r in rows), encoding="utf-8")
    quiet(["docker", "rm", "-f", JOB, SAMPLER])
    table_orders = json.loads(run(f"table-{name}", ["docker", "run", "--rm", "--network", "ecomapp_default", *API_ACCOUNT,
                                                    "market-dashboard-api", "python", "-c", TABLE_CHECK,
                                                    f"s3://{table}"]).strip().splitlines()[-1])["commandes"]
    run(f"suppression-topic-{name}", ["docker", "exec", "market-kafka", "/opt/kafka/bin/kafka-topics.sh", "--bootstrap-server",
                                      "localhost:9092", "--delete", "--topic", topic], check=False)

    sustained_lots = [d for n, d in worked[lots[0]:lots[1]] if n]
    burst_lots = [(n, d) for n, d in worked[lots[1]:] if n]
    burst = phase(rows[marks[1]:])
    return {
        "configuration": name, "partitions": partitions, "intervalle_s": trigger, "table": table,
        "messages_envoyes": sent, "commandes_uniques": orders, "commandes_dans_la_table": table_orders,
        "soutenu": phase(rows[marks[0]:marks[1]]), "rafale": burst,
        "soutenu_lots": len(sustained_lots),
        "soutenu_duree_lot_mediane_ms": statistics.median(sustained_lots) if sustained_lots else None,
        "rafale_lots": [{"lignes": n, "duree_ms": d} for n, d in burst_lots],
        "vidange_ok": sustained_ok and burst_ok,
    }


def main():
    missing = [k for k in ("MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD", "LAKE_STREAMING_SECRET", "LAKE_EXPORTER_SECRET",
                           "LAKE_API_SECRET") if not ENV.get(k)]
    if missing:
        raise SystemExit(f"variables manquantes (environnement ou .env) : {', '.join(missing)}")
    RUN.mkdir(parents=True)
    compose = ["docker", "compose"]
    infra_was_up = bool(quiet(compose + ["ps", "-q", "kafka"]).strip())
    run("build", compose + ["build", "spark-orders", "dashboard-api"])
    run("infra", compose + ["up", "-d", "kafka", "kafka-init", "minio", "minio-init"])
    run("init", ["docker", "wait", "market-kafka-init", "market-minio-init"])

    results = [measure(*c) for c in CONFIGS]
    if not infra_was_up:
        quiet(compose + ["stop", "kafka"])
    by = {r["configuration"]: r for r in results}
    checks = [(f"{r['configuration']} : chaque commande comptée une fois dans le KPI",
               r["commandes_dans_la_table"] == r["commandes_uniques"]) for r in results]
    checks += [(f"{r['configuration']} : retard entièrement rattrapé après chaque charge", r["vidange_ok"]) for r in results]
    state = "OK" if all(ok for _, ok in checks) else "ECHEC"
    findings = [compare("lot toutes les 2 s au lieu de 10 s, sur 3 partitions", by["p3-10s"], by["p3-2s"]),
                compare("12 partitions au lieu de 3, avec un lot toutes les 2 s", by["p3-2s"], by["p12-2s"])]
    # Un lot de quelques centaines de messages coûte presque autant qu'un lot de la rafale : le coût d'un lot est fixe.
    small, big = by["p3-2s"]["soutenu_duree_lot_mediane_ms"], max(d["duree_ms"] for d in by["p3-2s"]["rafale_lots"])
    findings.append(("durée d'un lot de quelques centaines de messages, puis de la rafale (3 partitions, 2 s)",
                     f"{fr(round(small))} ms → {fr(big)} ms"))
    payload = {"execution_utc": STAMP, "charges": {"echauffement": WARMUP, "soutenu": SUSTAINED, "rafale": BURST},
               "sondage_s": EVERY, "cible_lag": TARGET_LAG, "mesures": results, "constats": dict(findings),
               "verifications": [{"verification": c, "ok": ok} for c, ok in checks], "statut": state, "etapes": STEPS}
    (RUN / "results.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    write_report(results, checks, findings, state)
    for c, ok in checks:
        print(f"lag {'OK' if ok else 'ECHEC'} {c}", flush=True)
    for c, v in findings:
        print(f"lag constat {c} : {v}", flush=True)
    print(f"lag etat={state} rapport={RUN}", flush=True)
    return 0 if state == "OK" else 1


def fr(x):
    return f"{x:,}".replace(",", " ").replace(".", ",")


def compare(label, before, after):
    b, a = before["soutenu"], after["soutenu"]
    return (label, f"lag maximal {fr(b['lag_max'])} → {fr(a['lag_max'])}, médian {b['lag_median']:.0f} → {a['lag_median']:.0f}, "
                   f"au-dessus de {fr(TARGET_LAG)} {b['part_au_dessus_cible']:.0%} → {a['part_au_dessus_cible']:.0%} du temps, "
                   f"durée médiane d'un lot {before['soutenu_duree_lot_mediane_ms']:.0f} → {after['soutenu_duree_lot_mediane_ms']:.0f} ms")


def write_report(results, checks, findings, state):
    head = "| Mesure | " + " | ".join(f"{r['partitions']} partitions, lot toutes les {r['intervalle_s']} s" for r in results) + " |"
    rows = [
        ("Charge soutenue : lag maximal (messages)", lambda r: fr(r["soutenu"]["lag_max"])),
        ("Charge soutenue : lag médian", lambda r: f"{r['soutenu']['lag_median']:.0f}"),
        (f"Charge soutenue : part du temps au-dessus de {fr(TARGET_LAG)}", lambda r: f"{r['soutenu']['part_au_dessus_cible']:.0%}"),
        ("Charge soutenue : retour à 0 après la fin de l'envoi", lambda r: f"{fr(r['soutenu']['vidange_s'])} s"),
        ("Charge soutenue : durée médiane d'un lot", lambda r: f"{r['soutenu_duree_lot_mediane_ms']:.0f} ms"),
        ("Charge soutenue : lots avec des données", lambda r: r["soutenu_lots"]),
        (f"Rafale de {fr(BURST['count'])} : retour à 0 depuis le premier message", lambda r: f"{fr(r['rafale']['debut_a_zero_s'])} s"),
        ("Rafale : lots (messages en ms)", lambda r: ", ".join(f"{fr(b['lignes'])} en {fr(b['duree_ms'])}" for b in r["rafale_lots"])),
        ("Commandes uniques envoyées / comptées dans le KPI", lambda r: f"{fr(r['commandes_uniques'])} / {fr(r['commandes_dans_la_table'])}"),
    ]
    lines = [
        "# Effet d'un réglage sur le lag du job des KPI",
        "",
        f"Exécution UTC : {STAMP}. Statut : **{state}**.",
        "",
        f"Trois configurations du job des KPI, chacune sur son propre topic. Après un échauffement, {fr(SUSTAINED['count'])} "
        f"commandes à {SUSTAINED['rate']}/s ({int(SUSTAINED['duplicates'] * 100)} % de doublons), puis une rafale de "
        f"{fr(BURST['count'])} commandes envoyées d'un coup. Le lag (messages dans le topic moins messages du dernier lot validé) "
        f"est mesuré toutes les {fr(EVERY)} s, comme le fait `data-exporter`. Cible de l'énoncé : moins de {fr(TARGET_LAG)} messages. "
        "Le job utilise 3 partitions de shuffle (`spark.sql.shuffle.partitions`), quel que soit le nombre de partitions du topic.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        head,
        "|---|" + "---|" * len(results),
        *[f"| {label} | " + " | ".join(str(f(r)) for r in results) + " |" for label, f in rows],
        "",
        "| Comparaison | Avant → après |",
        "|---|---|",
        *[f"| {c} | {v} |" for c, v in findings],
        "",
        "Fichiers : `lag-<configuration>.csv` (une mesure toutes les 0,5 s), un `.log` par commande, `results.json`.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
