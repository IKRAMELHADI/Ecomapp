import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from pyspark.sql import functions as F

from spark import spark_session
from stage_olist import STAGING_ROOT, TABLES

QUALITY_TABLE = os.environ.get("OLIST_QUALITY_TABLE", "s3a://consumption/olist_quality")
OUT_DIR = Path(os.environ.get("QUALITY_OUT", "/out"))

# Au-delà, la source ou les règles de staging sont à revoir avant d'utiliser la table.
MAX_QUARANTINE = 0.01
LINEAGE = ["anomalies", "ingestion_ts", "source_file", "staged_at"]

# Contrat de chaque table de staging, vérifié indépendamment des règles du job de staging.
REQUIRED = {
    "categories": ["product_category_name", "product_category_name_english"],
    "customers": ["customer_id", "customer_key", "customer_zip_code_prefix", "customer_city", "customer_state"],
    "sellers": ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"],
    "products": ["product_id"],
    "orders": ["order_id", "customer_id", "order_status", "order_purchase_ts", "order_estimated_delivery_date"],
    "order_items": ["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_ts", "price_cents",
                    "freight_cents", "currency"],
    "payments": ["order_id", "payment_sequential", "payment_type", "payment_installments", "payment_cents", "currency"],
    "reviews": ["review_id", "order_id", "review_score", "review_creation_date"],
    "geolocation": ["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng", "geolocation_city",
                    "geolocation_state"],
}


def check(table, name, ok, value, threshold):
    return {"table": table, "controle": name, "valeur": str(value), "seuil": str(threshold), "etat": "OK" if ok else "ALERTE"}


def info(table, name, value):
    return {"table": table, "controle": name, "valeur": str(value), "seuil": None, "etat": "INFO"}


def table_checks(name, bilan, staged, quarantined, key, required):
    columns = [c for c in staged.columns if c not in LINEAGE]
    # Sans clé (géolocalisation), l'unicité porte sur la ligne entière.
    key = key or columns
    stats = staged.agg(
        F.count(F.lit(1)).alias("rows"),
        F.min("staged_at").alias("first_staged"),
        F.max("staged_at").alias("last_staged"),
        F.max("ingestion_ts").alias("ingestion_ts"),
        F.max("source_file").alias("source_file"),
        *[F.sum(F.col(c).isNull().cast("long")).alias(f"null_{c}") for c in columns],
    ).first()
    distinct = staged.select(*key).distinct().count()
    nulls = {c: stats[f"null_{c}"] or 0 for c in columns}
    missing = {c: n for c, n in nulls.items() if c in required and n}
    kept = bilan["lus"] - bilan["copies"]
    rate = bilan["quarantaine"] / kept if kept else 0.0
    flagged = bilan["signalees"] / bilan["chargees"] if bilan["chargees"] else 0.0
    same_run = stats["first_staged"] == stats["last_staged"] == bilan["run_ts"]

    checks = [
        check(
            name,
            "bilan exact",
            bilan["lus"] == bilan["chargees"] + bilan["quarantaine"] + bilan["copies"],
            f"{bilan['lus']} = {bilan['chargees']} + {bilan['quarantaine']} + {bilan['copies']}",
            "lues = chargées + quarantaine + copies",
        ),
        check(name, "chargées présentes en staging", stats["rows"] == bilan["chargees"], stats["rows"], bilan["chargees"]),
        check(name, "rejets présents en quarantaine", quarantined == bilan["quarantaine"], quarantined, bilan["quarantaine"]),
        check(name, "clé unique", distinct == stats["rows"], f"{distinct} distinctes sur {stats['rows']}", "100 %"),
        check(
            name,
            "colonnes obligatoires renseignées",
            not missing,
            ", ".join(f"{c} ({n})" for c, n in missing.items()) or "aucune valeur absente",
            "aucune valeur absente",
        ),
        check(name, "taux de quarantaine", rate <= MAX_QUARANTINE, f"{rate:.4%}", f"≤ {MAX_QUARANTINE:.0%}"),
        check(name, "tables issues du même lancement", same_run, stats["last_staged"], bilan["run_ts"]),
        info(name, "taux de signalement", f"{flagged:.2%}"),
    ]
    provenance = {
        "fichier_source": stats["source_file"],
        "ingestion": stats["ingestion_ts"],
        "staging": stats["last_staged"],
    }
    optional_nulls = {c: n for c, n in nulls.items() if n and c not in required}
    return checks, optional_nulls, provenance


