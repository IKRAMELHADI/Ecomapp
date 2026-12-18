import os
import sys
from datetime import datetime, timezone

from delta.tables import DeltaTable
from pyspark.sql import Window
from pyspark.sql import functions as F
from pyspark.sql.types import ArrayType, LongType, StringType, StructField, StructType

from spark import spark_session

STAGING_TABLE = os.environ.get("STAGING_EVENTS_TABLE", "s3a://staging/events")
CURATED_ROOT = os.environ.get("CURATED_EVENTS_ROOT", "s3a://curated/events")
DAILY_TABLE = os.environ.get("SALES_DAILY_TABLE", "s3a://consumption/sales_daily")
CATEGORY_TABLE = os.environ.get("SALES_DAILY_CATEGORY_TABLE", "s3a://consumption/sales_daily_category")
CATALOG_TABLE = os.environ.get("CATALOG_PRODUCTS_TABLE", "s3a://staging/catalog_products")
CATALOG_SCHEMA = ("product_id long, sku string, name string, category string, price_cents long, currency string, "
                  "status string, description string, attributes string")
# Produit absent du catalogue : rangé à part, jamais écarté.
UNKNOWN = "unknown"

ORDER_TYPES = ["order_created", "order_confirmed", "order_failed", "order_cancelled"]
PAYMENT_TYPES = ["payment_succeeded", "payment_failed", "payment_refunded"]
MOVEMENTS = ["stock_reserved", "stock_released", "stock_confirmed", "stock_adjusted"]
WAREHOUSE_TYPES = ["warehouse_stock_updated"]
FAMILIES = {"commandes": ORDER_TYPES, "paiements": PAYMENT_TYPES, "stock": MOVEMENTS, "entrepots": WAREHOUSE_TYPES}

# Identifiants en texte : un order_id numérique comme un UUID est lu sans perte.
ITEM = StructType([StructField("product_id", StringType()), StructField("quantity", LongType()),
                   StructField("unit_price_cents", LongType())])
ORDER = StructType([StructField("order_id", StringType()), StructField("customer_id", StringType()),
                    StructField("currency", StringType()), StructField("items", ArrayType(ITEM)),
                    StructField("total_cents", LongType()), StructField("status", StringType()),
                    StructField("reason", StringType())])
PAYMENT = StructType([StructField("payment_id", StringType()), StructField("order_id", StringType()),
                      StructField("amount_cents", LongType()), StructField("currency", StringType()),
                      StructField("status", StringType()), StructField("reason", StringType())])
STOCK = StructType([StructField("product_id", StringType()), StructField("warehouse_id", StringType()),
                    StructField("available_quantity", LongType()), StructField("quantity", LongType()),
                    StructField("reservation_id", StringType()), StructField("order_id", StringType())])
WAREHOUSE = StructType([StructField("warehouse_id", StringType()), StructField("stock_quantity", LongType()),
                        StructField("capacity_units", LongType())])

QUARANTINE_COLS = ["event_id", "event_type", "aggregate_id", "event_time", "motif", "payload", "topic", "partition",
                   "offset"]


def parsed(events, types, schema):
    return events.where(F.col("event_type").isin(types)).withColumn("p", F.from_json("payload", schema))


def missing(*fields):
    # Le contrôle de staging vérifie l'enveloppe et les types, pas la présence des champs métier.
    return F.coalesce(*[F.when(F.col(f"p.{f}").isNull(), F.lit(f"champ obligatoire absent : {f}")) for f in fields])


def first_by(df, key, *order):
    w = Window.partitionBy(key).orderBy(*order)
    return df.withColumn("_rank", F.row_number().over(w)).where("_rank = 1").drop("_rank")


