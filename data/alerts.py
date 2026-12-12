import os

from delta.tables import DeltaTable
from pyspark.sql import functions as F
from pyspark.sql.types import LongType, StringType, StructField, StructType, TimestampType

from spark import ProgressLog, auto_compact, serve_metrics, spark_session
from stream_orders import orders_per_minute, parse_orders

TABLE = os.environ.get("ALERTS_TABLE", "s3a://consumption/alerts")
CHECKPOINT = os.environ.get("ALERTS_CHECKPOINT", "s3a://checkpoints/alerts")
STARTING_OFFSETS = os.environ.get("ALERTS_STARTING_OFFSETS", "earliest")
PEAK_PER_MINUTE = int(os.environ.get("ORDER_PEAK_PER_MINUTE", "900"))
APP_ID = "alerts"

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


def create_table(spark, path):
    DeltaTable.createIfNotExists(spark).location(path).addColumns(TABLE_SCHEMA).execute()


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

    raw_df = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092"))
        .option("subscribe", "orders.events")
        .option("startingOffsets", STARTING_OFFSETS)
        .load()
    )
    query = (
        order_peaks(orders_per_minute(parse_orders(raw_df, "order_created")), PEAK_PER_MINUTE)
        .writeStream.outputMode("update")
        .foreachBatch(lambda df, batch_id: merge_alerts(spark, TABLE, df, batch_id))
        .option("checkpointLocation", CHECKPOINT)
        .trigger(processingTime="10 seconds")
        .start()
    )
    print(f"alertes seuil={PEAK_PER_MINUTE} commandes par minute table={TABLE}", flush=True)
    query.awaitTermination()


if __name__ == "__main__":
    main()
