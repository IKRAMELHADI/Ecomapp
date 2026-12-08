import os
import sys
from datetime import date, datetime, timezone

from pyspark.sql import Window
from pyspark.sql import functions as F

from curate_olist import CURATED_ROOT
from spark import spark_session

FEATURES_ROOT = os.environ.get("FEATURES_ROOT", "s3a://consumption/features")
PRODUCTS_TABLE = f"{FEATURES_ROOT}/olist_products"
PAIRS_TABLE = f"{FEATURES_ROOT}/olist_copurchase"
WINDOWS = [30, 90, 365]


def as_of_dates(first, last):
    # Le 1er de chaque mois, du mois qui suit la première vente à celui qui suit la dernière.
    dates = []
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        dates.append(date(year, month, 1))
    return dates


def order_lines(sales):
    # Une ligne par commande et produit : un client qui prend deux exemplaires compte pour une commande.
    return (
        sales.where("is_sale")
        .groupBy("order_id", "product_id", "category", "order_purchase_ts")
        .agg(F.sum("price_cents").alias("price_cents"), F.count(F.lit(1)).alias("items"))
    )


def snapshots(lines, dates):
    as_of = lines.sparkSession.createDataFrame([(d,) for d in dates], "as_of date")
    # Point-in-time : un instantané ne voit que les ventes strictement antérieures à sa date, à 0 h UTC.
    return lines.crossJoin(F.broadcast(as_of)).where(F.col("order_purchase_ts") < F.col("as_of").cast("timestamp"))


def product_features(sales, dates):
    ts = F.col("order_purchase_ts")
    windows = [
        F.count(F.when(ts >= F.date_sub("as_of", days).cast("timestamp"), True)).alias(f"orders_{days}d")
        for days in WINDOWS
    ]
    return (
        snapshots(order_lines(sales), dates)
        .groupBy("as_of", "product_id", "category")
        .agg(
            F.round(F.sum("price_cents") / F.sum("items")).cast("long").alias("avg_price_cents"),
            *windows,
            F.count(F.lit(1)).alias("orders_total"),
            F.min(ts).alias("first_sale_ts"),
        )
        .withColumn("currency", F.lit("BRL"))
    )


def copurchase(sales, dates):
    lines = order_lines(sales).select("order_id", "order_purchase_ts", "product_id")
    other = lines.select("order_id", F.col("product_id").alias("other_product_id"))
    pairs = lines.join(other, "order_id").where(F.col("product_id") != F.col("other_product_id"))
    return snapshots(pairs, dates).groupBy("as_of", "product_id", "other_product_id").agg(F.count(F.lit(1)).alias("orders"))


def checks(sales, products, pairs):
    lines = order_lines(sales)
    last = products.agg(F.max("as_of")).first()[0]
    final = products.where(F.col("as_of") == last)
    previous = Window.partitionBy("product_id").orderBy("as_of")
    decreasing = products.withColumn("before", F.lag("orders_total").over(previous)).where("orders_total < before").count()
    unordered = products.where(
        "orders_30d > orders_90d OR orders_90d > orders_365d OR orders_365d > orders_total"
    ).count()
    orphans = pairs.join(products, ["as_of", "product_id"], "left_anti").count()
    return [
        ("produits du dernier instantané = produits vendus", final.count(), lines.select("product_id").distinct().count()),
        ("commandes du dernier instantané = lignes (commande, produit) vendues",
         final.agg(F.sum("orders_total")).first()[0] or 0, lines.count()),
        ("produits présents avant leur première vente", products.where(F.col("first_sale_ts") >= F.col("as_of")).count(), 0),
        ("fenêtres 30 j ≤ 90 j ≤ 365 j ≤ total", unordered, 0),
        ("total d'un produit en baisse d'un instantané au suivant", decreasing, 0),
        ("paires dont le produit manque à l'instantané", orphans, 0),
    ]


def main():
    spark = spark_session("features_olist")
    spark.sparkContext.setLogLevel("WARN")
    sales = spark.read.format("delta").load(f"{CURATED_ROOT}/sales")
    bounds = sales.where("is_sale").agg(F.min("order_purchase_ts"), F.max("order_purchase_ts"), F.max("curated_at")).first()
    dates = as_of_dates(bounds[0], bounds[1])
    computed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    lineage = [F.lit(bounds[2]).alias("curated_run_ts"), F.lit(computed_at).alias("computed_at")]

    built = {PRODUCTS_TABLE: product_features(sales, dates), PAIRS_TABLE: copurchase(sales, dates)}
    for path, df in built.items():
        (df.select("*", *lineage).coalesce(1).write.format("delta")
         .mode("overwrite").option("overwriteSchema", "true").save(path))
    products = spark.read.format("delta").load(PRODUCTS_TABLE)
    pairs = spark.read.format("delta").load(PAIRS_TABLE)

    failed = 0
    for label, value, expected in checks(sales, products, pairs):
        state = "OK" if value == expected else "ALERTE"
        failed += state == "ALERTE"
        print(f"features {state} {label} valeur={value} attendu={expected}", flush=True)
    counts = {r.as_of: r["count"] for r in pairs.groupBy("as_of").count().collect()}
    for r in products.groupBy("as_of").count().orderBy("as_of").collect():
        print(f"features instantané {r.as_of} produits={r['count']} paires={counts.get(r.as_of, 0)}", flush=True)
    print(f"features instantanés={len(dates)} de {dates[0]} à {dates[-1]} tables={PRODUCTS_TABLE},{PAIRS_TABLE}", flush=True)
    spark.stop()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