def split_orders(events):
    ev = parsed(events, ORDER_TYPES, ORDER).withColumn(
        "missing",
        F.when(F.col("event_type") == "order_created",
               F.coalesce(missing("order_id", "total_cents", "currency"),
                          F.when(F.coalesce(F.size("p.items"), F.lit(0)) <= 0,
                                 F.lit("champ obligatoire absent : items"))))
        .otherwise(missing("order_id", "total_cents", "currency")),
    ).withColumn("order_id", F.col("p.order_id"))
    ok = ev.where(F.col("missing").isNull())

    lines = F.aggregate("p.items", F.lit(0).cast("long"), lambda acc, i: acc + i["quantity"] * i["unit_price_cents"])
    created = first_by(ok.where(F.col("event_type") == "order_created"), "order_id", "event_time", "event_id").select(
        "order_id", F.col("p.customer_id").alias("customer_id"), F.col("p.currency").alias("currency"),
        F.col("p.total_cents").alias("total_cents"), F.col("p.items").alias("items"),
        lines.alias("lines_cents"), F.col("event_time").alias("created_at"),
    )
    outcome_ev = ok.where(F.col("event_type").isin("order_confirmed", "order_failed"))
    # Une confirmation republiée (nouvel event_id) ne compte qu'une fois : la première issue fait foi.
    outcome = first_by(outcome_ev, "order_id", "event_time", "event_id").select(
        "order_id", F.col("event_type").alias("outcome_type"), F.col("event_time").alias("outcome_at"),
        F.col("p.status").alias("outcome_status"), F.col("p.reason").alias("reason"),
        F.col("p.total_cents").alias("outcome_total_cents"),
    )
    kinds = outcome_ev.groupBy("order_id").agg(F.countDistinct("event_type").alias("outcome_types"))
    # L'annulation d'une commande payée vient après sa confirmation : elle change son statut, pas son issue.
    cancels = first_by(ok.where(F.col("event_type") == "order_cancelled"), "order_id", "event_time", "event_id").select(
        "order_id", F.col("event_time").alias("cancelled_at"))
    sources = ok.groupBy("order_id").agg(F.count(F.lit(1)).alias("source_events"))

    orders = (
        created.join(outcome, "order_id", "full").join(cancels, "order_id", "full").join(kinds, "order_id", "left")
        .join(sources, "order_id")
        .withColumn(
            "motif",
            F.when(F.col("created_at").isNull(), "issue sans création")
            .when(F.col("cancelled_at").isNotNull() & ~F.coalesce(F.col("outcome_type") == "order_confirmed", F.lit(False)),
                  "annulation d'une commande non payée")
            .when(F.col("lines_cents") != F.col("total_cents"), "somme des lignes différente du total")
            .when(F.col("outcome_types") > 1, "issues contradictoires")
            .when(F.col("outcome_total_cents") != F.col("total_cents"), "montant de l'issue différent de la création"),
        )
    )
    bad_orders = orders.where(F.col("motif").isNotNull()).select("order_id", F.col("motif").alias("order_motif"))
    quarantine = (
        ev.join(bad_orders, "order_id", "left")
        .withColumn("motif", F.coalesce("missing", "order_motif"))
        .where(F.col("motif").isNotNull())
        .select(*QUARANTINE_COLS)
    )
    good = orders.where(F.col("motif").isNull()).withColumn(
        "status",
        F.when(F.col("cancelled_at").isNotNull(), "annulee")
        .when(F.col("outcome_type") == "order_confirmed", "confirmee")
        .when(F.col("outcome_status") == "payment_failed", "paiement_refuse")
        .when(F.col("outcome_type") == "order_failed", "echouee")
        .otherwise("en_attente"),
    )
    known = ok.where(F.col("event_type") == "order_created").select("order_id").distinct()
    return good, quarantine, known


