"""E2 : modèle de recommandation Olist. L'évaluation, la décision et les recommandations servies sont égales à un
recalcul indépendant depuis les CSV, et un modèle qui voit le début de la période de test est détecté.

Lancer depuis la racine du dépôt : python data/validation/reco/validate.py
Prérequis : Docker Desktop, Olist chargé jusqu'en curated (curate-olist), les CSV dans data/raw/olist, le .env rempli
(LAKE_FEATURES_SECRET), et MINIO_ROOT_USER, MINIO_ROOT_PASSWORD dans l'environnement ou dans .env.
Kafka n'est pas nécessaire. Le feature store est recalculé au début (features-olist).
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
JOB_CHECKS = 7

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
    (RUN / f"{len(STEPS) + 1:02d}-{key}.log").write_text(
        f"Commande : {' '.join(cmd)}\nCode : {p.returncode}\nDurée : {seconds} s\nSTDOUT :\n{p.stdout}\nSTDERR :\n{p.stderr}",
        encoding="utf-8",
    )
    STEPS.append({"etape": key, "code": p.returncode, "secondes": seconds})
    print(f"{key} : code {p.returncode} en {seconds} s", flush=True)
    if check and p.returncode != 0:
        raise SystemExit(f"{key} en échec, voir {RUN}")
    return p.stdout


def identical(c):
    return c["absentes"] == c["en_trop"] == c["differentes"] == 0


def main():
    missing = [k for k in ["MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD", "LAKE_FEATURES_SECRET"] if not ENV.get(k)]
    if missing:
        raise SystemExit(f"variables manquantes (environnement ou .env) : {', '.join(missing)}")
    RUN.mkdir(parents=True)
    compose = ["docker", "compose"]
    minio_was_up = bool(subprocess.run(compose + ["ps", "-q", "minio"], cwd=ROOT, env=ENV, capture_output=True,
                                       text=True).stdout.strip())

    run("build", compose + ["build", "reco-olist"])
    run("minio", compose + ["up", "-d", "minio", "minio-init"])
    run("comptes", ["docker", "wait", "market-minio-init"])
    run("features", compose + ["run", "--rm", "features-olist"])
    job_log = run("job", compose + ["run", "--rm", "reco-olist"], check=False)
    job_code = STEPS[-1]["code"]
    found = json.loads(run("recalcul", compose + [
        "run", "--rm", "-e", "PYTHONPATH=/app:/validation", "-v", "./data/validation:/validation:ro",
        "-v", "./data/raw/olist:/olist:ro", "--entrypoint", "python", "reco-olist", "/validation/reco/check.py",
    ]).strip().splitlines()[-1])

    if not minio_was_up:
        run("arret", compose + ["stop", "minio"], check=False)

    job_lines = [line for line in job_log.splitlines() if line.startswith("reco ")]
    job_ok = job_code == 0 and sum(line.startswith("reco OK") for line in job_lines) == JOB_CHECKS
    window_line = next((line for line in job_lines if line.startswith("reco fenêtre")), "")
    served = [found["modele_servi"], found["fenetre"], found["instantane"]]
    leak = found["contre_epreuve"]
    inflated = all(v["fuite"] > v["honnete"] for key, v in found["gonflement"].items() if key.endswith("cascade"))
    checks = [
        (f"le job reco-olist passe ses {JOB_CHECKS} contrôles", job_ok),
        (f"fenêtre de popularité identique au recalcul ({found['fenetre']} j, choisie à la première coupure)",
         window_line.startswith(f"reco fenêtre de popularité {found['fenetre']} j")),
        (f"olist_evaluation identique au recalcul ({found['evaluation']['attendues']} lignes : 3 modèles, "
         f"2 coupures, k = 4 et 10)", identical(found["evaluation"])),
        (f"modèle servi identique à la règle de décision recalculée ({found['modele_servi']})",
         found["servi_lake"] == [served]),
        (f"olist_recommendations identique au recalcul ({found['recommandations']['attendues']} lignes)",
         identical(found["recommandations"])),
        ("contre-épreuve : un modèle qui lit l'instantané du mois suivant est détecté et paraît meilleur",
         not identical(leak) and inflated),
    ]
    state = "OK" if all(ok for _, ok in checks) else "ECHEC"
    results = {"execution_utc": STAMP, "etat": state, "controles": [{"controle": c, "ok": ok} for c, ok in checks],
               "job": job_lines, "recalcul": found, "etapes": STEPS}
    (RUN / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    write_report(results, checks)
    for c, ok in checks:
        print(f"reco {'OK' if ok else 'ECHEC'} {c}", flush=True)
    print(f"reco etat={state} rapport={RUN}", flush=True)
    return 0 if state == "OK" else 1


def pct(x, digits=1):
    return f"{x * 100:.{digits}f} %".replace(".", ",")


def comparison(name, c):
    return f"| {name} | {c['attendues']} | {c['lake']} | {c['absentes']} | {c['en_trop']} | {c['differentes']} |"


def write_report(r, checks):
    found = r["recalcul"]
    res = found["resultats"]
    lines = [
        "# Modèle de recommandation Olist (E2)",
        "",
        f"Exécution UTC : {r['execution_utc']}. Statut : **{r['etat']}**.",
        "",
        "Sur la fiche d'un produit, on propose des produits ; c'est réussi si l'un d'eux fait partie de la même "
        "commande. L'évaluation est recalculée depuis les CSV d'origine, en Python pur, avec une copie indépendante "
        "des règles, puis comparée à la table du lake, comme la décision et les recommandations servies.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        "Cas de test : " + ", ".join(f"{n} à la coupure du {c}" for c, n in found["cas"].items())
        + " (produits consultés dans les commandes d'au moins deux produits, trois mois après chaque coupure). "
        "Réussites à 4 produits de la popularité à la première coupure, selon la fenêtre : "
        + ", ".join(f"{w} jours : {n}" for w, n in found["fenetres_essayees"].items())
        + f". Fenêtre retenue : {found['fenetre']} jours.",
        "",
        "| Coupure | Modèle | k | Cas | Réussite | Intervalle à 95 % | Même catégorie | Couverture | Inatteignables | Bat la popularité |",
        "|---|---|---|---|---|---|---|---|---|---|",
        *[f"| {key.split()[0]} | {key.split()[1]} | {key.split()[2][2:]} | {v['cases']} | {pct(v['hit_rate'])} | "
          f"{pct(v['ci_low'])} à {pct(v['ci_high'])} | {pct(v['category_hit_rate'])} | {pct(v['coverage'], 2)} | "
          f"{v['unreachable']} | {'—' if v['beats_popularity'] is None else 'oui' if v['beats_popularity'] else 'non'} |"
          for key, v in sorted(res.items(), key=lambda kv: (int(kv[0].split('=')[1]), kv[0]))],
        "",
        f"Modèle servi : **{found['modele_servi']}** (règle : battre la popularité aux deux coupures, sans recouvrement "
        f"des intervalles ; sinon la popularité). Instantané servi : {found['instantane']}.",
        "",
        "| Table | Recalcul | Lake | Absentes | En trop | Différentes |",
        "|---|---|---|---|---|---|",
        comparison("`olist_evaluation`", found["evaluation"]),
        comparison("`olist_recommendations`", found["recommandations"]),
        comparison("contre-épreuve, évaluation", found["contre_epreuve"]),
        "",
        "Contre-épreuve : les fonctions du job, avec l'instantané du mois qui suit chaque coupure. Le modèle voit alors "
        "le premier mois de la période de test, et paraît meilleur qu'il n'est :",
        "",
        "| Coupure et modèle | Réussite honnête à 4 | Avec un mois de fuite |",
        "|---|---|---|",
        *[f"| {key} | {pct(v['honnete'])} | {pct(v['fuite'])} |" for key, v in found["gonflement"].items()],
        "",
        f"Exemple servi, produit `{found['exemple']['produit']}` ({found['exemple']['categorie']}) :",
        "",
        "| Rang | Produit | Raison | Catégorie |",
        "|---|---|---|---|",
        *[f"| {i} | `{p}` | {reason} | {cat} |" for i, (p, reason, cat) in enumerate(found["exemple"]["recommandations"], 1)],
        "",
        "Durées : " + ", ".join(f"{s['etape']} {s['secondes']} s" for s in r["etapes"]) + ".",
        "",
        "Fichiers : `results.json`, un `.log` par commande.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
