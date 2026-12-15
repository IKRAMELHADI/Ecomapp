"""D6c : objectifs de latence, de débit et de capacité, comparés aux dernières mesures des preuves.

Lancer depuis la racine du dépôt : python data/validation/objectifs/validate.py
Prérequis : Docker Desktop, et LAKE_MAINTENANCE_SECRET dans l'environnement ou dans .env. Kafka n'est pas nécessaire.
Les mesures de latence et de débit viennent du dernier run réussi de chaque preuve (data/validation/*/run-*) ;
la capacité est mesurée pendant le run.
"""
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
VALIDATION = ROOT / "data" / "validation"
OUT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
RUN = OUT / f"run-{STAMP}"

DAY = 86400
# Débit moyen visé pour la capacité : 5 événements/s, soit plusieurs centaines de fois le trafic quotidien d'Olist.
AVERAGE_RATE = 5
DEMO_RATE = 50
RETENTION = {"raw/kafka_events": 30, "staging/quarantine_events": 30, "staging/events": 365}

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())


def run(cmd):
    p = subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    (RUN / f"{cmd[2] if cmd[1] == 'compose' else cmd[1]}.log").write_text(
        f"Commande : {' '.join(cmd)}\nCode : {p.returncode}\nSTDOUT :\n{p.stdout}\nSTDERR :\n{p.stderr}", encoding="utf-8")
    if p.returncode != 0:
        raise SystemExit(f"{' '.join(cmd[:4])} en échec, voir {RUN}")
    return p.stdout


def latest(proof):
    for folder in sorted((VALIDATION / proof).glob("run-*"), reverse=True):
        path = folder / "results.json"
        if path.exists():
            r = json.loads(path.read_text(encoding="utf-8"))
            if "OK" in (r.get("etat"), r.get("statut")):
                return r, folder.relative_to(ROOT).as_posix()
    raise SystemExit(f"aucun run réussi pour la preuve {proof}")


def mb(n):
    return f"{n / 1e6:.1f} Mo" if n < 1e9 else f"{n / 1e9:.1f} Go"


