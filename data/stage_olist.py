import hashlib
import hmac
import os
import sys
from datetime import datetime, timezone
from functools import reduce

from pyspark.sql import Window
from pyspark.sql import functions as F
from pyspark.sql.types import StringType

from load_olist_raw import BUCKET, manifests, minio_client
from spark import spark_session

STAGING_ROOT = os.environ.get("OLIST_STAGING", "s3a://staging/olist")

# Les dates Olist sont en heure locale de São Paulo, heure d'été comprise jusqu'en 2019.
SOURCE_TZ = "America/Sao_Paulo"
TS_FORMAT = "yyyy-MM-dd HH:mm:ss"
ID = r"^[0-9a-f]{32}$"
AMOUNT = r"^-?\d+(\.\d{1,2})?$"
INTEGER = r"^-?\d{1,9}$"
ZIP = r"^\d{5}$"
STATE = r"^[A-Z]{2}$"
STATUSES = ["created", "approved", "invoiced", "processing", "shipped", "delivered", "canceled", "unavailable"]
PAYMENT_TYPES = ["credit_card", "boleto", "voucher", "debit_card"]
# Rectangle englobant le Brésil, îles atlantiques comprises (Fernando de Noronha, Trindade).
LAT = (-33.8, 5.3)
LNG = (-74.0, -28.8)

BILAN_SCHEMA = (
    "run_ts timestamp, table string, ingestion_ts timestamp, source_file string, lus long, copies long, "
    "chargees long, quarantaine long, signalees long, rejets map<string,long>, anomalies map<string,long>"
)


def ts(c):
    return F.to_utc_timestamp(F.to_timestamp(c, TS_FORMAT), SOURCE_TZ)


def day(c):
    return F.to_date(F.to_timestamp(c, TS_FORMAT))


def cents(c):
    # Passage par un décimal : 0.29 * 100 en flottant donne 28.999999999999996.
    return F.when(F.col(c).rlike(AMOUNT), (F.col(c).cast("decimal(14,2)") * 100).cast("long"))


def integer(c):
    return F.when(F.col(c).rlike(INTEGER), F.col(c).cast("int"))


def missing(*columns):
    return [(F.col(c).isNull(), f"{c} absent") for c in columns]


def malformed(c, pattern):
    return (~F.col(c).rlike(pattern), f"{c} mal formé")


def unreadable(c, parsed):
    return (F.col(c).isNotNull() & parsed.isNull(), f"{c} illisible")


def reasons(checks):
    if not checks:
        return F.array().cast("array<string>")
    return F.array_compact(F.array(*[F.when(cond, F.lit(msg)) for cond, msg in checks]))


def flag(df, column, cond, msg):
    return df.withColumn(column, F.when(cond, F.array_append(column, F.lit(msg))).otherwise(F.col(column)))


def pseudonym(value, secret):
    if value is None:
        return None
    return hmac.new(secret.encode(), value.encode(), hashlib.sha256).hexdigest()


def categories(df):
    errors = reasons(missing("product_category_name", "product_category_name_english"))
    return df.select(
        "product_category_name", "product_category_name_english", "record", errors.alias("errors"), reasons([]).alias("anomalies")
    )


def customers(df):
    errors = reasons(
        [
            *missing("customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state"),
            malformed("customer_id", ID),
            malformed("customer_zip_code_prefix", ZIP),
            malformed("customer_state", STATE),
        ]
    )
    return df.select(
        "customer_id",
        F.col("customer_unique_id").alias("customer_key"),
        "customer_zip_code_prefix",
        "customer_city",
        "customer_state",
        "record",
        errors.alias("errors"),
        reasons([]).alias("anomalies"),
    )


def sellers(df):
    errors = reasons(
        [
            *missing("seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"),
            malformed("seller_id", ID),
            malformed("seller_zip_code_prefix", ZIP),
            malformed("seller_state", STATE),
        ]
    )
    return df.select(
        "seller_id", "seller_zip_code_prefix", "seller_city", "seller_state", "record", errors.alias("errors"), reasons([]).alias("anomalies")
    )


def products(df):
    # La source écrit « lenght » : le nom est corrigé ici, la valeur d'origine reste dans record.
    sizes = {
        "product_name_lenght": "product_name_length",
        "product_description_lenght": "product_description_length",
        "product_photos_qty": "product_photos_qty",
        "product_weight_g": "product_weight_g",
        "product_length_cm": "product_length_cm",
        "product_height_cm": "product_height_cm",
        "product_width_cm": "product_width_cm",
    }
    typed = {new: integer(old) for old, new in sizes.items()}
    errors = reasons(
        [
            *missing("product_id"),
            malformed("product_id", ID),
            *[unreadable(old, typed[new]) for old, new in sizes.items()],
            *[(typed[new] < 0, f"{old} négatif") for old, new in sizes.items()],
        ]
    )
    measures = ["product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"]
    anomalies = reasons(
        [
            (F.col("product_category_name").isNull(), "catégorie absente"),
            (reduce(lambda a, b: a | b, [F.col(c).isNull() for c in measures]), "poids ou dimensions absents"),
            (typed["product_weight_g"] == 0, "poids nul"),
        ]
    )
    return df.select(
        "product_id",
        "product_category_name",
        *[typed[new].alias(new) for new in sizes.values()],
        "record",
        errors.alias("errors"),
        anomalies.alias("anomalies"),
    )


