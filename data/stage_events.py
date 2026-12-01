import json
import os
import time

from delta.tables import DeltaTable
from pyspark.sql import functions as F
from pyspark.sql.types import (
    ArrayType,
    BinaryType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

from events import check_event
from spark import ProgressLog, spark_session

RAW_TABLE = os.environ.get("RAW_EVENTS_TABLE", "s3a://raw/kafka_events")
EVENTS_TABLE = os.environ.get("STAGING_EVENTS_TABLE", "s3a://staging/events")
QUARANTINE_TABLE = os.environ.get("QUARANTINE_EVENTS_TABLE", "s3a://staging/quarantine_events")
CHECKPOINT = os.environ.get("STAGING_EVENTS_CHECKPOINT", "s3a://checkpoints/staging_events")

APP_ID = "staging_events"

# Le payload reste en texte JSON : les tables typées par domaine sont le travail de la zone curated.
ENVELOPE = StructType(
    [
        StructField("event_id", StringType()),
        StructField("event_type", StringType()),
        StructField("schema_version", IntegerType()),
        StructField("event_time", StringType()),
        StructField("aggregate_id", StringType()),
        StructField("correlation_id", StringType()),
        StructField("payload", StringType()),
    ]
)

EVENTS_SCHEMA = StructType(
    [
        StructField("event_id", StringType()),
        StructField("event_type", StringType()),
        StructField("schema_version", IntegerType()),
        StructField("event_time", TimestampType()),
        StructField("aggregate_id", StringType()),
        StructField("correlation_id", StringType()),
        StructField("payload", StringType()),
        StructField("topic", StringType()),
        StructField("partition", IntegerType()),
        StructField("offset", LongType()),
        StructField("kafka_ts", TimestampType()),
        StructField("staged_at", TimestampType()),
    ]
)

QUARANTINE_SCHEMA = StructType(
    [
        StructField("topic", StringType()),
        StructField("partition", IntegerType()),
        StructField("offset", LongType()),
        StructField("kafka_ts", TimestampType()),
        StructField("key", BinaryType()),
        StructField("value", BinaryType()),
        StructField("errors", ArrayType(StringType())),
        StructField("quarantined_at", TimestampType()),
    ]
)


def event_errors(value):
    # Mêmes règles que le producteur (check_event), plus les cas où le message n'est même pas lisible.
    if value is None:
        return ["message vide"]
    try:
        text = bytes(value).decode("utf-8")
    except UnicodeDecodeError:
        return ["message non UTF-8"]
    try:
        event = json.loads(text)
    except ValueError:
        return ["JSON illisible"]
    return check_event(event)


errors_udf = F.udf(event_errors, ArrayType(StringType()))


def valid_events(checked_df):
    envelope = F.from_json(F.col("value").cast("string"), ENVELOPE)
    return (
        checked_df.where(F.size("errors") == 0)
        .select(envelope.alias("e"), "topic", "partition", "offset", "kafka_ts")
        .select(
            "e.event_id",
            "e.event_type",
            "e.schema_version",
            F.to_timestamp("e.event_time").alias("event_time"),
            "e.aggregate_id",
            "e.correlation_id",
            "e.payload",
            "topic",
            "partition",
            "offset",
            "kafka_ts",
            F.current_timestamp().alias("staged_at"),
        )
    )


def quarantined(checked_df):
    return checked_df.where(F.size("errors") > 0).select(
        "topic", "partition", "offset", "kafka_ts", "key", "value", "errors", F.current_timestamp().alias("quarantined_at")
    )


def create_tables(spark, events_path, quarantine_path):
    DeltaTable.createIfNotExists(spark).location(events_path).addColumns(EVENTS_SCHEMA).execute()
    DeltaTable.createIfNotExists(spark).location(quarantine_path).addColumns(QUARANTINE_SCHEMA).execute()


def write_batch(spark, batch_df, batch_id, events_path, quarantine_path):
    checked = batch_df.withColumn("errors", errors_udf("value")).persist()
    try:
        total = checked.count()
        if total == 0:
            return
        bad = quarantined(checked)
        (
            bad.write.format("delta")
            .mode("append")
            .option("txnAppId", APP_ID)
            .option("txnVersion", batch_id)
            .save(quarantine_path)
        )

        good = valid_events(checked).dropDuplicates(["event_id"])
        # Insertion seulement si l'event_id est inconnu : doublons écartés sans limite de temps, retardataires gardés.
        spark.conf.set("spark.databricks.delta.write.txnAppId", APP_ID)
        spark.conf.set("spark.databricks.delta.write.txnVersion", str(batch_id))
        try:
            (
                DeltaTable.forPath(spark, events_path)
                .alias("t")
                .merge(good.alias("s"), "t.event_id = s.event_id")
                .whenNotMatchedInsertAll()
                .execute()
            )
        finally:
            spark.conf.unset("spark.databricks.delta.write.txnAppId")
            spark.conf.unset("spark.databricks.delta.write.txnVersion")

        print(f"staging batch={batch_id} lus={total} valides_distincts={good.count()} quarantaine={bad.count()}", flush=True)
    finally:
        checked.unpersist()


def stage_stream(spark, raw_path, events_path, quarantine_path, checkpoint):
    return (
        spark.readStream.format("delta")
        .load(raw_path)
        .writeStream.foreachBatch(lambda df, batch_id: write_batch(spark, df, batch_id, events_path, quarantine_path))
        .option("checkpointLocation", checkpoint)
    )


def main():
    spark = spark_session("stage_events")
    spark.sparkContext.setLogLevel("WARN")
    spark.streams.addListener(ProgressLog())

    # La table raw n'existe qu'après le premier lot du job d'ingestion.
    while not DeltaTable.isDeltaTable(spark, RAW_TABLE):
        print(f"en attente de {RAW_TABLE}", flush=True)
        time.sleep(10)
    create_tables(spark, EVENTS_TABLE, QUARANTINE_TABLE)

    query = (
        stage_stream(spark, RAW_TABLE, EVENTS_TABLE, QUARANTINE_TABLE, CHECKPOINT)
        .trigger(processingTime="30 seconds")
        .start()
    )
    query.awaitTermination()


if __name__ == "__main__":
    main()
