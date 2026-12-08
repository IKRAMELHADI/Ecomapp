"""E1 : feature store Olist. Les tables de variables sont égales à un recalcul indépendant depuis les CSV, un job qui
voit un jour de trop est détecté, et l'API Dashboard lit les variables d'un produit avec son propre compte.

Lancer depuis la racine du dépôt : python data/validation/features/validate.py
Prérequis : Docker Desktop, Olist chargé jusqu'en curated (curate-olist), les CSV dans data/raw/olist, le .env rempli
(LAKE_FEATURES_SECRET, LAKE_API_SECRET), et MINIO_ROOT_USER, MINIO_ROOT_PASSWORD dans l'environnement ou dans .env.
Kafka n'est pas nécessaire.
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
TARGET_P95_MS = 500
JOB_CHECKS = 6

# Lecture en ligne, comme le fera l'API : tables ouvertes une fois, puis les variables et les co-achats d'un produit.
API_READ = """
import json, random, statistics, time
import pyarrow.compute as pc
from deltalake import DeltaTable
from app.core.config import storage_options

def open_table(uri):
    start = time.perf_counter()
    dt = DeltaTable(uri, storage_options=storage_options(uri))
    return dt, dt.to_pyarrow_dataset(), round((time.perf_counter() - start) * 1000, 1)

products, pdata, open_products = open_table("s3://consumption/features/olist_products")
pairs, cdata, open_pairs = open_table("s3://consumption/features/olist_copurchase")
last = pc.max(pdata.to_table(columns=["as_of"])["as_of"])
ids = pdata.to_table(columns=["product_id"], filter=pc.field("as_of") == last)["product_id"].to_pylist()
random.seed(0)
times, with_pairs, example = [], 0, None
for pid in random.sample(ids, 200):
    start = time.perf_counter()
    row = pdata.to_table(filter=(pc.field("as_of") == last) & (pc.field("product_id") == pid)).to_pylist()
    near = cdata.to_table(filter=(pc.field("as_of") == last) & (pc.field("product_id") == pid)).sort_by(
        [("orders", "descending")]).to_pylist()
    times.append((time.perf_counter() - start) * 1000)
    with_pairs += bool(near)
    if near and example is None:
        example = {"produit": row[0], "co_achats": near[:3]}
