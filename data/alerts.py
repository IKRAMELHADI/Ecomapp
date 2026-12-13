import os

from delta.tables import DeltaTable
from pyspark.sql import functions as F
from pyspark.sql.types import IntegerType, LongType, StringType, StructField, StructType, TimestampType

from spark import ProgressLog, auto_compact, serve_metrics, spark_session
from stream_orders import append_batch, errors_udf, orders_per_minute, parse_orders

TABLE = os.environ.get("ALERTS_TABLE", "s3a://consumption/alerts")
CHECKPOINT = os.environ.get("ALERTS_CHECKPOINT", "s3a://checkpoints/alerts")
STARTING_OFFSETS = os.environ.get("ALERTS_STARTING_OFFSETS", "earliest")
PEAK_PER_MINUTE = int(os.environ.get("ORDER_PEAK_PER_MINUTE", "900"))
APP_ID = "alerts"

STOCK_TABLE = os.environ.get("ALERTS_STOCK_TABLE", "s3a://consumption/alerts_stock")
STOCK_CHECKPOINT = os.environ.get("ALERTS_STOCK_CHECKPOINT", "s3a://checkpoints/alerts_stock")
# À part de celui du pic : des offsets donnés pour orders.events seraient refusés sur inventory.events.
STOCK_STARTING_OFFSETS = os.environ.get("ALERTS_STOCK_STARTING_OFFSETS", "earliest")
STOCK_TRIGGER = f"{int(os.environ.get('STOCK_ALERTS_TRIGGER_SECONDS', '2'))} seconds"
LOW_STOCK_THRESHOLD = int(os.environ.get("LOW_STOCK_THRESHOLD", "5"))
STOCK_APP_ID = "alerts_stock"
# Watermark court (énoncé, rôle logistics) : l'alerte doit partir vite, un mouvement en retard de plus de 2 min est écarté.
STOCK_WATERMARK = "2 minutes"
MOVEMENTS = ("stock_reserved", "stock_released", "stock_confirmed", "stock_adjusted")

TABLE_SCHEMA = StructType(
    [
        StructField("alert_id", StringType()),
        StructField("type", StringType()),
        StructField("severity", StringType()),
        StructField("window_start", TimestampType()),
        StructField("window_end", TimestampType()),
        StructField("value", LongType()),
        StructField("threshold", LongType()),
        StructField("message", StringType()),
        StructField("detected_at", TimestampType()),
        StructField("updated_at", TimestampType()),
    ]
)


STOCK_SCHEMA = StructType(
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
                    StructField("product_id", LongType()),
                    StructField("warehouse_id", LongType()),
                    StructField("available_quantity", LongType()),
                ]
            ),
        ),
    ]
)

STOCK_TABLE_SCHEMA = StructType(
    [
        StructField("alert_id", StringType()),
        StructField("type", StringType()),
        StructField("severity", StringType()),
        StructField("product_id", LongType()),
        StructField("warehouse_id", LongType()),
        StructField("window_start", TimestampType()),
        StructField("window_end", TimestampType()),
        StructField("value", LongType()),
        StructField("threshold", LongType()),
        StructField("message", StringType()),
        StructField("updated_at", TimestampType()),
    ]
)


def order_peaks(windows_df, threshold):
    return windows_df.where(F.col("orders") > threshold).select(
        # Une alerte par type et par minute : rejouer ou compléter la minute met à jour la même alerte.
        F.concat_ws(":", F.lit("pic_commandes"), F.date_format("window_start", "yyyy-MM-dd'T'HH:mm'Z'")).alias("alert_id"),
        F.lit("pic_commandes").alias("type"),
        F.lit("attention").alias("severity"),
        "window_start",
        "window_end",
        F.col("orders").alias("value"),
        F.lit(threshold).cast("long").alias("threshold"),
        F.format_string("%d commandes en une minute, seuil %d", "orders", F.lit(threshold)).alias("message"),
    )


def parse_stock(raw_df):
    counted = (
        (F.size("errors") == 0)
        & F.col("event_type").isin(*MOVEMENTS)
        & F.col("payload.product_id").isNotNull()
        & F.col("payload.warehouse_id").isNotNull()
        & F.col("payload.available_quantity").isNotNull()
    )
    events = (
        raw_df.withColumn("errors", errors_udf("value"))
        .select(F.from_json(F.col("value").cast("string"), STOCK_SCHEMA).alias("e"), "errors")
        .select("e.*", "errors")
        # Même règle que la quarantaine du staging.
        .observe("qualite", F.count(F.lit(1)).alias("lus"), F.count(F.when(F.size("errors") > 0, True)).alias("rejetes"))
    )
    return events.where(counted).select(
        "event_id",
        F.to_timestamp("event_time").alias("event_ts"),
        F.col("payload.product_id").alias("product_id"),
        F.col("payload.warehouse_id").alias("warehouse_id"),
        F.col("payload.available_quantity").alias("available_quantity"),
    )


