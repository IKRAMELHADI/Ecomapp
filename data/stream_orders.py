import os

from delta.tables import DeltaTable
from pyspark.sql import functions as F
from pyspark.sql.types import ArrayType, IntegerType, LongType, StringType, StructField, StructType, TimestampType

from events import event_errors
from spark import ProgressLog, auto_compact, serve_metrics, spark_session

TABLE = os.environ.get("ORDERS_PER_MINUTE_TABLE", "s3a://consumption/orders_per_minute")
CHECKPOINT = os.environ.get("ORDERS_PER_MINUTE_CHECKPOINT", "s3a://checkpoints/orders_per_minute")
# Utilisé seulement au premier démarrage ; ensuite le checkpoint fait foi.
STARTING_OFFSETS = os.environ.get("ORDERS_STARTING_OFFSETS", "earliest")
# 2 s plutôt que 10 : délai Kafka vers API p95 de 6,4 s au lieu de 11,8 s mesurés, pour environ 4 fois plus de commits.
TRIGGER = f"{int(os.environ.get('ORDERS_TRIGGER_SECONDS', '2'))} seconds"
APP_ID = "orders_per_minute"
# Un autre topic sert aux preuves qui comparent des nombres de partitions.
TOPIC = os.environ.get("ORDERS_TOPIC", "orders.events")
WATERMARK = "10 minutes"
# Coupé par défaut. À la perte d'un broker, la lecture des fins de partition reste adressée à l'ancien chef jusqu'au
# délai du client Kafka, 60 s par défaut, et le KPI ne bouge plus (data/validation/kafka-replication, 15/12). Ce délai
# en ms l'abrège ; 5 tentatives au lieu de 3 laissent au nouveau chef le temps d'être élu sans arrêter la requête.
KAFKA_TIMEOUT_MS = int(os.environ.get("ORDERS_KAFKA_TIMEOUT_MS") or 0) or None
KAFKA_OPTIONS = {"kafka.request.timeout.ms": str(KAFKA_TIMEOUT_MS), "kafka.default.api.timeout.ms": str(KAFKA_TIMEOUT_MS),
                 "fetchOffset.numRetries": "5"} if KAFKA_TIMEOUT_MS else {}
# Le KPI est en euros : une autre devise, ou une devise absente, est écartée et comptée (autre_devise).
CURRENCY = "EUR"

ORDER_SCHEMA = StructType(
    [
        StructField("event_id", StringType()),
        StructField("event_type", StringType()),
        StructField("schema_version", IntegerType()),
        StructField("event_time", StringType()),
        StructField("aggregate_id", StringType()),
        StructField("correlation_id", StringType()),
        StructField(
            "payload",
            StructType(
                [
                    StructField("order_id", LongType()),
                    StructField("customer_id", LongType()),
                    StructField("total_cents", LongType()),
                    StructField("currency", StringType()),
                ]
            ),
        ),
    ]
)

errors_udf = F.udf(event_errors, ArrayType(StringType()))

TABLE_SCHEMA = StructType(
    [
        StructField("window_start", TimestampType()),
        StructField("window_end", TimestampType()),
        StructField("orders", LongType()),
        StructField("revenue_cents", LongType()),
        StructField("updated_at", TimestampType()),
    ]
)


def parse_orders(raw_df, event_type="order_confirmed"):
    # KPI : seules les commandes payées et confirmées (décision d'équipe du 12/12). Alerte de pic : order_created.
    counted = (F.size("errors") == 0) & (F.col("event_type") == event_type) & F.col("payload.order_id").isNotNull()
    in_euros = F.coalesce(F.col("payload.currency") == CURRENCY, F.lit(False))
    events = (
        raw_df.withColumn("errors", errors_udf("value"))
        .select(F.from_json(F.col("value").cast("string"), ORDER_SCHEMA).alias("e"), "errors")
        .select("e.*", "errors")
        # Même règle que la quarantaine du staging.
        .observe(
            "qualite",
            F.count(F.lit(1)).alias("lus"),
            F.count(F.when(F.size("errors") > 0, True)).alias("rejetes"),
            F.count(F.when(counted & ~in_euros, True)).alias("autre_devise"),
        )
    )
    return events.where(counted & in_euros).select(
        "event_id",
        F.col("payload.order_id").alias("order_id"),
        F.to_timestamp("event_time").alias("event_ts"),
        F.col("payload.total_cents").alias("total_cents"),
    )


def orders_per_minute(orders_df):
    return (
        orders_df.withWatermark("event_ts", WATERMARK)
        # Par commande et non par event_id : une confirmation republiée avec un nouvel event_id ne compte pas deux fois.
        .dropDuplicatesWithinWatermark(["order_id"])
        .groupBy(F.window("event_ts", "1 minute"))
        .agg(F.count("*").alias("orders"), F.sum("total_cents").alias("revenue_cents"))
        .select(
            F.col("window.start").alias("window_start"),
            F.col("window.end").alias("window_end"),
            "orders",
            "revenue_cents",
        )
    )


def create_table(spark, path):
    DeltaTable.createIfNotExists(spark).location(path).addColumns(TABLE_SCHEMA).execute()


def append_batch(path, batch_df, batch_id, app_id=APP_ID, cache=False):
    # Sans mise en mémoire, le test du lot vide puis l'écriture calculent le lot deux fois.
    if cache:
        batch_df.persist()
    try:
        if batch_df.isEmpty():
            return
        # Ajout plutôt que MERGE : 0,3 s par lot au lieu de 2 à 3 s mesurées, le MERGE relisant et réécrivant la table.
        # En mode update, chaque ligne porte la valeur complète de sa minute à cet instant.
        # txnVersion : Delta ignore un lot déjà écrit, rejoué après une reprise.
        (
            batch_df.withColumn("updated_at", F.current_timestamp())
            .write.format("delta")
            .mode("append")
            .option("txnAppId", app_id)
            .option("txnVersion", batch_id)
            .save(path)
        )
    finally:
        if cache:
            batch_df.unpersist()


def current_windows(table_df):
    # Une minute ne fait que croître (doublons retirés avant le calcul) : sa valeur courante est le maximum enregistré.
    return table_df.groupBy("window_start", "window_end").agg(
        F.max("orders").alias("orders"), F.max("revenue_cents").alias("revenue_cents"), F.max("updated_at").alias("updated_at")
    )


def main():
    spark = spark_session("stream_orders")
    spark.sparkContext.setLogLevel("WARN")
    spark.streams.addListener(ProgressLog("stream_orders"))
    serve_metrics()
    create_table(spark, TABLE)
    auto_compact(spark, TABLE)

    raw_df = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092"))
        .option("subscribe", TOPIC)
        .option("startingOffsets", STARTING_OFFSETS)
        .options(**KAFKA_OPTIONS)
        .load()
    )
    query = (
        orders_per_minute(parse_orders(raw_df))
        .writeStream.outputMode("update")
        .foreachBatch(lambda df, batch_id: append_batch(TABLE, df, batch_id))
        .option("checkpointLocation", CHECKPOINT)
        .trigger(processingTime=TRIGGER)
        .start()
    )
    query.awaitTermination()


if __name__ == "__main__":
    main()
