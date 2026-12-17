"""D6a : droits par zone du lake. Chaque compte n'a que les accès de son étape du pipeline.

Lancer depuis la racine du dépôt : python data/validation/lake-acces/validate.py
Prérequis : Docker Desktop, MINIO_ROOT_USER, MINIO_ROOT_PASSWORD et les LAKE_*_SECRET dans l'environnement ou dans .env.
Kafka n'est pas nécessaire. Les droits attendus ci-dessous sont écrits indépendamment des politiques de
data/minio/policies : une politique trop large ou trop étroite fait échouer la preuve.
"""
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
RUN = OUT / f"run-{STAMP}"

ZONES = ["raw", "staging", "curated", "consumption", "checkpoints"]
PATHS = ["raw/kafka_events", "raw/olist", "staging/events", "staging/olist", "curated/olist", "curated/events",
         "consumption/orders_per_minute", "consumption/alerts", "consumption/warehouse_fill",
         "consumption/payment_failures", "consumption/payment_peaks", "consumption/cart_sessions",
         "consumption/olist_quality", "consumption/olist_sales_daily", "consumption/sales_daily",
         "consumption/data_catalog", "consumption/features/olist_products", "consumption/reco/olist_evaluation",
         "checkpoints/orders_per_minute"]
# L = lire, E = écrire, S = supprimer. Le préfixe le plus long l'emporte ; rien = aucun accès.
RIGHTS = {
    "lake-ingest": {"raw": "LES", "checkpoints": "LES"},
    "lake-staging": {"raw": "L", "staging": "LES", "consumption/olist_quality": "LES", "checkpoints": "LES"},
    "lake-curated": {"staging": "L", "curated": "LES", "consumption/olist_sales_daily": "LES",
                     "consumption/sales_daily": "LES"},
    "lake-streaming": {"consumption/orders_per_minute": "LES", "consumption/alerts": "LES",
                       "consumption/warehouse_fill": "LES", "consumption/payment_failures": "LES",
                       "consumption/payment_peaks": "LES", "consumption/cart_sessions": "LES", "checkpoints": "LES"},
    "lake-api": {"consumption": "L"},
    "lake-exporter": {"checkpoints": "L"},
    "lake-maintenance": {z: "LES" for z in ZONES},
    "analyst": {"curated": "L", "consumption": "L"},
    "lake-features": {"curated": "L", "consumption/features": "LES", "consumption/reco": "LES"},
}
SECRETS = {name: f"LAKE_{name.removeprefix('lake-').upper()}_SECRET" for name in RIGHTS}
SERVICES = {
    "ingest-raw": "lake-ingest", "load-olist": "lake-ingest", "load-catalog": "lake-ingest",
    "stage-events": "lake-staging", "stage-olist": "lake-staging", "stage-catalog": "lake-staging",
    "quality-olist": "lake-staging", "curate-olist": "lake-curated",
    "curate-events": "lake-curated",
    "spark-orders": "lake-streaming", "spark-alerts": "lake-streaming", "spark-payments": "lake-streaming",
    "payment-failures": "lake-streaming",
    "dashboard-api": "lake-api",
    "data-exporter": "lake-exporter", "compact-lake": "lake-maintenance", "build-catalog": "lake-maintenance",
    "purge-lake": "lake-maintenance", "features-olist": "lake-features", "reco-olist": "lake-features",
    "reco-aquasave": "lake-features",
}

API_CHECK = """
import json
from deltalake import DeltaTable
from app.core.config import storage_options
out = {}
for uri in ("s3://consumption/orders_per_minute", "s3://raw/kafka_events"):
    try:
        out[uri] = DeltaTable(uri, storage_options=storage_options(uri)).to_pyarrow_table().num_rows
    except Exception as e:
        out[uri] = "refusé" if "403" in str(e) or "Forbidden" in str(e) else str(e)[:300]
print(json.dumps(out))
"""

SPARK_CHECK = """
import json, sys
from spark import spark_session
spark = spark_session("preuve-acces")
spark.sparkContext.setLogLevel("ERROR")
out = {}
for zone in ("consumption", "curated"):
    path = f"s3a://{zone}/preuve-acces/{sys.argv[1]}/kpi"
    try:
        spark.range(3).write.format("delta").save(path)
        out[zone] = spark.read.format("delta").load(path).count()
    except Exception as e:
        out[zone] = "refusé" if "403" in str(e) or "AccessDenied" in str(e) else str(e)[:300]
print(json.dumps(out))
"""

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())
STEPS = []


def redact(text):
    for key in ["MINIO_ROOT_PASSWORD", *SECRETS.values()]:
        if ENV.get(key):
            text = text.replace(ENV[key], "<secret masqué>")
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


def last_json(text):
    return json.loads(text.strip().splitlines()[-1])


def expected(account, path):
    keys = [k for k in RIGHTS[account] if path == k or path.startswith(k + "/")]
    return RIGHTS[account][max(keys, key=len)] if keys else ""


def service_accounts(config):
    leaks, accounts = [], {}
    for name, svc in config["services"].items():
        env = svc.get("environment") or {}
        if name not in ("minio", "minio-init") and (
                any(k.startswith("MINIO_ROOT") for k in env) or ENV["MINIO_ROOT_PASSWORD"] in env.values()):
            leaks.append(name)
        if "MINIO_ACCESS_KEY" in env:
            accounts[name] = env["MINIO_ACCESS_KEY"]
    return leaks, accounts