def split_payments(events, orders, known):
    ev = parsed(events, PAYMENT_TYPES, PAYMENT).withColumn(
        "missing", missing("payment_id", "order_id", "amount_cents")
    ).withColumn("payment_id", F.col("p.payment_id"))
    ok = ev.where(F.col("missing").isNull())
    sources = ok.groupBy("payment_id").agg(F.count(F.lit(1)).alias("source_events"))
    order_totals = orders.select("order_id", F.col("total_cents").alias("order_total_cents"))
    # Le remboursement suit le paiement accepté : il change son statut sans remplacer l'encaissement d'origine.
    refunds = first_by(ok.where(F.col("event_type") == "payment_refunded"), "payment_id", "event_time", "event_id").select(
        "payment_id", F.col("event_time").alias("refunded_at"))
    payments = (
        first_by(ok.where(F.col("event_type") != "payment_refunded"), "payment_id", "event_time", "event_id")
        .select("payment_id", F.col("p.order_id").alias("order_id"), F.col("p.amount_cents").alias("amount_cents"),
                F.col("p.currency").alias("currency"), F.col("p.status").alias("status"),
                F.col("p.reason").alias("reason"), "event_type", F.col("event_time").alias("paid_at"))
        .join(refunds, "payment_id", "full")
        .join(sources, "payment_id")
        .join(known.withColumn("known", F.lit(True)), "order_id", "left")
        .join(order_totals, "order_id", "left")
        .withColumn(
            "motif",
            F.when(F.col("paid_at").isNull(), "remboursement sans paiement")
            .when(F.col("refunded_at").isNotNull() & (F.col("status") != "succeeded"),
                  "remboursement d'un paiement non accepté")
            .when(F.col("known").isNull(), "paiement sans commande")
            .when(F.col("order_total_cents").isNull(), "commande en quarantaine")
            .when(F.col("amount_cents") != F.col("order_total_cents"), "montant du paiement différent de la commande"),
        )
    )
    bad = payments.where(F.col("motif").isNotNull()).select("payment_id", F.col("motif").alias("payment_motif"))
    quarantine = (
        ev.join(bad, "payment_id", "left")
        .withColumn("motif", F.coalesce("missing", "payment_motif"))
        .where(F.col("motif").isNotNull())
        .select(*QUARANTINE_COLS)
    )
    good = (payments.where(F.col("motif").isNull()).drop("known", "order_total_cents", "motif")
            .withColumn("status", F.when(F.col("refunded_at").isNotNull(), "refunded").otherwise(F.col("status"))))
    return good, quarantine


def split_stock(events):
    ev = parsed(events, MOVEMENTS, STOCK).withColumn("motif", missing("product_id", "warehouse_id", "available_quantity"))
    good = ev.where(F.col("motif").isNull()).select(
        "event_id", "event_type", "event_time", F.col("p.product_id").alias("product_id"),
        F.col("p.warehouse_id").alias("warehouse_id"), F.col("p.available_quantity").alias("available_quantity"),
        F.col("p.quantity").alias("quantity"), F.col("p.reservation_id").alias("reservation_id"),
        F.col("p.order_id").alias("order_id"), "correlation_id",
    )
    return good, ev.where(F.col("motif").isNotNull()).select(*QUARANTINE_COLS)


def split_warehouses(events):
    ev = parsed(events, WAREHOUSE_TYPES, WAREHOUSE).withColumn(
        "motif",
        F.coalesce(missing("warehouse_id", "stock_quantity", "capacity_units"),
                   F.when(F.col("p.stock_quantity") > F.col("p.capacity_units"), F.lit("stock au-delà de la capacité"))),
    )
    good = ev.where(F.col("motif").isNull()).select(
        "event_id", "event_time", F.col("p.warehouse_id").alias("warehouse_id"),
        F.col("p.stock_quantity").alias("stock_quantity"), F.col("p.capacity_units").alias("capacity_units"),
        # Même arrondi au-dessus que l'alerte de saturation.
        F.expr("(p.stock_quantity * 100 + p.capacity_units - 1) div p.capacity_units").alias("fill_pct"),
    )
    return good, ev.where(F.col("motif").isNotNull()).select(*QUARANTINE_COLS)


def with_payment(orders, payments):
    # Dernier paiement retenu de la commande : après un refus, une nouvelle tentative peut aboutir.
    last = first_by(payments, "order_id", F.desc("paid_at"), F.desc("payment_id")).select(
        "order_id", "payment_id", F.col("status").alias("payment_status"))
    return orders.join(last, "order_id", "left").select(
        "order_id", "customer_id", "currency", "total_cents", F.size("items").alias("items_count"), "created_at",
        "status", "outcome_at", "outcome_status", "reason", "cancelled_at", "payment_id", "payment_status",
        "source_events",
    )


def order_items(orders):
    return orders.select("order_id", "created_at", F.posexplode("items").alias("pos", "item")).select(
        "order_id", (F.col("pos") + 1).alias("line_no"), F.col("item.product_id").alias("product_id"),
        F.col("item.quantity").alias("quantity"), F.col("item.unit_price_cents").alias("unit_price_cents"),
        (F.col("item.quantity") * F.col("item.unit_price_cents")).alias("line_cents"), "created_at",
    )