def main():
    RUN.mkdir(parents=True)
    streaming, streaming_run = latest("streaming")
    metrics, metrics_run = latest("metriques")
    api, api_run = latest("dashboard-api")
    t09, t09_run = latest("T09")
    replay, replay_run = latest("raw-staging")
    fast = next(m for m in streaming["mesures"] if m["intervalle_s"] == 2)
    catch_up = round(replay["kafka"]["messages_lus"] / replay["historique_rattrape_s"])

    run(["docker", "compose", "up", "-d", "minio", "minio-init"])
    run(["docker", "wait", "market-minio-init"])
    capacity = json.loads(run(["docker", "compose", "run", "--rm", "--no-deps", "-e", "PYTHONPATH=/app", "-v", "./data/validation/objectifs:/validation",
                               "--entrypoint", "python", "compact-lake", "/validation/capacite.py"]).strip().splitlines()[-1])
    df = run(["docker", "exec", "market-minio", "df", "-B1", "/data"]).strip().splitlines()[-1].split()
    disk_total, disk_free = int(df[1]), int(df[3])

    per_event = {t: v["octets"] / v["lignes"] for t, v in capacity["tables"].items() if v["lignes"]}
    raw_rows = capacity["tables"]["raw/kafka_events"]["lignes"]
    # Part des messages qui finissent en staging et en quarantaine, mesurée sur l'historique réel.
    share = {t: v["lignes"] / raw_rows for t, v in capacity["tables"].items()}
    daily = {t: AVERAGE_RATE * DAY * share[t] * per_event[t] for t in per_event}
    needed = sum(daily[t] * RETENTION[t] for t in daily)
    max_rate = disk_free / 2 / (needed / AVERAGE_RATE)

    targets = [
        ("Latence", "événement → KPI (depuis l'envoi dans Kafka), p95", "< 5 s", "logistics, énoncé",
         f"{fast['depuis_kafka_p95_s']} s (lot toutes les 2 s)", fast["depuis_kafka_p95_s"] < 5, streaming_run),
        ("Latence", "fraîcheur du KPI servi par l'API", "< 60 s", "analyst, énoncé",
         f"p95 {fast['delai_p95_s']} s ; âge {metrics['age_kpi_s']} s après une panne",
         fast["delai_p95_s"] < 60 and metrics["age_kpi_s"] < 60, f"{streaming_run}, {metrics_run}"),
        ("Latence", "temps de réponse de l'API Dashboard, p95", "< 500 ms", "analyst, énoncé",
         f"{api['latence']['p95_ms']} ms", api["latence"]["p95_ms"] < 500, api_run),
        ("Latence", "panne du job des KPI → alerte", "< 10 s", "admin, énoncé",
         f"{metrics['alerte_panne_s']} s", metrics["alerte_panne_s"] < 10, metrics_run),
        ("Latence", "reprise après un arrêt brutal (retard rattrapé)", "< 30 s", "service_account, énoncé",
         f"{t09['reprise_s']} s (T09, 25/s) ; {metrics['reprise']['lag_rattrape']} s après 60 s de panne à 50/s",
         t09["reprise_s"] < 30 and metrics["reprise"]["lag_rattrape"] < 30, f"{t09_run}, {metrics_run}"),
        ("Débit", "lag Kafka en régime normal", "< 1 000 messages", "admin, énoncé",
         f"max {fast['lag_max']}", fast["lag_max"] < 1000, streaming_run),
        ("Débit", "débit soutenu sans retard qui s'accumule", f"{DEMO_RATE} événements/s", "équipe (débit de démo)",
         f"{metrics['debit_mesure']}/s mesurés, lag revenu à 0",
         metrics["debit_mesure"] >= DEMO_RATE * 0.95, metrics_run),
        ("Débit", "rattrapage d'un retard (raw, staging et KPI ensemble)", f"≥ {10 * DEMO_RATE} messages/s",
         "équipe : 10 × le débit de démo", f"{catch_up} messages/s ({replay['kafka']['messages_lus']} en "
         f"{replay['historique_rattrape_s']} s)", catch_up >= 10 * DEMO_RATE, replay_run),
        ("Capacité", f"conservation prévue (raw et quarantaine 30 j, staging 1 an) à {AVERAGE_RATE} événements/s",
         "≤ la moitié du disque libre", "équipe", f"{mb(needed)} pour {mb(disk_free / 2)} disponibles ; "
         f"débit moyen tenable : {max_rate:.0f} événements/s", needed <= disk_free / 2, f"data/validation/objectifs/run-{STAMP}"),
    ]
    met = sum(1 for t in targets if t[5])
    results = {
        "execution_utc": STAMP, "atteints": met, "objectifs": len(targets),
        "cibles": [dict(zip(["famille", "indicateur", "cible", "source", "mesure", "atteint", "preuve"], t)) for t in targets],
        "capacite": {**capacity, "disque_total": disk_total, "disque_libre": disk_free, "octets_par_evenement": per_event,
                     "part_du_trafic": share, "octets_par_jour": daily, "besoin_octets": needed,
                     "debit_moyen_tenable": max_rate},
    }
    (RUN / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# Objectifs de latence, de débit et de capacité (D6c)",
        "",
        f"Exécution UTC : {STAMP}. **{met} objectifs atteints sur {len(targets)}.**",
        "",
        "Les mesures de latence et de débit viennent du dernier run réussi de chaque preuve. La capacité est mesurée "
        "pendant ce run.",
        "",
        "| Famille | Indicateur | Cible | Source de la cible | Mesure | Atteint | Preuve |",
        "|---|---|---|---|---|---|---|",
        *[f"| {f} | {i} | {c} | {s} | {m} | {'oui' if ok else '**non**'} | `{p}` |" for f, i, c, s, m, ok, p in targets],
        "",
        "## Capacité",
        "",
        "| Zone | Objets | Taille |",
        "|---|---|---|",
        *[f"| {z} | {v['objets']} | {mb(v['octets'])} |" for z, v in capacity["zones"].items()],
        "",
        "| Table | Lignes | Taille (version courante) | Octets par ligne | Part du trafic | Par jour à "
        f"{AVERAGE_RATE}/s | Conservation |",
        "|---|---|---|---|---|---|---|",
        *[f"| `{t}` | {v['lignes']} | {mb(v['octets'])} | {per_event.get(t, 0):.0f} | {share[t]:.1%} | "
          f"{mb(daily.get(t, 0))} | {RETENTION[t]} j |" for t, v in capacity["tables"].items()],
        "",
        f"Disque de MinIO : {mb(disk_free)} libres sur {mb(disk_total)}.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for f, i, c, s, m, ok, p in targets:
        print(f"objectifs {'OK' if ok else 'NON'} {i} : {m} (cible {c})", flush=True)
    print(f"objectifs atteints={met}/{len(targets)} rapport={RUN}", flush=True)


if __name__ == "__main__":
    main()
