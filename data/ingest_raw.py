import os

from pyspark.sql import functions as F

from events import TOPICS
from spark import ProgressLog, auto_compact, serve_metrics, spark_session

TABLE = os.environ.get("RAW_EVENTS_TABLE", "s3a://raw/kafka_events")
CHECKPOINT = os.environ.get("RAW_EVENTS_CHECKPOINT", "s3a://checkpoints/raw_kafka_events")
# earliest par défaut : la zone raw garde tout l'historique ; une preuve isolée part de latest.
STARTING_OFFSETS = os.environ.get("RAW_EVENTS_STARTING_OFFSETS", "earliest")


def to_raw(kafka_df):
    return kafka_df.select(
        "topic",
        "partition",
        "offset",
        F.col("timestamp").alias("kafka_ts"),
        "key",
        "value",
        F.get_json_object(F.col("value").cast("string"), "$.schema_version").cast("int").alias("schema_version"),
        F.current_timestamp().alias("ingested_at"),
        # Date Kafka : un message rejoué retombe dans la même partition.
        F.to_date("timestamp").alias("kafka_date"),
    )


def main():
    spark = spark_session("ingest_raw")
    spark.sparkContext.setLogLevel("WARN")
    spark.streams.addListener(ProgressLog("ingest_raw"))
    serve_metrics()
    auto_compact(spark, TABLE)

    kafka_df = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092"))
        .option("subscribe", ",".join(sorted(set(TOPICS.values()))))
        .option("startingOffsets", STARTING_OFFSETS)
        .load()
    )
    query = (
        to_raw(kafka_df)
        .writeStream.format("delta")
        .outputMode("append")
        .partitionBy("topic", "kafka_date")
        .option("checkpointLocation", CHECKPOINT)
        # Pas besoin de fraîcheur en raw : moins de petits fichiers.
        .trigger(processingTime="30 seconds")
        .start(TABLE)
    )
    query.awaitTermination()


if __name__ == "__main__":
    main()