def low_stock(stock_df, threshold):
    minute = F.date_format("window_start", "yyyy-MM-dd'T'HH:mm'Z'")
    return (
        stock_df.withWatermark("event_ts", STOCK_WATERMARK)
        # Le minimum ne change pas avec un doublon ; l'écarter évite seulement de réécrire l'alerte.
        .dropDuplicatesWithinWatermark(["event_id"])
        .groupBy(F.window("event_ts", "1 minute"), "product_id", "warehouse_id")
        # Le minimum de la minute ne dépend pas de l'ordre d'arrivée des mouvements, contrairement au dernier disponible.
        .agg(F.min("available_quantity").alias("value"))
        .select(F.col("window.start").alias("window_start"), F.col("window.end").alias("window_end"),
                "product_id", "warehouse_id", "value")
        .where(F.col("value") <= threshold)
        .select(
            F.concat_ws(":", F.lit("rupture_proche"), "product_id", "warehouse_id", minute).alias("alert_id"),
            F.lit("rupture_proche").alias("type"),
            F.when(F.col("value") == 0, "critique").otherwise("attention").alias("severity"),
            "product_id",
            "warehouse_id",
            "window_start",
            "window_end",
            "value",
            F.lit(threshold).cast("long").alias("threshold"),
            F.format_string("Produit %d, entrepôt %d : %d disponibles, seuil %d",
                            "product_id", "warehouse_id", "value", F.lit(threshold)).alias("message"),
        )
    )


def create_table(spark, path):
    DeltaTable.createIfNotExists(spark).location(path).addColumns(TABLE_SCHEMA).execute()


def create_stock_table(spark, path):
    DeltaTable.createIfNotExists(spark).location(path).addColumns(STOCK_TABLE_SCHEMA).execute()


def merge_alerts(spark, path, batch_df, batch_id):
    if batch_df.isEmpty():
        return
    now = F.current_timestamp()
    spark.conf.set("spark.databricks.delta.write.txnAppId", APP_ID)
    spark.conf.set("spark.databricks.delta.write.txnVersion", str(batch_id))
    try:
        (
            DeltaTable.forPath(spark, path)
            .alias("t")
            .merge(batch_df.withColumn("detected_at", now).withColumn("updated_at", now).alias("s"), "t.alert_id = s.alert_id")
            .whenMatchedUpdate(set={c: f"s.{c}" for c in ("value", "threshold", "message", "updated_at")})
            .whenNotMatchedInsertAll()
            .execute()
        )
    finally:
        spark.conf.unset("spark.databricks.delta.write.txnAppId")
        spark.conf.unset("spark.databricks.delta.write.txnVersion")


def main():
    spark = spark_session("alerts")
    spark.sparkContext.setLogLevel("WARN")
    spark.streams.addListener(ProgressLog("alerts"))
    serve_metrics()
    create_table(spark, TABLE)
    auto_compact(spark, TABLE)
    create_stock_table(spark, STOCK_TABLE)
    auto_compact(spark, STOCK_TABLE)

    def kafka(topic, starting_offsets):
        return (
            spark.readStream.format("kafka")
            .option("kafka.bootstrap.servers", os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092"))
            .option("subscribe", topic)
            .option("startingOffsets", starting_offsets)
            .load()
        )

    (
        order_peaks(orders_per_minute(parse_orders(kafka("orders.events", STARTING_OFFSETS), "order_created")), PEAK_PER_MINUTE)
        .writeStream.queryName("alerts")
        .outputMode("update")
        .foreachBatch(lambda df, batch_id: merge_alerts(spark, TABLE, df, batch_id))
        .option("checkpointLocation", CHECKPOINT)
        .trigger(processingTime="10 seconds")
        .start()
    )
    # Ajout et non MERGE, comme le KPI : 0,3 s par lot au lieu de 2 à 3 s, pour tenir la latence de l'alerte.
    # Les options txnAppId et txnVersion de l'ajout priment sur celles que merge_alerts pose dans la session.
    (
        low_stock(parse_stock(kafka("inventory.events", STOCK_STARTING_OFFSETS)), LOW_STOCK_THRESHOLD)
        .writeStream.queryName("alerts_stock")
        .outputMode("update")
        .foreachBatch(lambda df, batch_id: append_batch(STOCK_TABLE, df, batch_id, STOCK_APP_ID))
        .option("checkpointLocation", STOCK_CHECKPOINT)
        .trigger(processingTime=STOCK_TRIGGER)
        .start()
    )
    print(f"alertes seuil={PEAK_PER_MINUTE} commandes par minute table={TABLE}", flush=True)
    print(f"alertes stock seuil={LOW_STOCK_THRESHOLD} disponibles table={STOCK_TABLE}", flush=True)
    spark.streams.awaitAnyTermination()


if __name__ == "__main__":
    main()