def cross_checks(orders, items, payments, customers):
    per_order = (
        orders.select("order_id", "order_status")
        .join(items.groupBy("order_id").agg(F.sum(F.col("price_cents") + F.col("freight_cents")).alias("items")), "order_id", "left")
        .join(payments.groupBy("order_id").agg(F.sum("payment_cents").alias("paid")), "order_id", "left")
        .withColumn("gap", F.col("paid") - F.col("items"))
    )
    # Tolérance d'un centavo, comme dans le contrôle d'Ameni (arrondis de la source).
    case = (
        F.when(F.col("items").isNull() & F.col("paid").isNull(), "ni articles ni paiement")
        .when(F.col("items").isNull(), "sans articles")
        .when(F.col("paid").isNull(), "sans paiement")
        .when(F.abs("gap") <= 1, "montants égaux")
        .when(F.col("gap") > 0, "paiement supérieur aux articles")
        .otherwise("paiement inférieur aux articles")
    )
    per_order = per_order.withColumn("cas", case).persist()
    try:
        amounts = {r.cas: r["count"] for r in per_order.groupBy("cas").count().orderBy("cas").collect()}
        median_gap = (
            per_order.where(F.col("cas").startswith("paiement"))
            .agg(F.percentile_approx(F.abs("gap"), 0.5).alias("m"))
            .first()
            .m
        )
        no_items = {
            r.order_status: r["count"]
            for r in per_order.where(F.col("cas") == "sans articles").groupBy("order_status").count().orderBy(F.desc("count")).collect()
        }
    finally:
        per_order.unpersist()

    statuses = {r.order_status: r["count"] for r in orders.groupBy("order_status").count().orderBy(F.desc("count")).collect()}
    any_null = F.lit(False)
    for c in REQUIRED["customers"]:
        any_null = any_null | F.col(c).isNull()
    return {
        "montants": amounts,
        "ecart_median_centavos": median_gap,
        "statuts": statuses,
        "statuts_sans_articles": no_items,
        "clients_avec_champ_absent": customers.where(any_null).count(),
        "commandes_client_inconnu": orders.join(customers, "customer_id", "left_anti").count(),
    }


def cross_rows(cross):
    rows = [info("croisements", f"montants : {k}", v) for k, v in cross["montants"].items()]
    rows.append(info("croisements", "écart médian des montants différents (centavos)", cross["ecart_median_centavos"]))
    rows += [info("croisements", f"statut : {k}", v) for k, v in cross["statuts"].items()]
    rows += [info("croisements", f"sans articles, statut : {k}", v) for k, v in cross["statuts_sans_articles"].items()]
    rows.append(info("croisements", "clients avec un champ absent", cross["clients_avec_champ_absent"]))
    rows.append(info("croisements", "commandes au client inconnu", cross["commandes_client_inconnu"]))
    return rows


def md_table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def render(results):
    tables = results["tables"]
    checks = [c for t in tables.values() for c in t["controles"]]
    alerts = [c for c in checks if c["etat"] == "ALERTE"]
    ok = sum(c["etat"] == "OK" for c in checks)
    cross = results["croisements"]
    out = [
        "# Rapport de qualité Olist",
        "",
        f"Généré le {results['genere_le']} à partir du staging du {results['lancement_staging']}.",
        f"État global : **{results['etat']}** ({ok} contrôles OK, {len(alerts)} en alerte).",
        "",
        "## Bilan des lignes",
        "",
        md_table(
            ["Table", "Lues", "Copies écartées", "Chargées", "Quarantaine", "Signalées"],
            [[n, t["bilan"]["lus"], t["bilan"]["copies"], t["bilan"]["chargees"], t["bilan"]["quarantaine"],
              t["bilan"]["signalees"]] for n, t in tables.items()],
        ),
        "",
        "## Contrôles",
        "",
        md_table(["Table", "Contrôle", "Valeur", "Seuil", "État"],
                 [[c["table"], c["controle"], c["valeur"], c["seuil"] or "", c["etat"]] for c in checks]),
        "",
        "## Motifs de quarantaine et d'anomalie",
        "",
        md_table(
            ["Table", "Type", "Motif", "Lignes"],
            [[n, kind, reason, count] for n, t in tables.items() for kind in ("rejets", "anomalies")
             for reason, count in t["bilan"][kind].items()],
        ),
        "",
        "## Valeurs absentes dans les colonnes facultatives",
        "",
        md_table(["Table", "Colonne", "Lignes sans valeur"],
                 [[n, c, v] for n, t in tables.items() for c, v in t["valeurs_absentes"].items()]),
        "",
        "## Cohérence entre tables (informatif)",
        "",
        "Montant des articles et des frais de port comparé aux paiements, par commande, à un centavo près :",
        "",
        md_table(["Cas", "Commandes"], list(cross["montants"].items())),
        "",
        f"Écart médian quand les montants diffèrent : {cross['ecart_median_centavos']} centavos.",
        "",
        md_table(["Statut", "Commandes", "Dont sans articles"],
                 [[s, n, cross["statuts_sans_articles"].get(s, 0)] for s, n in cross["statuts"].items()]),
        "",
        f"Clients avec un champ absent : {cross['clients_avec_champ_absent']}. "
        f"Commandes dont le client est inconnu : {cross['commandes_client_inconnu']}.",
        "",
        "## Provenance",
        "",
        md_table(["Table", "Fichier source", "Ingestion (UTC)", "Staging (UTC)"],
                 [[n, t["provenance"]["fichier_source"], t["provenance"]["ingestion"], t["provenance"]["staging"]]
                  for n, t in tables.items()]),
        "",
    ]
    return "\n".join(out)