def sales_daily(orders):
    # Date de l'issue, comme le KPI temps réel qui range une commande dans la minute de sa confirmation.
    day = F.to_date("outcome_at").alias("sales_date")
    confirmed = orders.where(F.col("status") == "confirmee").groupBy(day, "currency").agg(
        F.count(F.lit(1)).alias("orders"), F.sum("total_cents").alias("revenue_cents"))
    failed = orders.where(F.col("status").isin("paiement_refuse", "echouee")).groupBy(day, "currency").agg(
        F.count(F.lit(1)).alias("failed_orders"))
    return (
        confirmed.join(failed, ["sales_date", "currency"], "full")
        .fillna(0, ["orders", "revenue_cents", "failed_orders"])
        .withColumn("average_basket_cents",
                    F.when(F.col("orders") > 0, F.round(F.col("revenue_cents") / F.col("orders")).cast("long")))
        .withColumn("failed_pct", F.round(100 * F.col("failed_orders") / (F.col("orders") + F.col("failed_orders")), 1))
    )


def products(catalog):
    # Identifiant en texte, comme dans les lignes de commande.
    return catalog.select(F.col("product_id").cast("string").alias("product_id"), "sku", "name", "category",
                          "price_cents", "currency", "status", "description", "attributes")


def sales_daily_category(orders, items, products):
    # Mêmes commandes et même jour que sales_daily : la somme des catégories d'un jour redonne son chiffre d'affaires.
    confirmed = orders.where(F.col("status") == "confirmee").select(
        "order_id", "currency", F.to_date("outcome_at").alias("sales_date"))
    return (
        items.join(confirmed, "order_id").join(products.select("product_id", "category"), "product_id", "left")
        .withColumn("category", F.coalesce("category", F.lit(UNKNOWN)))
        .groupBy("sales_date", "category", "currency")
        # Une commande sur deux catégories compte dans chacune : orders ne s'additionne pas entre catégories.
        .agg(F.countDistinct("order_id").alias("orders"), F.sum("quantity").alias("quantity"),
             F.sum("line_cents").alias("revenue_cents"))
    )


def catalog_gaps(items, products):
    priced = items.join(products.select("product_id", "price_cents"), "product_id", "left")
    row = priced.agg(
        F.count(F.when(F.col("price_cents").isNull(), True)).alias("unknown"),
        # Le catalogue donne le prix du jour, la commande celui de l'achat : compté, pas rejeté.
        F.count(F.when(F.col("price_cents") != F.col("unit_price_cents"), True)).alias("other_price"),
    ).first()
    return row.unknown, row.other_price


def category_checks(products, daily, by_category):
    per_day = by_category.groupBy("sales_date", "currency").agg(F.sum("revenue_cents").alias("category_cents"))
    gaps = daily.join(per_day, ["sales_date", "currency"], "full").where(
        F.coalesce("revenue_cents", F.lit(0)) != F.coalesce("category_cents", F.lit(0))).count()
    return [
        ("clé product_id unique dans products", products.select("product_id").distinct().count(), products.count()),
        ("clé (date, catégorie, devise) unique dans sales_daily_category",
         by_category.select("sales_date", "category", "currency").distinct().count(), by_category.count()),
        ("jours dont le chiffre d'affaires par catégorie diffère de sales_daily", gaps, 0),
    ]


def curate(events):
    orders, orders_q, known = split_orders(events)
    payments, payments_q = split_payments(events, orders, known)
    stock, stock_q = split_stock(events)
    warehouses, warehouses_q = split_warehouses(events)
    return {
        "orders": with_payment(orders, payments),
        "order_items": order_items(orders),
        "payments": payments,
        "stock_movements": stock,
        "warehouse_states": warehouses,
        "quarantine": orders_q.unionByName(payments_q).unionByName(stock_q).unionByName(warehouses_q),
    }