def orders(df):
    purchase = ts("order_purchase_timestamp")
    approved = ts("order_approved_at")
    carrier = ts("order_delivered_carrier_date")
    delivered = ts("order_delivered_customer_date")
    estimated = day("order_estimated_delivery_date")
    status = F.col("order_status")
    errors = reasons(
        [
            *missing("order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_estimated_delivery_date"),
            malformed("order_id", ID),
            malformed("customer_id", ID),
            unreadable("order_purchase_timestamp", purchase),
            unreadable("order_approved_at", approved),
            unreadable("order_delivered_carrier_date", carrier),
            unreadable("order_delivered_customer_date", delivered),
            unreadable("order_estimated_delivery_date", estimated),
        ]
    )
    # Dates incohérentes : la commande a existé, on la garde et on la signale.
    anomalies = reasons(
        [
            (~status.isin(STATUSES), "statut inconnu"),
            (approved < purchase, "approuvée avant l'achat"),
            (carrier < purchase, "remise au transporteur avant l'achat"),
            (delivered < carrier, "livrée avant la remise au transporteur"),
            ((status == "delivered") & delivered.isNull(), "livrée sans date de livraison"),
            ((status == "canceled") & delivered.isNotNull(), "annulée avec une date de livraison"),
        ]
    )
    return df.select(
        "order_id",
        "customer_id",
        "order_status",
        purchase.alias("order_purchase_ts"),
        approved.alias("order_approved_ts"),
        carrier.alias("order_delivered_carrier_ts"),
        delivered.alias("order_delivered_customer_ts"),
        estimated.alias("order_estimated_delivery_date"),
        "record",
        errors.alias("errors"),
        anomalies.alias("anomalies"),
    )


def order_items(df):
    item = integer("order_item_id")
    limit = ts("shipping_limit_date")
    price = cents("price")
    freight = cents("freight_value")
    errors = reasons(
        [
            *missing("order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price", "freight_value"),
            malformed("order_id", ID),
            malformed("product_id", ID),
            malformed("seller_id", ID),
            unreadable("order_item_id", item),
            unreadable("shipping_limit_date", limit),
            unreadable("price", price),
            unreadable("freight_value", freight),
            (item < 1, "order_item_id doit commencer à 1"),
            (price <= 0, "price doit être positif"),
            (freight < 0, "freight_value négatif"),
        ]
    )
    return df.select(
        "order_id",
        item.alias("order_item_id"),
        "product_id",
        "seller_id",
        limit.alias("shipping_limit_ts"),
        price.alias("price_cents"),
        freight.alias("freight_cents"),
        F.lit("BRL").alias("currency"),
        "record",
        errors.alias("errors"),
        reasons([]).alias("anomalies"),
    )


def payments(df):
    sequential = integer("payment_sequential")
    installments = integer("payment_installments")
    value = cents("payment_value")
    kind = F.col("payment_type")
    errors = reasons(
        [
            *missing("order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value"),
            malformed("order_id", ID),
            unreadable("payment_sequential", sequential),
            unreadable("payment_installments", installments),
            unreadable("payment_value", value),
            (sequential < 1, "payment_sequential doit commencer à 1"),
            (installments < 0, "payment_installments négatif"),
            (value < 0, "payment_value négatif"),
        ]
    )
    anomalies = reasons(
        [
            (kind == "not_defined", "type de paiement non défini"),
            (~kind.isin(PAYMENT_TYPES + ["not_defined"]), "type de paiement inconnu"),
            (value == 0, "paiement à zéro"),
            (installments == 0, "zéro mensualité"),
        ]
    )
    return df.select(
        "order_id",
        sequential.alias("payment_sequential"),
        "payment_type",
        installments.alias("payment_installments"),
        value.alias("payment_cents"),
        F.lit("BRL").alias("currency"),
        "record",
        errors.alias("errors"),
        anomalies.alias("anomalies"),
    )