def build_report(spark, root):
    bilan_df = spark.read.format("delta").load(f"{root}/_bilan")
    run_ts = bilan_df.agg(F.max("run_ts")).first()[0]
    bilans = {r.table: r.asDict() for r in bilan_df.where(F.col("run_ts") == run_ts).collect()}
    quarantine = spark.read.format("delta").load(f"{root}/_quarantine")
    quarantined = {r.table: r["count"] for r in quarantine.groupBy("table").count().collect()}
    staged = {spec["name"]: spark.read.format("delta").load(f"{root}/{spec['name']}") for spec in TABLES}

    tables = {}
    for spec in TABLES:
        name = spec["name"]
        checks, nulls, provenance = table_checks(
            name, bilans[name], staged[name], quarantined.get(name, 0), spec["key"], REQUIRED[name]
        )
        bilan = {k: bilans[name][k] for k in ("lus", "copies", "chargees", "quarantaine", "signalees", "rejets", "anomalies")}
        tables[name] = {"bilan": bilan, "controles": checks, "valeurs_absentes": nulls, "provenance": provenance}

    cross = cross_checks(staged["orders"], staged["order_items"], staged["payments"], staged["customers"])
    alert = any(c["etat"] == "ALERTE" for t in tables.values() for c in t["controles"])
    return {
        "genere_le": datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0),
        "lancement_staging": run_ts,
        "etat": "ALERTE" if alert else "OK",
        "tables": tables,
        "croisements": cross,
    }


def quality_rows(results):
    rows = [c for t in results["tables"].values() for c in t["controles"]] + cross_rows(results["croisements"])
    return [(results["genere_le"], results["lancement_staging"], r["table"], r["controle"], r["valeur"], r["seuil"], r["etat"])
            for r in rows]


def main():
    spark = spark_session("quality_olist")
    spark.sparkContext.setLogLevel("WARN")
    results = build_report(spark, STAGING_ROOT)

    schema = "run_ts timestamp, staging_run_ts timestamp, table string, controle string, valeur string, seuil string, etat string"
    spark.createDataFrame(quality_rows(results), schema).write.format("delta").mode("append").save(QUALITY_TABLE)

    run_dir = OUT_DIR / f"run-{results['genere_le']:%Y%m%dT%H%M%SZ}"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "rapport.md").write_text(render(results), encoding="utf-8")
    (run_dir / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    for name, t in results["tables"].items():
        states = [c["etat"] for c in t["controles"]]
        print(f"qualite {name} ok={states.count('OK')} alertes={states.count('ALERTE')}", flush=True)
        for c in t["controles"]:
            if c["etat"] == "ALERTE":
                print(f"  ALERTE {c['controle']} valeur={c['valeur']} seuil={c['seuil']}", flush=True)
    print(f"qualite etat={results['etat']} rapport={run_dir} table={QUALITY_TABLE}", flush=True)
    spark.stop()
    return 1 if results["etat"] == "ALERTE" else 0


if __name__ == "__main__":
    sys.exit(main())
