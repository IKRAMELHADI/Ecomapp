import os
import sys
from datetime import datetime, timezone

from pyspark.sql import functions as F

from spark import spark_session
from stage_olist import STAGING_ROOT

CURATED_ROOT = os.environ.get("OLIST_CURATED", "s3a://curated/olist")
DAILY_TABLE = os.environ.get("OLIST_DAILY_TABLE", "s3a://consumption/olist_sales_daily")

# Définition provisoire du chiffre d'affaires, en attendant la décision d'équipe : prix des articles hors frais
# de port, commandes ni annulées ni indisponibles. Seul endroit à modifier si la règle change.
NOT_SALES = ["canceled", "unavailable"]
UNKNOWN = "unknown"
LINEAGE = ["ingestion_ts", "source_file", "staged_at"]


def amount_case(items, paid):
    # Tolérance d'un centavo, comme dans le contrôle d'Ameni (arrondis de la source).
    gap = paid - items
    return (
        F.when(items.isNull() & paid.isNull(), "ni articles ni paiement")
        .when(items.isNull(), "sans articles")
        .when(paid.isNull(), "sans paiement")
        .when(F.abs(gap) <= 1, "montants égaux")
        .when(gap > 0, "paiement supérieur aux articles")
        .otherwise("paiement inférieur aux articles")
    )


def curated_products(products, categories):
    # Deux catégories n'ont pas de traduction : elles gardent leur nom portugais plutôt que de passer en unknown.
    names = categories.select("product_category_name", "product_category_name_english")
    return (
        products.drop(*LINEAGE)
        .join(names, "product_category_name", "left")
        .withColumn("category", F.coalesce("product_category_name_english", "product_category_name", F.lit(UNKNOWN)))
        .drop("product_category_name_english")
    )


def curated_orders(orders, customers, items, payments):
    item_totals = items.groupBy("order_id").agg(
        F.count(F.lit(1)).alias("items_count"),
        F.sum("price_cents").alias("items_cents"),
        F.sum("freight_cents").alias("freight_cents"),
    )
    paid = payments.groupBy("order_id").agg(F.sum("payment_cents").alias("paid_cents"))
    clients = customers.select("customer_id", "customer_key", "customer_state")
    return (
        orders.drop(*LINEAGE)
        .join(clients, "customer_id", "left")
        .join(item_totals, "order_id", "left")
        .join(paid, "order_id", "left")
        .withColumn("amount_check", amount_case(F.col("items_cents") + F.col("freight_cents"), F.col("paid_cents")))
        .withColumn("is_sale", ~F.col("order_status").isin(NOT_SALES) & F.col("items_count").isNotNull())
        .withColumn("items_count", F.coalesce("items_count", F.lit(0)))
        .withColumn("currency", F.lit("BRL"))
    )


def curated_sales(items, orders, products):
    order_cols = orders.select("order_id", "order_status", "order_purchase_ts", "is_sale")
    product_cols = products.select("product_id", "product_category_name", "category")
    return (
        items.drop("anomalies", *LINEAGE)
        .join(order_cols, "order_id", "left")
        .join(product_cols, "product_id", "left")
        # La session Spark est en UTC : la date d'achat est la date UTC (règle du projet).
        .withColumn("purchase_date", F.to_date("order_purchase_ts"))
    )


def sales_daily(sales):
    # Une commande dont les articles sont dans deux catégories compte dans chacune : la somme des commandes
    # sur les catégories d'un jour peut dépasser le nombre de commandes du jour.
    return (
        sales.where("is_sale")
        .groupBy("purchase_date", "category")
        .agg(
            F.countDistinct("order_id").alias("orders"),
            F.count(F.lit(1)).alias("items"),
            F.sum("price_cents").alias("revenue_cents"),
            F.sum("freight_cents").alias("freight_cents"),
        )
        .withColumn("currency", F.lit("BRL"))
    )


def checks(staged, curated, daily):
    sales_total = curated["sales"].where("is_sale").agg(F.sum("price_cents")).first()[0] or 0
    daily_total = daily.agg(F.sum("revenue_cents")).first()[0] or 0
    keys = daily.select("purchase_date", "category").distinct().count()
    rows = daily.count()
    orphans = curated["sales"].where(F.col("order_status").isNull() | F.col("category").isNull()).count()
    return [
        ("commandes curated = commandes staging", curated["orders"].count(), staged["orders"].count()),
        ("articles curated = articles staging", curated["sales"].count(), staged["order_items"].count()),
        ("produits curated = produits staging", curated["products"].count(), staged["products"].count()),
        ("articles sans commande ou sans catégorie", orphans, 0),
        ("clé (date, catégorie) unique", keys, rows),
        ("chiffre d'affaires du KPI = ventes curated", daily_total, sales_total),
    ]


def main():
    spark = spark_session("curate_olist")
    spark.sparkContext.setLogLevel("WARN")
    names = ["orders", "order_items", "products", "categories", "customers", "payments"]
    staged = {n: spark.read.format("delta").load(f"{STAGING_ROOT}/{n}") for n in names}
    staging_run = staged["orders"].agg(F.max("staged_at")).first()[0]
    curated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    lineage = [F.lit(staging_run).alias("staging_run_ts"), F.lit(curated_at).alias("curated_at")]

    products = curated_products(staged["products"], staged["categories"])
    orders = curated_orders(staged["orders"], staged["customers"], staged["order_items"], staged["payments"])
    built = {"products": products, "orders": orders, "sales": curated_sales(staged["order_items"], orders, products)}
    curated = {}
    for name, df in built.items():
        path = f"{CURATED_ROOT}/{name}"
        df.select("*", *lineage).write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(path)
        curated[name] = spark.read.format("delta").load(path)

    daily_df = sales_daily(curated["sales"]).select("*", *lineage)
    daily_df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(DAILY_TABLE)
    daily = spark.read.format("delta").load(DAILY_TABLE)

    failed = 0
    for label, value, expected in checks(staged, curated, daily):
        state = "OK" if value == expected else "ALERTE"
        failed += state == "ALERTE"
        print(f"curated {state} {label} valeur={value} attendu={expected}", flush=True)
    totals = curated["orders"].groupBy("is_sale").agg(F.count(F.lit(1)).alias("n"), F.sum("items_cents").alias("cents"))
    for r in totals.orderBy("is_sale").collect():
        print(f"curated commandes is_sale={r.is_sale} n={r.n} articles_cents={r.cents}", flush=True)
    print(f"curated kpi lignes={daily.count()} table={DAILY_TABLE}", flush=True)
    spark.stop()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