def main():
    missing = [k for k in ["MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD", *SECRETS.values()] if not ENV.get(k)]
    if missing:
        raise SystemExit(f"variables manquantes (environnement ou .env) : {', '.join(missing)}")
    RUN.mkdir(parents=True)
    compose = ["docker", "compose"]
    minio_was_up = bool(subprocess.run(compose + ["ps", "-q", "minio"], cwd=ROOT, env=ENV, capture_output=True,
                                       text=True).stdout.strip())

    run("build", compose + ["build", "spark-orders", "dashboard-api"])
    run("minio", compose + ["up", "-d", "minio", "minio-init"])
    init_code = int(run("comptes", ["docker", "wait", "market-minio-init"]).strip())
    run("journal-comptes", ["docker", "logs", "market-minio-init"])

    leaks, accounts = service_accounts(json.loads(run("config", compose + ["--profile", "batch", "config", "--format", "json"])))
    api = last_json(run("api", compose + ["run", "--rm", "--no-deps", "dashboard-api", "python", "-c", API_CHECK]))
    job = last_json(run("job-flux", compose + ["run", "--rm", "--no-deps", "spark-orders", "python", "-c", SPARK_CHECK, STAMP]))
    found = last_json(run("matrice", compose + [
        "run", "--rm", "--no-deps", "-v", "./data/validation/lake-acces:/validation",
        "-e", "MINIO_ROOT_USER", "-e", "MINIO_ROOT_PASSWORD", *[f for v in SECRETS.values() for f in ("-e", v)],
        "--entrypoint", "python", "compact-lake", "/validation/check.py", STAMP, json.dumps(PATHS), json.dumps(SECRETS)]))

    if not minio_was_up:
        run("arret", compose + ["stop", "minio"], check=False)

    gaps = [{"compte": a, "chemin": p, "attendu": expected(a, p), "obtenu": got}
            for a, row in found["objets"].items() for p, got in row.items() if got != expected(a, p)]
    list_gaps = [{"compte": a, "bucket": b, "attendu": b in {k.split("/")[0] for k in RIGHTS[a]}, "obtenu": ok}
                 for a, row in found["listes"].items() for b, ok in row.items()
                 if ok != (b in {k.split("/")[0] for k in RIGHTS[a]})]
    tests = sum(len(row) * 3 for row in found["objets"].values()) + sum(len(row) for row in found["listes"].values())
    orders_rows = api["s3://consumption/orders_per_minute"]
    checks = [
        (f"minio-init crée les {len(RIGHTS)} comptes et leurs politiques", init_code == 0),
        ("aucun service, à part minio et minio-init, ne reçoit le compte root", not leaks),
        ("chaque service du lake utilise le compte prévu", accounts == SERVICES),
        (f"lecture, écriture et suppression conformes au tableau ({len(RIGHTS)} comptes, {len(PATHS)} chemins)", not gaps),
        ("listes des buckets conformes au tableau", not list_gaps),
        ("sans compte : liste, lecture et écriture refusées (403)", set(found["anonyme"].values()) == {403}),
        ("l'API Dashboard lit son KPI et se voit refuser la zone raw",
         isinstance(orders_rows, int) and api["s3://raw/kafka_events"] == "refusé"),
        ("un job de flux écrit une table Delta en consumption et se voit refuser curated",
         job == {"consumption": 3, "curated": "refusé"}),
        ("aucun objet témoin laissé dans le lake", found["temoins_restants"] == 0),
    ]
    state = "OK" if all(ok for _, ok in checks) else "ECHEC"
    results = {
        "execution_utc": STAMP, "etat": state, "controles": [{"controle": c, "ok": ok} for c, ok in checks],
        "tests_elementaires": tests, "ecarts": gaps, "ecarts_listes": list_gaps, "fuites_root": leaks,
        "comptes_des_services": accounts, "api": api, "job_flux": job, "attendu": RIGHTS, **found, "etapes": STEPS,
    }
    (RUN / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    write_report(results, checks)
    for c, ok in checks:
        print(f"lake-acces {'OK' if ok else 'ECHEC'} {c}", flush=True)
    print(f"lake-acces etat={state} tests={tests} ecarts={len(gaps) + len(list_gaps)} rapport={RUN}", flush=True)
    return 0 if state == "OK" else 1


def cell(account, path, got):
    want = expected(account, path)
    shown = got or "—"
    return shown if got == want else f"**{shown} (attendu {want or '—'})**"


def write_report(r, checks):
    by_service = {}
    for service, account in sorted(r["comptes_des_services"].items()):
        by_service.setdefault(account, []).append(service)
    lines = [
        "# Droits par zone du lake (D6a)",
        "",
        f"Exécution UTC : {r['execution_utc']}. Statut : **{r['etat']}**.",
        "",
        "Chaque compte tente de lire un objet témoin posé par root, d'écrire le sien puis de le supprimer, sur un chemin "
        f"de chaque table. {r['tests_elementaires']} tentatives au total, comparées à un tableau des droits écrit à part "
        "des politiques MinIO. L = lire, E = écrire, S = supprimer, — = refusé (403).",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        "| Compte | Services | " + " | ".join(f"`{p}`" for p in PATHS) + " |",
        "|---|---|" + "---|" * len(PATHS),
        *[f"| {a} | {', '.join(by_service.get(a, ['démo']))} | " + " | ".join(cell(a, p, row[p]) for p in PATHS) + " |"
          for a, row in r["objets"].items()],
        "",
        "Sans compte : " + ", ".join(f"{k} → {v}" for k, v in r["anonyme"].items()) + ".",
        "",
        f"API Dashboard (compte lake-api) : `consumption/orders_per_minute` → {r['api']['s3://consumption/orders_per_minute']} lignes, "
        f"`raw/kafka_events` → {r['api']['s3://raw/kafka_events']}.",
        f"Job de flux (compte lake-streaming) : table Delta en consumption → {r['job_flux']['consumption']} lignes, "
        f"en curated → {r['job_flux']['curated']}.",
        "",
        "Fichiers : `results.json`, un `.log` par commande (secrets masqués).",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
