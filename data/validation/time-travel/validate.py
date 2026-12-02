# Incident simulé sur le KPI Olist : une réécriture qui oublie d'exclure les commandes annulées et indisponibles.
# L'écart est trouvé en relisant la version précédente, puis la table est remise en état par RESTORE.
# Depuis la racine du dépôt, après curate-olist :
#   docker compose run --rm -e PYTHONPATH=/app -v ./data/validation/time-travel:/validation \
#     --entrypoint python curate-olist /validation/validate.py
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from delta.tables import DeltaTable
from pyspark.sql import functions as F

from curate_olist import CURATED_ROOT, DAILY_TABLE, sales_daily
from spark import spark_session

OUT = Path(__file__).resolve().parent
KPI = ["purchase_date", "category", "orders", "items", "revenue_cents", "freight_cents"]


def at(spark, **option):
    return spark.read.format("delta").options(**option).load(DAILY_TABLE)


def summary(df):
    r = df.agg(F.count(F.lit(1)).alias("lignes"), F.sum("orders").alias("commandes"),
               F.sum("revenue_cents").alias("ca_cents")).first()
    return r.asDict()


def diff(a, b):
    return a.exceptAll(b).count(), b.exceptAll(a).count()


def impacted(bad, good, n=5):
    joined = bad.alias("b").join(good.alias("g"), ["purchase_date", "category"], "left")
    delta = (F.col("b.revenue_cents") - F.coalesce(F.col("g.revenue_cents"), F.lit(0))).alias("ecart_cents")
    rows = joined.select("purchase_date", "category", delta).where("ecart_cents != 0").orderBy(F.desc("ecart_cents"))
    return [{"date": str(r.purchase_date), "categorie": r.category, "ecart_cents": r.ecart_cents} for r in rows.limit(n).collect()]


def main():
    spark = spark_session("time_travel")
    spark.sparkContext.setLogLevel("ERROR")
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    table = DeltaTable.forPath(spark, DAILY_TABLE)
    good = table.history(1).first()
    good_df = at(spark, versionAsOf=good.version)

    staging_run = good_df.agg(F.max("staging_run_ts")).first()[0]
    sales = spark.read.format("delta").load(f"{CURATED_ROOT}/sales")
    broken = sales_daily(sales.withColumn("is_sale", F.lit(True)))
    incident_at = datetime.now(timezone.utc).replace(tzinfo=None)
    broken.select("*", F.lit(staging_run).alias("staging_run_ts"), F.lit(now).alias("curated_at")) \
        .write.format("delta").mode("overwrite").save(DAILY_TABLE)
    bad = table.history(1).first()
    print(f"incident version={bad.version} ecrite", flush=True)

    try:
        bad_df = at(spark, versionAsOf=bad.version)
        before, after = summary(good_df), summary(bad_df)
        changed = diff(bad_df.select(KPI), good_df.select(KPI))
        top = impacted(bad_df, good_df)
        # Lecture « telle qu'à cette heure » : Delta prend la dernière version validée avant cet instant.
        by_time = diff(at(spark, timestampAsOf=f"{incident_at:%Y-%m-%d %H:%M:%S.%f}"), good_df)
    finally:
        start = time.perf_counter()
        table.restoreToVersion(good.version)
        restore_ms = round((time.perf_counter() - start) * 1000)
    restored = table.history(1).first()

    current = spark.read.format("delta").load(DAILY_TABLE)
    ops = [r.operation for r in table.history().where(f"version > {good.version}").orderBy("version").collect()]
    still_bad = summary(at(spark, versionAsOf=bad.version))
    checks = [
        ("l'incident se voit en comparant à la version précédente",
         f"{changed[0]} lignes du KPI changées ou ajoutées, CA {before['ca_cents']} -> {after['ca_cents']} centavos",
         after["ca_cents"] != before["ca_cents"] and changed[0] > 0),
        ("la version d'avant l'incident se lit par numéro et par date",
         f"version {good.version} et état au {incident_at:%Y-%m-%d %H:%M:%S} : écart {by_time}", by_time == (0, 0)),
        ("après RESTORE la table est identique à la version d'avant",
         f"écart ligne à ligne {diff(current, good_df)}, CA {summary(current)['ca_cents']}",
         diff(current, good_df) == (0, 0) and summary(current) == before),
        ("l'historique garde l'incident et la restauration",
         f"opérations {' -> '.join(ops)}, version {bad.version} toujours lisible (CA {still_bad['ca_cents']})",
         ops == ["WRITE", "RESTORE"] and still_bad == after),
    ]
    results = {
        "lance_le": now,
        "table": DAILY_TABLE,
        "versions": {"avant_incident": good.version, "incident": bad.version, "restauration": restored.version},
        "avant": before,
        "incident": after,
        "lignes_changees": {"incident_sans_avant": changed[0], "avant_sans_incident": changed[1]},
        "plus_impactees": top,
        "restauration_ms": restore_ms,
        "controles": [{"controle": c, "valeur": v, "etat": "OK" if ok else "ECHEC"} for c, v, ok in checks],
    }
    state = "OK" if all(ok for *_, ok in checks) else "ECHEC"

    run_dir = OUT / f"run-{now:%Y%m%dT%H%M%SZ}"
    run_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Time travel sur le KPI Olist",
        "",
        f"Lancé le {now:%Y-%m-%d %H:%M:%S} UTC sur `{DAILY_TABLE}`. État : **{state}**.",
        "",
        "Incident simulé : le KPI est réécrit sans exclure les commandes annulées et indisponibles.",
        "",
        "| | Version | Lignes | Commandes | CA (centavos) |",
        "|---|---|---|---|---|",
        f"| Avant l'incident | {good.version} | {before['lignes']} | {before['commandes']} | {before['ca_cents']} |",
        f"| Incident | {bad.version} | {after['lignes']} | {after['commandes']} | {after['ca_cents']} |",
        f"| Après RESTORE | {restored.version} | {summary(current)['lignes']} | {summary(current)['commandes']} | "
        f"{summary(current)['ca_cents']} |",
        "",
        f"RESTORE en {restore_ms} ms.",
        "",
        "## Couples date et catégorie les plus touchés",
        "",
        "| Date | Catégorie | Écart (centavos) |",
        "|---|---|---|",
        *[f"| {t['date']} | {t['categorie']} | {t['ecart_cents']} |" for t in top],
        "",
        "## Contrôles",
        "",
        "| Contrôle | Valeur | État |",
        "|---|---|---|",
        *[f"| {c['controle']} | {c['valeur']} | {c['etat']} |" for c in results["controles"]],
    ]
    (run_dir / "rapport.md").write_text("\n".join(lines), encoding="utf-8")
    (run_dir / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    for c in results["controles"]:
        print(f"time travel {c['etat']} {c['controle']} : {c['valeur']}", flush=True)
    print(f"time travel etat={state} restauration_ms={restore_ms} rapport={run_dir}", flush=True)
    spark.stop()
    return 0 if state == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())
