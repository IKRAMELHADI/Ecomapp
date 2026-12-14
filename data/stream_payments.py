import os

from delta.tables import DeltaTable
from pyspark.sql import functions as F
from pyspark.sql.types import IntegerType, LongType, StringType, StructField, StructType, TimestampType

from spark import ProgressLog, auto_compact, checkpoint_interval, serve_metrics, spark_session
from stream_orders import append_batch, errors_udf

# L'alerte par refus est écrite hors Spark par payment_failures.py, pour la cible p99 < 2 s du rôle service_account :
# un micro-lot coûte environ 1,3 s même presque vide (data/validation/payment-alerts, 14/12). Ici, les refus par minute.
PEAKS_TABLE = os.environ.get("PAYMENT_PEAKS_TABLE", "s3a://consumption/payment_peaks")
PEAKS_CHECKPOINT = os.environ.get("PAYMENT_PEAKS_CHECKPOINT", "s3a://checkpoints/payment_peaks")
STARTING_OFFSETS = os.environ.get("PAYMENTS_STARTING_OFFSETS", "earliest")
PEAK_PER_MINUTE = int(os.environ.get("PAYMENT_FAILURE_PEAK_PER_MINUTE", "20"))
# À 0,5 s, les lots s'enchaînent sans pause et le délai empire (mesuré le 13/12). D'où 2 s.
TRIGGER = f"{round(float(os.environ.get('PAYMENTS_TRIGGER_SECONDS', '2')) * 1000)} milliseconds"
# Réglages de latence, coupés par défaut : lot gardé en mémoire, checkpoint du journal Delta et compaction automatique
# moins fréquents. Mesurés le 14/12, ils coupent les lots les plus lents mais ralentissent la lecture de l'API.
CACHE_BATCH = os.environ.get("PAYMENTS_CACHE_BATCH", "false").lower() == "true"
DELTA_CHECKPOINT_INTERVAL = int(os.environ.get("PAYMENTS_DELTA_CHECKPOINT_INTERVAL") or 0) or None
AUTOCOMPACT_MIN_FILES = int(os.environ.get("PAYMENTS_AUTOCOMPACT_MIN_FILES") or 0) or None
# Durée de vie de l'état de déduplication (le « TTL sur l'état » de l'énoncé) : un paiement en retard de plus de
# 2 min est écarté et compté.
WATERMARK = "2 minutes"
PAYMENT_TYPES = ("payment_succeeded", "payment_failed")

# Identifiants en texte, comme en curated : un payment_id numérique comme un UUID est lu sans perte.
PAYMENT_SCHEMA = StructType(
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
                    StructField("payment_id", StringType()),
                    StructField("order_id", StringType()),
                    StructField("amount_cents", LongType()),
                    StructField("currency", StringType()),
                    StructField("reason", StringType()),
                ]
            ),
        ),
    ]
)

PEAKS_SCHEMA = StructType(
    [
        StructField("window_start", TimestampType()),
        StructField("window_end", TimestampType()),
        StructField("payments", LongType()),
        StructField("failures", LongType()),
        StructField("threshold", LongType()),
        StructField("alert_id", StringType()),
        StructField("severity", StringType()),
        StructField("message", StringType()),
        StructField("updated_at", TimestampType()),
    ]
)


def parse_payments(raw_df):
    counted = (
        (F.size("errors") == 0)
        & F.col("event_type").isin(*PAYMENT_TYPES)
        & F.col("payload.payment_id").isNotNull()
        & F.col("payload.amount_cents").isNotNull()
    )
    events = (
        raw_df.withColumn("errors", errors_udf("value"))
        .select(F.from_json(F.col("value").cast("string"), PAYMENT_SCHEMA).alias("e"), "errors")
        .select("e.*", "errors")
        # Même règle que la quarantaine du staging.
        .observe("qualite", F.count(F.lit(1)).alias("lus"), F.count(F.when(F.size("errors") > 0, True)).alias("rejetes"))
    )
    return events.where(counted).select(
        "event_type",
        F.to_timestamp("event_time").alias("event_ts"),
        F.col("payload.payment_id").alias("payment_id"),
    )


def unique_payments(payments_df):
    # Par payment_id et non par event_id : un paiement republié avec un nouvel event_id ne compte qu'une fois.
    return payments_df.withWatermark("event_ts", WATERMARK).dropDuplicatesWithinWatermark(["payment_id"])


def payment_peaks(payments_df, threshold):
    minute = F.date_format("window_start", "yyyy-MM-dd'T'HH:mm'Z'")
    alert = F.col("failures") > threshold
    return (
        unique_payments(payments_df)
        .groupBy(F.window("event_ts", "1 minute"))
        .agg(F.count(F.lit(1)).alias("payments"),
             F.count(F.when(F.col("event_type") == "payment_failed", True)).alias("failures"))
        .select(F.col("window.start").alias("window_start"), F.col("window.end").alias("window_end"), "payments",
                "failures")
        .select(
            "*",
            F.lit(threshold).cast("long").alias("threshold"),
            F.when(alert, F.concat_ws(":", F.lit("pic_echecs_paiement"), minute)).alias("alert_id"),
            F.when(alert, "critique").alias("severity"),
            F.when(alert, F.format_string("%d paiements refusés en une minute sur %d, seuil %d",
                                          "failures", "payments", F.lit(threshold))).alias("message"),
        )
    )


def create_table(spark, path, schema):
    DeltaTable.createIfNotExists(spark).location(path).addColumns(schema).execute()


def main():
    spark = spark_session("payments")
    spark.sparkContext.setLogLevel("WARN")
    spark.streams.addListener(ProgressLog("payments"))
    serve_metrics()
    create_table(spark, PEAKS_TABLE, PEAKS_SCHEMA)
    auto_compact(spark, PEAKS_TABLE)
    checkpoint_interval(spark, PEAKS_TABLE, DELTA_CHECKPOINT_INTERVAL)
    if AUTOCOMPACT_MIN_FILES:
        spark.conf.set("spark.databricks.delta.autoCompact.minNumFiles", str(AUTOCOMPACT_MIN_FILES))

    raw = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092"))
        .option("subscribe", "payments.events")
        .option("startingOffsets", STARTING_OFFSETS)
        .load()
    )
    (
        payment_peaks(parse_payments(raw), PEAK_PER_MINUTE)
        .writeStream.queryName("payment_peaks")
        .outputMode("update")
        .foreachBatch(lambda df, batch_id: append_batch(PEAKS_TABLE, df, batch_id, "payment_peaks", CACHE_BATCH))
        .option("checkpointLocation", PEAKS_CHECKPOINT)
        .trigger(processingTime=TRIGGER)
        .start()
    )
    print(f"paiements seuil={PEAK_PER_MINUTE} refus par minute lot={TRIGGER} table={PEAKS_TABLE} "
          f"cache={CACHE_BATCH} checkpoint_delta={DELTA_CHECKPOINT_INTERVAL or 'defaut'} "
          f"compaction_min={AUTOCOMPACT_MIN_FILES or 'defaut'}", flush=True)
    spark.streams.awaitAnyTermination()


if __name__ == "__main__":
    main()