def checks(events, curated, daily):
    read = {name: events.where(F.col("event_type").isin(types)).count() for name, types in FAMILIES.items()}
    kept = {
        "commandes": curated["orders"].agg(F.sum("source_events")).first()[0] or 0,
        "paiements": curated["payments"].agg(F.sum("source_events")).first()[0] or 0,
        "stock": curated["stock_movements"].count(),
        "entrepots": curated["warehouse_states"].count(),
    }
    quarantined = {name: curated["quarantine"].where(F.col("event_type").isin(types)).count()
                   for name, types in FAMILIES.items()}
    results = [(f"{name} : lus = retenus + quarantaine", kept[name] + quarantined[name], read[name]) for name in FAMILIES]

    keys = {"orders": ["order_id"], "order_items": ["order_id", "line_no"], "payments": ["payment_id"],
            "stock_movements": ["event_id"], "warehouse_states": ["event_id"], "quarantine": ["event_id"]}
    for name, key in keys.items():
        results.append((f"clé {', '.join(key)} unique dans {name}", curated[name].select(*key).distinct().count(),
                        curated[name].count()))
    results.append(("clé (date, devise) unique dans sales_daily", daily.select("sales_date", "currency").distinct().count(),
                    daily.count()))

    lines = curated["order_items"].groupBy("order_id").agg(F.sum("line_cents").alias("lines_cents"))
    gaps = curated["orders"].join(lines, "order_id", "left").where(
        F.coalesce(F.col("lines_cents"), F.lit(0)) != F.col("total_cents")).count()
    results.append(("commandes dont les lignes ne font pas le total", gaps, 0))
    confirmed = curated["orders"].where(F.col("status") == "confirmee").agg(F.sum("total_cents")).first()[0] or 0
    results.append(("chiffre d'affaires de sales_daily = commandes confirmées",
                    daily.agg(F.sum("revenue_cents")).first()[0] or 0, confirmed))
    return results


def main():
    spark = spark_session("curate_events")
    spark.sparkContext.setLogLevel("WARN")
    started = datetime.now(timezone.utc)
    events = spark.read.format("delta").load(STAGING_TABLE).persist()
    staging_run = events.agg(F.max("staged_at")).first()[0]
    curated_at = started.replace(tzinfo=None)
    lineage = [F.lit(staging_run).alias("staging_run_ts"), F.lit(curated_at).alias("curated_at")]

    curated = {}
    for name, df in curate(events).items():
        path = f"{CURATED_ROOT}/{name}"
        df.select("*", *lineage).write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(path)
        curated[name] = spark.read.format("delta").load(path)
    sales_daily(curated["orders"]).select("*", *lineage).write.format("delta").mode("overwrite").option(
        "overwriteSchema", "true").save(DAILY_TABLE)
    daily = spark.read.format("delta").load(DAILY_TABLE)

    if DeltaTable.isDeltaTable(spark, CATALOG_TABLE):
        catalog = spark.read.format("delta").load(CATALOG_TABLE)
    else:
        # Sans stage-catalog, le job garde ses tables : toutes les ventes tombent en catégorie inconnue.
        print("curated catalogue absent : lancer load-catalog puis stage-catalog", flush=True)
        catalog = spark.createDataFrame([], CATALOG_SCHEMA)
    products(catalog).select("*", *lineage).write.format("delta").mode("overwrite").option(
        "overwriteSchema", "true").save(f"{CURATED_ROOT}/products")
    curated["products"] = spark.read.format("delta").load(f"{CURATED_ROOT}/products")
    sales_daily_category(curated["orders"], curated["order_items"], curated["products"]).select(
        "*", *lineage).write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(CATEGORY_TABLE)
    by_category = spark.read.format("delta").load(CATEGORY_TABLE)

    failed = 0
    results = checks(events, curated, daily) + category_checks(curated["products"], daily, by_category)
    for label, value, expected in results:
        state = "OK" if value == expected else "ALERTE"
        failed += state == "ALERTE"
        print(f"curated {state} {label} valeur={value} attendu={expected}", flush=True)
    handled = [t for types in FAMILIES.values() for t in types]
    other = events.where(~F.col("event_type").isin(handled)).count()
    print(f"curated hors_perimetre evenements={other}", flush=True)
    for r in curated["quarantine"].groupBy("motif").count().orderBy("motif").collect():
        print(f"curated quarantaine motif={r.motif} n={r['count']}", flush=True)
    for r in curated["orders"].groupBy("status").count().orderBy("status").collect():
        print(f"curated commandes statut={r.status} n={r['count']}", flush=True)
    unknown, other_price = catalog_gaps(curated["order_items"], curated["products"])
    print(f"curated catalogue produits={curated['products'].count()} lignes_sans_produit={unknown} "
          f"lignes_prix_different={other_price} sales_daily_category lignes={by_category.count()}", flush=True)
    seconds = (datetime.now(timezone.utc) - started).total_seconds()
    print(f"curated staging lignes={events.count()} duree_s={seconds:.1f} sales_daily lignes={daily.count()}", flush=True)
    spark.stop()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