def reviews(df):
    score = integer("review_score")
    created = day("review_creation_date")
    answered = ts("review_answer_timestamp")
    errors = reasons(
        [
            *missing("review_id", "order_id", "review_score", "review_creation_date"),
            malformed("review_id", ID),
            malformed("order_id", ID),
            unreadable("review_score", score),
            unreadable("review_creation_date", created),
            unreadable("review_answer_timestamp", answered),
            (~score.between(1, 5), "review_score hors de 1 à 5"),
        ]
    )
    return df.select(
        "review_id",
        "order_id",
        score.alias("review_score"),
        "review_comment_title",
        "review_comment_message",
        created.alias("review_creation_date"),
        answered.alias("review_answer_ts"),
        "record",
        errors.alias("errors"),
        reasons([]).alias("anomalies"),
    )


def geolocation(df):
    lat = F.col("geolocation_lat").cast("double")
    lng = F.col("geolocation_lng").cast("double")
    errors = reasons(
        [
            *missing("geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng", "geolocation_city", "geolocation_state"),
            malformed("geolocation_zip_code_prefix", ZIP),
            malformed("geolocation_state", STATE),
            unreadable("geolocation_lat", lat),
            unreadable("geolocation_lng", lng),
            (~(lat.between(*LAT) & lng.between(*LNG)), "point hors du Brésil"),
        ]
    )
    return df.select(
        "geolocation_zip_code_prefix",
        lat.alias("geolocation_lat"),
        lng.alias("geolocation_lng"),
        "geolocation_city",
        "geolocation_state",
        "record",
        errors.alias("errors"),
        reasons([]).alias("anomalies"),
    )


# Ordre de traitement : une table référencée est chargée avant celles qui la référencent.
# refs : (colonne, table référencée, rejet si inconnue ; sinon simple signalement).
TABLES = [
    {"name": "categories", "file": "product_category_name_translation.csv", "key": ["product_category_name"], "transform": categories},
    {
        "name": "customers",
        "file": "olist_customers_dataset.csv",
        "key": ["customer_id"],
        "pseudo": ["customer_unique_id"],
        "transform": customers,
    },
    {"name": "sellers", "file": "olist_sellers_dataset.csv", "key": ["seller_id"], "transform": sellers},
    {
        "name": "products",
        "file": "olist_products_dataset.csv",
        "key": ["product_id"],
        "refs": [("product_category_name", "categories", False)],
        "transform": products,
    },
    {
        "name": "orders",
        "file": "olist_orders_dataset.csv",
        "key": ["order_id"],
        "refs": [("customer_id", "customers", True)],
        "transform": orders,
    },
    {
        "name": "order_items",
        "file": "olist_order_items_dataset.csv",
        "key": ["order_id", "order_item_id"],
        "refs": [("order_id", "orders", True), ("product_id", "products", True), ("seller_id", "sellers", True)],
        "transform": order_items,
    },
    {
        "name": "payments",
        "file": "olist_order_payments_dataset.csv",
        "key": ["order_id", "payment_sequential"],
        "refs": [("order_id", "orders", True)],
        "transform": payments,
    },
    {
        # review_id seul n'est pas unique dans Olist : un même avis peut couvrir plusieurs commandes.
        "name": "reviews",
        "file": "olist_order_reviews_dataset.csv",
        "key": ["review_id", "order_id"],
        "refs": [("order_id", "orders", True)],
        "transform": reviews,
    },
    {"name": "geolocation", "file": "olist_geolocation_dataset.csv", "key": [], "transform": geolocation},
]


def read_csv(spark, path):
    # multiLine : les commentaires des avis contiennent des retours à la ligne entre guillemets.
    df = spark.read.option("header", True).option("multiLine", True).option("escape", '"').csv(path)
    # \s et non trim : 18 commentaires d'avis ne contiennent que des retours à la ligne.
    return df.select([F.when(~F.col(c).rlike(r"^\s*$"), F.col(c)).alias(c) for c in df.columns])


def reason_counts(df, column):
    rows = df.select(F.explode(column).alias("reason")).groupBy("reason").count().orderBy("reason").collect()
    return {r.reason: r["count"] for r in rows}


