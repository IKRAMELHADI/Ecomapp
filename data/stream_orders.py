import json
import os

from delta.tables import DeltaTable
from pyspark.sql import functions as F
from pyspark.sql.streaming import StreamingQueryListener
from pyspark.sql.types import IntegerType, LongType, StringType, StructField, StructType, TimestampType

from spark import spark_session

TABLE = os.environ.get("ORDERS_PER_MINUTE_TABLE", "s3a://consumption/orders_per_minute")
CHECKPOINT = os.environ.get("ORDERS_PER_MINUTE_CHECKPOINT", "s3a://checkpoints/orders_per_minute")
# Utilisé seulement au premier démarrage ; ensuite le checkpoint fait foi.
STARTING_OFFSETS = os.environ.get("ORDERS_STARTING_OFFSETS", "earliest")
APP_ID = "orders_per_minute"
# Retard maximum accepté : au-delà, un événement est écarté et compté dans numRowsDroppedByWatermark.
WATERMARK = "10 minutes"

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
                ]
            ),
        ),
    ]
)

TABLE_SCHEMA = StructType(
    [
        StructField("window_start", TimestampType()),
        StructField("window_end", TimestampType()),
        StructField("orders", LongType()),
        StructField("revenue_cents", LongType()),
        StructField("updated_at", TimestampType()),
    ]
)


def parse_orders(raw_df):
    events = raw_df.select(F.from_json(F.col("value").cast("string"), ORDER_SCHEMA).alias("e")).select("e.*")
    return events.where(
        (F.col("event_type") == "order_created")
        & F.col("event_id").isNotNull()
        & F.col("payload.total_cents").isNotNull()
    ).select(
        "event_id",
        F.to_timestamp("event_time").alias("event_ts"),
        F.col("payload.total_cents").alias("total_cents"),
    )


def orders_per_minute(orders_df):
    return (
        orders_df.withWatermark("event_ts", WATERMARK)
        .dropDuplicatesWithinWatermark(["event_id"])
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


def merge_batch(spark, path, batch_df, batch_id):
    if batch_df.isEmpty():
        return
    # En mode update, chaque lot porte la valeur complète des fenêtres modifiées : le MERGE remplace, il n'additionne pas.
    # txnAppId/txnVersion font ignorer par Delta un lot déjà écrit, rejoué après une reprise sur checkpoint.
    spark.conf.set("spark.databricks.delta.write.txnAppId", APP_ID)
    spark.conf.set("spark.databricks.delta.write.txnVersion", str(batch_id))
    try:
        (
            DeltaTable.forPath(spark, path)
            .alias("t")
            .merge(batch_df.withColumn("updated_at", F.current_timestamp()).alias("s"), "t.window_start = s.window_start")
            .whenMatchedUpdateAll()
            .whenNotMatchedInsertAll()
            .execute()
        )
    finally:
        spark.conf.unset("spark.databricks.delta.write.txnAppId")
        spark.conf.unset("spark.databricks.delta.write.txnVersion")


def offset_total(offsets):
    if not offsets:
        return 0
    return sum(sum(parts.values()) for parts in json.loads(offsets).values())


class ProgressLog(StreamingQueryListener):
    def onQueryStarted(self, event):
        print(f"query started id={event.id}", flush=True)

    def onQueryProgress(self, event):
        p = event.progress
        dropped = sum(s.numRowsDroppedByWatermark for s in p.stateOperators)
        source = p.sources[0]
        offsets = offset_total(source.endOffset)
        # Sans maxOffsetsPerTrigger, Spark lit tout ce qui est disponible : ce lag reste nul et le vrai lag
        # se mesure de l'extérieur (offsets Kafka moins offsets= ci-dessous).
        lag = max(offset_total(source.latestOffset) - offsets, 0)
        print(
            f"batch={p.batchId} input_rows={p.numInputRows} "
            f"input_rate={p.inputRowsPerSecond:.1f}/s processed_rate={p.processedRowsPerSecond:.1f}/s "
            f"duration_ms={p.durationMs.get('triggerExecution', 0)} dropped_late={dropped} "
            f"offsets={offsets} lag={lag}",
            flush=True,
        )

    def onQueryIdle(self, event):
        pass

    def onQueryTerminated(self, event):
        print(f"query terminated id={event.id} exception={event.exception}", flush=True)


def main():
    spark = spark_session("stream_orders")
    spark.sparkContext.setLogLevel("WARN")
    spark.streams.addListener(ProgressLog())
    create_table(spark, TABLE)

    raw_df = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092"))
        .option("subscribe", "orders.events")
        .option("startingOffsets", STARTING_OFFSETS)
        .load()
    )
    query = (
        orders_per_minute(parse_orders(raw_df))
        .writeStream.outputMode("update")
        .foreachBatch(lambda df, batch_id: merge_batch(spark, TABLE, df, batch_id))
        .option("checkpointLocation", CHECKPOINT)
        .trigger(processingTime="10 seconds")
        .start()
    )
    query.awaitTermination()


if __name__ == "__main__":
    main()
