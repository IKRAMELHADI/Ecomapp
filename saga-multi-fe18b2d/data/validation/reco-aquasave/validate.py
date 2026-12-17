"""E6 : recommandations AquaSave par similarité des fiches produit. Les listes, les variables et les vecteurs du lake
sont égaux à un recalcul indépendant depuis le fichier du catalogue, les voisins sont plus souvent de la même catégorie
qu'au hasard, et l'API sert ces listes.

Lancer depuis la racine du dépôt : python data/validation/reco-aquasave/validate.py
Prérequis : Docker Desktop, le catalogue en zone curated (load-catalog, stage-catalog, curate-events), le .env rempli
(LAKE_FEATURES_SECRET, LAKE_API_SECRET), et MINIO_ROOT_USER, MINIO_ROOT_PASSWORD dans l'environnement ou dans .env.
Kafka n'est pas nécessaire. Environ une minute.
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
JOB_CHECKS = 6
TARGET_P95_MS = 500

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())
STEPS = []

# Dans l'image de l'API, avec son compte lake-api : la vraie route, lue cinq fois par produit.
API_CHECK = """
import json, os, time
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
served, times = {}, []
for n in range(5):
    for p in json.loads(os.environ["PRODUCTS"]):
        start = time.perf_counter()
        r = client.get("/v1/recommendations", params={"product_id": p, "limit": 4})
        times.append((time.perf_counter() - start) * 1000)
        served[p] = [r.status_code, [(x["product_id"], x["reason"]) for x in r.json().get("recommendations", [])]]