times.sort()
print(json.dumps({
    "versions": {"olist_products": products.version(), "olist_copurchase": pairs.version()},
    "ouverture_ms": {"olist_products": open_products, "olist_copurchase": open_pairs},
    "instantane": last.as_py().isoformat(), "lectures": len(times), "produits_avec_co_achat": with_pairs,
    "p50_ms": round(statistics.median(times), 1), "p95_ms": round(times[int(len(times) * 0.95) - 1], 1),
    "max_ms": round(times[-1], 1), "exemple": example,
}, default=str))
"""

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())
STEPS = []


def run(key, cmd, check=True):
    start = time.perf_counter()
    p = subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    seconds = round(time.perf_counter() - start, 1)
    shown = " ".join(c if len(c) < 200 else "<script python>" for c in cmd)
    (RUN / f"{len(STEPS) + 1:02d}-{key}.log").write_text(
        f"Commande : {shown}\nCode : {p.returncode}\nDurée : {seconds} s\nSTDOUT :\n{p.stdout}\nSTDERR :\n{p.stderr}",
        encoding="utf-8",
    )
    STEPS.append({"etape": key, "code": p.returncode, "secondes": seconds})
    print(f"{key} : code {p.returncode} en {seconds} s", flush=True)
    if check and p.returncode != 0:
        raise SystemExit(f"{key} en échec, voir {RUN}")
    return p.stdout


def last_json(text):
    return json.loads(text.strip().splitlines()[-1])


def identical(c):
    return c["absentes"] == c["en_trop"] == c["differentes"] == 0


def main():
    missing = [k for k in ["MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD", "LAKE_FEATURES_SECRET", "LAKE_API_SECRET"] if not ENV.get(k)]
    if missing:
        raise SystemExit(f"variables manquantes (environnement ou .env) : {', '.join(missing)}")
    RUN.mkdir(parents=True)
    compose = ["docker", "compose"]
    minio_was_up = bool(subprocess.run(compose + ["ps", "-q", "minio"], cwd=ROOT, env=ENV, capture_output=True,
                                       text=True).stdout.strip())

    run("build", compose + ["build", "features-olist", "dashboard-api"])
    run("minio", compose + ["up", "-d", "minio", "minio-init"])
    run("comptes", ["docker", "wait", "market-minio-init"])
    job_log = run("job", compose + ["run", "--rm", "features-olist"], check=False)
    found = last_json(run("recalcul", compose + [
        "run", "--rm", "-e", "PYTHONPATH=/app", "-v", "./data/validation/features:/validation",
        "-v", "./data/raw/olist:/olist:ro", "--entrypoint", "python", "features-olist", "/validation/check.py"]))
    api = last_json(run("lecture-api", compose + ["run", "--rm", "--no-deps", "dashboard-api", "python", "-c", API_READ]))

    if not minio_was_up:
        run("arret", compose + ["stop", "minio"], check=False)

    job_lines = [line for line in job_log.splitlines() if line.startswith("features ")]
    job_ok = STEPS[3]["code"] == 0 and sum(line.startswith("features OK") for line in job_lines) == JOB_CHECKS
    leak = found["contre_epreuve"]
    checks = [
        (f"le job features-olist passe ses {JOB_CHECKS} contrôles", job_ok),
        (f"olist_products identique au recalcul depuis les CSV ({found['produits']['attendues']} lignes, "
         f"{len(found['instantanes'])} instantanés)", identical(found["produits"])),
        (f"olist_copurchase identique au recalcul depuis les CSV ({found['paires']['attendues']} lignes)",
         identical(found["paires"])),
        ("contre-épreuve : des instantanés qui voient un jour de trop sont détectés",
         not identical(leak["produits"]) and not identical(leak["paires"])),
        (f"l'API Dashboard (compte lake-api) lit les variables et les co-achats d'un produit, p95 < {TARGET_P95_MS} ms",
         api["p95_ms"] < TARGET_P95_MS),
    ]
    state = "OK" if all(ok for _, ok in checks) else "ECHEC"
    results = {"execution_utc": STAMP, "etat": state, "controles": [{"controle": c, "ok": ok} for c, ok in checks],
               "job": job_lines, "recalcul": found, "lecture_api": api, "etapes": STEPS}
    (RUN / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    write_report(results, checks)
    for c, ok in checks:
        print(f"features {'OK' if ok else 'ECHEC'} {c}", flush=True)
    print(f"features etat={state} rapport={RUN}", flush=True)
    return 0 if state == "OK" else 1


def comparison(name, c):
    return (f"| {name} | {c['attendues']} | {c['lake']} | {c['absentes']} | {c['en_trop']} | {c['differentes']} |")


def write_report(r, checks):
    found, api = r["recalcul"], r["lecture_api"]
    leak = found["contre_epreuve"]
    lines = [
        "# Feature store Olist (E1)",
        "",
        f"Exécution UTC : {r['execution_utc']}. Statut : **{r['etat']}**.",
        "",
        "Les deux tables de variables sont recalculées depuis les CSV d'origine, en Python pur, avec une copie "
        "indépendante des règles (ventes, UTC, centavos, instantanés au 1er du mois), puis comparées ligne à ligne.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        f"Source : {found['commandes_ventes']} commandes vendues, {found['lignes_commande_produit']} lignes "
        f"(commande, produit). {len(found['instantanes'])} instantanés, du {found['instantanes'][0]} au "
        f"{found['instantanes'][-1]}.",
        "",
        "| Table | Recalcul | Lake | Absentes | En trop | Différentes |",
        "|---|---|---|---|---|---|",
        comparison("`olist_products`", found["produits"]),
        comparison("`olist_copurchase`", found["paires"]),
        comparison("contre-épreuve, `olist_products`", leak["produits"]),
        comparison("contre-épreuve, `olist_copurchase`", leak["paires"]),
        "",
        "Contre-épreuve : les fonctions du job, avec des instantanés calculés au 2 du mois mais datés du 1er, "
        "c'est-à-dire qui voient un jour de ventes futures.",
        "",
        "| Coupure de l'évaluation | Produits | Paires | Produits avec au moins un co-achat |",
        "|---|---|---|---|",
        *[f"| {d} | {c['produits']} | {c['paires']} | {c['produits_avec_co_achat']} |" for d, c in found["coupures"].items()],
        "",
        f"Exemple ({found['exemple']['cle']}) : lake {found['exemple']['lake']}, recalcul {found['exemple']['recalcul']}.",
        "",
        f"Lecture en ligne par le compte de l'API (instantané {api['instantane']}, {api['lectures']} produits tirés au "
        f"hasard, tables ouvertes une fois) : p50 {api['p50_ms']} ms, p95 {api['p95_ms']} ms, max {api['max_ms']} ms. "
        f"Ouverture des tables : {api['ouverture_ms']}. Versions lues : {api['versions']}. "
        f"{api['produits_avec_co_achat']} produits sur {api['lectures']} ont au moins un co-achat.",
        "",
        f"Exemple servi : {api['exemple']}.",
        "",
        "Durées : " + ", ".join(f"{s['etape']} {s['secondes']} s" for s in r["etapes"]) + ".",
        "",
        "Fichiers : `results.json`, un `.log` par commande.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