def stage_table(spark, spec, source, root, parents, secret, staged_at=None):
    path, ingestion_ts, expected = source
    raw = read_csv(spark, path)
    total = raw.count()
    if expected is not None and total != expected:
        raise RuntimeError(f"{spec['name']} : {total} enregistrements lus, {expected} attendus d'après le manifeste")

    # Copies exactes écartées et comptées ; une même clé avec un contenu différent part en quarantaine.
    df = raw.dropDuplicates()
    hashed = F.udf(lambda v: pseudonym(v, secret), StringType())
    for c in spec.get("pseudo", []):
        df = df.withColumn(c, hashed(c))
    # record est pris après la pseudonymisation : la quarantaine ne contient pas non plus l'identifiant en clair.
    checked = spec["transform"](df.withColumn("record", F.to_json(F.struct(*raw.columns))))

    if spec["key"]:
        conflict = F.count(F.lit(1)).over(Window.partitionBy(*spec["key"])) > 1
        checked = flag(checked, "errors", conflict, "clé en double avec un contenu différent")
    for column, parent, strict in spec.get("refs", []):
        known = parents[parent].select(F.col(column).alias("_known")).distinct()
        checked = checked.join(known, checked[column] == known["_known"], "left")
        unknown = F.col(column).isNotNull() & F.col("_known").isNull()
        checked = flag(checked, "errors" if strict else "anomalies", unknown, f"{column} inconnu dans {parent}").drop("_known")

    lineage = [
        F.lit(ingestion_ts).alias("ingestion_ts"),
        F.lit(path).alias("source_file"),
        F.lit(staged_at or datetime.now(timezone.utc).replace(tzinfo=None)).alias("staged_at"),
    ]
    checked = checked.persist()
    try:
        good = checked.where(F.size("errors") == 0)
        target = f"{root}/{spec['name']}"
        (
            good.drop("record", "errors")
            .select("*", *lineage)
            .write.format("delta")
            .mode("overwrite")
            .option("overwriteSchema", "true")
            .save(target)
        )
        bad = (
            checked.where(F.size("errors") > 0)
            .select(F.lit(spec["name"]).alias("table"), "record", "errors", *lineage)
            .localCheckpoint()
        )
        report = {
            "lus": total,
            "copies": total - checked.count(),
            "chargees": good.count(),
            "quarantaine": bad.count(),
            "signalees": good.where(F.size("anomalies") > 0).count(),
            "rejets": reason_counts(bad, "errors"),
            "anomalies": reason_counts(good, "anomalies"),
        }
    finally:
        checked.unpersist()
    parents[spec["name"]] = spark.read.format("delta").load(target)
    return report, bad


def write_bilan(spark, root, run_ts, sources, reports):
    rows = [
        (run_ts, name, sources[name][1], sources[name][0], r["lus"], r["copies"], r["chargees"], r["quarantaine"],
         r["signalees"], r["rejets"], r["anomalies"])
        for name, r in reports.items()
    ]
    spark.createDataFrame(rows, BILAN_SCHEMA).coalesce(1).write.format("delta").mode("append").save(f"{root}/_bilan")


def stage_all(spark, sources, root, secret):
    # Même staged_at pour toutes les tables d'un lancement : le rapport de qualité vérifie qu'elles vont ensemble.
    run_ts = datetime.now(timezone.utc).replace(tzinfo=None)
    parents, reports, quarantine = {}, {}, []
    for spec in TABLES:
        report, bad = stage_table(spark, spec, sources[spec["name"]], root, parents, secret, run_ts)
        reports[spec["name"]] = report
        quarantine.append(bad)
        print(
            f"olist {spec['name']} lus={report['lus']} copies={report['copies']} chargees={report['chargees']} "
            f"quarantaine={report['quarantaine']} signalees={report['signalees']}",
            flush=True,
        )
        for kind in ("rejets", "anomalies"):
            for reason, n in report[kind].items():
                print(f"  {kind} {reason}={n}", flush=True)
    (
        reduce(lambda a, b: a.unionByName(b), quarantine)
        .write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .save(f"{root}/_quarantine")
    )
    # Écrit en dernier : un bilan n'existe que pour un lancement allé jusqu'au bout.
    write_bilan(spark, root, run_ts, sources, reports)
    return reports


def latest_files(found):
    latest = {}
    for folder, manifest in found:
        for f in manifest["fichiers"]:
            if f["fichier"] not in latest or folder > latest[f["fichier"]][0]:
                latest[f["fichier"]] = (folder, f["enregistrements"])
    return latest


def main():
    secret = os.environ.get("PSEUDO_KEY", "")
    if len(secret) < 32:
        print("PSEUDO_KEY absente ou trop courte (32 caractères minimum)")
        return 1

    latest = latest_files(manifests(minio_client()))
    absent = [spec["file"] for spec in TABLES if spec["file"] not in latest]
    if absent:
        print(f"fichiers absents de la zone raw, lancer load-olist d'abord : {', '.join(absent)}")
        return 1

    sources = {}
    for spec in TABLES:
        folder, records = latest[spec["file"]]
        ingestion_ts = datetime.strptime(folder.rsplit("=", 1)[1], "%Y%m%dT%H%M%SZ")
        sources[spec["name"]] = (f"s3a://{BUCKET}/{folder}/{spec['file']}", ingestion_ts, records)

    spark = spark_session("stage_olist")
    spark.sparkContext.setLogLevel("WARN")
    stage_all(spark, sources, STAGING_ROOT, secret)
    spark.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