r = client.get("/v1/recommendations", params={"limit": 4})
visitor = [r.status_code, [(x["product_id"], x["reason"]) for x in r.json().get("recommendations", [])]]
times.sort()
print(json.dumps({"servies": served, "sans_produit": visitor, "appels": len(times),
                  "p50_ms": round(times[len(times) // 2], 1), "p95_ms": round(times[int(len(times) * 0.95)], 1)}))
"""


def run(key, cmd, check=True, env=None):
    start = time.perf_counter()
    p = subprocess.run(cmd, cwd=ROOT, env=env or ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    seconds = round(time.perf_counter() - start, 1)
    (RUN / f"{len(STEPS) + 1:02d}-{key}.log").write_text(
        f"Commande : {' '.join(cmd)}\nCode : {p.returncode}\nDurée : {seconds} s\nSTDOUT :\n{p.stdout}\nSTDERR :\n{p.stderr}",
        encoding="utf-8",
    )
    STEPS.append({"etape": key, "code": p.returncode, "secondes": seconds})
    print(f"{key} : code {p.returncode} en {seconds} s", flush=True)
    if check and p.returncode != 0:
        raise SystemExit(f"{key} en échec, voir {RUN}")
    return p.stdout


def last_json(out):
    return json.loads(out.strip().splitlines()[-1])


def identical(c):
    return c["absentes"] == c["en_trop"] == c["differentes"] == 0


def main():
    needed = ["MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD", "LAKE_FEATURES_SECRET", "LAKE_API_SECRET"]
    missing = [k for k in needed if not ENV.get(k)]
    if missing:
        raise SystemExit(f"variables manquantes (environnement ou .env) : {', '.join(missing)}")
    RUN.mkdir(parents=True)
    compose = ["docker", "compose"]
    minio_was_up = bool(subprocess.run(compose + ["ps", "-q", "minio"], cwd=ROOT, env=ENV, capture_output=True,
                                       text=True).stdout.strip())

    run("build", compose + ["build", "reco-aquasave", "dashboard-api"])
    run("minio", compose + ["up", "-d", "minio", "minio-init"])
    run("comptes", ["docker", "wait", "market-minio-init"])
    job_log = run("job", compose + ["run", "--rm", "reco-aquasave"], check=False)
    job_code = STEPS[-1]["code"]
    found = last_json(run("recalcul", compose + [
        "run", "--rm", "-e", "PYTHONPATH=/app", "-v", "./data/validation/reco-aquasave:/validation:ro",
        "--entrypoint", "python", "reco-aquasave", "/validation/check.py"]))
    api = last_json(run("api", compose + ["run", "--rm", "--no-deps", "-e", "PRODUCTS", "dashboard-api", "python", "-c",
                                          API_CHECK], env={**ENV, "PRODUCTS": json.dumps(sorted(found["servies"], key=int))}))

    if not minio_was_up:
        run("arret", compose + ["stop", "minio"], check=False)

    job_lines = [line for line in job_log.splitlines() if line.startswith("reco ")]
    job_ok = job_code == 0 and sum(line.startswith("reco OK") for line in job_lines) == JOB_CHECKS
    expected = {p: [200, [list(x) for x in rows]] for p, rows in found["servies"].items()}
    # Sans commande confirmée, il n'y a pas de produits populaires : la route sans produit consulté répond 503.
    visitor = [200, [list(x) for x in found["sans_produit"]]] if found["sans_produit"] else [503, []]
    mixed = found["melanges"]
    checks = [
        (f"le job reco-aquasave passe ses {JOB_CHECKS} contrôles", job_ok),
        ("un seul instantané dans les tables", len(found["instantanes"]) == 1),
        (f"aquasave_recommendations identique au recalcul ({found['listes']['attendues']} lignes)",
         identical(found["listes"])),
        (f"aquasave_products identique au recalcul ({found['variables']['attendues']} produits, "
         f"{found['vendus']} vendus sur la fenêtre)", identical(found["variables"])),
        (f"textes et vecteurs identiques au recalcul depuis le fichier du catalogue ({found['vecteurs']['attendues']})",
         identical(found["vecteurs"]) and found["statuts_identiques"]),
        (f"voisins de la même catégorie : {pct(found['meme_categorie'])}, au-dessus du hasard ({pct(found['hasard'])}) "
         f"et de chacun des {mixed['essais']} mélanges de fiches (au plus {pct(mixed['max'])})",
         found["meme_categorie"] > mixed["max"] and found["meme_categorie"] > found["hasard"]),
        ("contre-épreuve : avec les fiches mélangées, les listes diffèrent de la table", not identical(found["contre_epreuve"])),
        (f"l'API sert les {len(expected)} listes du recalcul, 4 produits actifs chacune", api["servies"] == expected),
        ("sans produit consulté : les produits populaires du recalcul, ou 503 s'il n'y en a pas", api["sans_produit"] == visitor),
        (f"API : p95 < {TARGET_P95_MS} ms sur {api['appels']} appels", api["p95_ms"] < TARGET_P95_MS),
    ]
    state = "OK" if all(ok for _, ok in checks) else "ECHEC"
    results = {"execution_utc": STAMP, "etat": state, "controles": [{"controle": c, "ok": ok} for c, ok in checks],
               "job": job_lines, "recalcul": found, "api": api, "etapes": STEPS}
    (RUN / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    write_report(results, checks)
    for c, ok in checks:
        print(f"reco {'OK' if ok else 'ECHEC'} {c}", flush=True)
    print(f"reco etat={state} rapport={RUN}", flush=True)
    return 0 if state == "OK" else 1


def pct(x):
    return f"{x * 100:.1f} %".replace(".", ",")


def comparison(name, c):
    return f"| {name} | {c['attendues']} | {c['lake']} | {c['absentes']} | {c['en_trop']} | {c['differentes']} |"


def write_report(r, checks):
    found, api = r["recalcul"], r["api"]
    example, mixed = found["exemple"], found["melanges"]
    lines = [
        "# Recommandations AquaSave par similarité des fiches (E6)",
        "",
        f"Exécution UTC : {r['execution_utc']}. Statut : **{r['etat']}**.",
        "",
        "Sur une fiche produit, on propose les 4 fiches actives les plus proches par le sens (nom, description, "
        "attributs), puis les produits vendus de la même catégorie, puis les plus vendus. Les tables du lake sont "
        "comparées à un recalcul en Python pur depuis le fichier du catalogue, avec une copie indépendante des règles.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        f"Catalogue : {found['produits']} produits, {found['actifs']} actifs, {found['vendus']} vendus sur la fenêtre de "
        f"popularité. Instantané : {', '.join(found['instantanes'])}.",
        "",
        "| Table | Recalcul | Lake | Absentes | En trop | Différentes |",
        "|---|---|---|---|---|---|",
        comparison("`aquasave_recommendations`", found["listes"]),
        comparison("`aquasave_products`", found["variables"]),
        comparison("`aquasave_embeddings`", found["vecteurs"]),
        comparison("contre-épreuve, listes", found["contre_epreuve"]),
        "",
        "La catégorie n'est pas donnée au modèle. Part des 4 voisins qui sont de la même catégorie que le produit :",
        "",
        "| Cas | Même catégorie |",
        "|---|---|",
        f"| Fiches du catalogue | {pct(found['meme_categorie'])} |",
        f"| Tirage au hasard parmi les fiches actives | {pct(found['hasard'])} |",
        f"| Fiches mélangées entre produits, moyenne de {mixed['essais']} mélanges | {pct(mixed['moyenne'])} |",
        f"| Fiches mélangées entre produits, meilleur des {mixed['essais']} mélanges | {pct(mixed['max'])} |",
        "",
        f"Exemple, le produit dont le premier voisin est le plus proche : {example['produit']}, {example['nom']} "
        f"({example['categorie']}).",
        "",
        "| Rang | Produit | Nom | Catégorie | Similarité |",
        "|---|---|---|---|---|",
        *[f"| {i} | {p} | {name} | {cat} | {str(s).replace('.', ',')} |"
          for i, (p, name, cat, s) in enumerate(example["recommandations"], 1)],
        "",
        f"API : {api['appels']} appels à `GET /v1/recommendations`, p50 {str(api['p50_ms']).replace('.', ',')} ms, "
        f"p95 {str(api['p95_ms']).replace('.', ',')} ms. Sans produit consulté : code {api['sans_produit'][0]}.",
        "",
        "Limite : le recalcul utilise le même modèle d'embedding que le job. Il contrôle les règles, pas le modèle ; "
        "le modèle se juge sur la part des voisins de même catégorie.",
        "",
        "Durées : " + ", ".join(f"{s['etape']} {s['secondes']} s" for s in r["etapes"]) + ".",
        "",
        "Fichiers : `results.json`, un `.log` par commande.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
