import os
import sys
from datetime import datetime, timezone

from pyspark.sql import Window
from pyspark.sql import functions as F

from load_catalog import latest_deposit
from load_olist_raw import BUCKET, minio_client
from spark import spark_session

PRODUCTS_TABLE = os.environ.get("CATALOG_PRODUCTS_TABLE", "s3a://staging/catalog_products")
QUARANTINE_TABLE = os.environ.get("CATALOG_QUARANTINE_TABLE", "s3a://staging/quarantine_catalog")

FIELDS = ["product_id", "sku", "name", "category", "price_cents", "currency", "status", "description", "attributes"]
REQUIRED = ["product_id", "name", "category", "price_cents", "currency", "status"]
# Tout est lu en texte : un prix « 7.9 » ou un identifiant « abc » part en quarantaine avec sa valeur d'origine,
# au lieu de devenir null ou de faire échouer la lecture. Les attributs libres, différents d'un produit à l'autre,
# gardent leur texte JSON ; les images restent en zone raw.
RAW = "products array<struct<" + ", ".join(f"{f}: string" for f in FIELDS) + ">>"
POSITIVE_INT = r"^[1-9]\d{0,8}$"
STATUSES = ["active", "inactive"]


def read_products(spark, path):
    doc = spark.read.text(path, wholetext=True)
    return doc.select(F.explode(F.from_json("value", RAW)["products"]).alias("p")).select("p.*")


def split(raw):
    absent = [F.when(F.col(f).isNull() | (F.trim(f) == ""), F.lit(f"champ obligatoire absent : {f}")) for f in REQUIRED]
    copies = F.count(F.lit(1)).over(Window.partitionBy("product_id"))
    checked = raw.withColumn("motif", F.coalesce(
        *absent,
        F.when(~F.col("product_id").rlike(POSITIVE_INT), F.lit("product_id n'est pas un entier positif")),
        F.when(~F.col("price_cents").rlike(POSITIVE_INT), F.lit("price_cents n'est pas un entier positif en centimes")),
        F.when(~F.col("status").isin(STATUSES), F.lit("statut inconnu")),
        # Deux fiches pour un même identifiant : rien ne dit laquelle est la bonne, aucune n'est retenue.
        F.when(copies > 1, F.lit("product_id en double")),
    ))
    good = checked.where(F.col("motif").isNull()).select(
        F.col("product_id").cast("long").alias("product_id"), "sku", "name", "category",
        F.col("price_cents").cast("long").alias("price_cents"), "currency", "status", "description", "attributes")
    return good, checked.where(F.col("motif").isNotNull())


def main():
    deposit = latest_deposit(minio_client())
    if not deposit:
        print("catalogue absent de la zone raw, lancer load-catalog d'abord")
        return 1
    folder, described = deposit
    source = f"s3a://{BUCKET}/{folder}/{described['fichier']}"
    ingestion_ts = datetime.strptime(folder.rsplit("=", 1)[1], "%Y%m%dT%H%M%SZ")
    staged_at = datetime.now(timezone.utc).replace(tzinfo=None)

    spark = spark_session("stage_catalog")
    spark.sparkContext.setLogLevel("WARN")
    raw = read_products(spark, source).persist()
    good, quarantine = split(raw)
    lineage = [F.lit(ingestion_ts).alias("ingestion_ts"), F.lit(source).alias("source_file"),
               F.lit(staged_at).alias("staged_at")]
    for df, path in ((good, PRODUCTS_TABLE), (quarantine, QUARANTINE_TABLE)):
        df.select("*", *lineage).write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(path)

    read = raw.count()
    kept = spark.read.format("delta").load(PRODUCTS_TABLE).count()
    rejected = spark.read.format("delta").load(QUARANTINE_TABLE)
    refused = rejected.count()
    exact = read == described["enregistrements"] == kept + refused
    print(f"catalogue {'OK' if exact else 'ALERTE'} lus={read} manifeste={described['enregistrements']} retenus={kept} "
          f"quarantaine={refused} source={source}", flush=True)
    for r in rejected.groupBy("motif").count().orderBy("motif").collect():
        print(f"catalogue quarantaine motif={r.motif} n={r['count']}", flush=True)
    spark.stop()
    return 0 if exact and read else 1


if __name__ == "__main__":
    sys.exit(main())
