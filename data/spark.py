import json
import os

from delta.tables import DeltaTable
from pyspark.sql import SparkSession
from pyspark.sql.streaming import StreamingQueryListener

# Versions alignées sur pyspark 3.5.9 (Scala 2.12, Hadoop 3.3.4 embarqué) et delta-spark 3.3.3.
AUTO_COMPACT = "delta.autoOptimize.autoCompact"

PACKAGES = [
    "org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.9",
    "io.delta:delta-spark_2.12:3.3.3",
    "org.apache.hadoop:hadoop-aws:3.3.4",
]


def spark_session(app):
    return (
        SparkSession.builder.appName(app)
        .master(os.environ.get("SPARK_MASTER", "local[*]"))
        .config("spark.jars.packages", ",".join(PACKAGES))
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.sql.session.timeZone", "UTC")
        # Une date illisible donne null (puis un motif de rejet) au lieu d'une exception de compatibilité Spark 2.
        .config("spark.sql.legacy.timeParserPolicy", "CORRECTED")
        # Une partition d'état par partition Kafka au lieu de 200 ; ne peut plus changer une fois le checkpoint créé.
        .config("spark.sql.shuffle.partitions", "3")
        .config("spark.hadoop.fs.s3a.endpoint", os.environ.get("MINIO_ENDPOINT", "http://minio:9000"))
        .config("spark.hadoop.fs.s3a.access.key", os.environ.get("MINIO_ROOT_USER", ""))
        .config("spark.hadoop.fs.s3a.secret.key", os.environ.get("MINIO_ROOT_PASSWORD", ""))
        .config("spark.hadoop.fs.s3a.path.style.access", "true")
        .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")
        .getOrCreate()
    )


def auto_compact(spark, path):
    # Un flux compacte lui-même les petits fichiers de sa table : avec le LogStore S3 par défaut, un seul
    # programme doit écrire dans une table Delta, donc pas d'OPTIMIZE lancé à côté par un autre job.
    # Le réglage par défaut couvre une table que le flux créera à son premier lot.
    spark.conf.set(f"spark.databricks.delta.properties.defaults.{AUTO_COMPACT.removeprefix('delta.')}", "true")
    if DeltaTable.isDeltaTable(spark, path):
        if DeltaTable.forPath(spark, path).detail().first().properties.get(AUTO_COMPACT) != "true":
            spark.sql(f"ALTER TABLE delta.`{path}` SET TBLPROPERTIES ('{AUTO_COMPACT}' = 'true')")


def offset_total(offsets):
    # Offsets Kafka : {"topic": {"partition": offset}}. Les autres sources (Delta) n'ont pas cette forme et comptent 0 ;
    # pour une source Delta, latestOffset n'est même pas du JSON valide.
    try:
        parsed = json.loads(offsets) if offsets else None
    except ValueError:
        return 0
    if not isinstance(parsed, dict):
        return 0
    return sum(sum(parts.values()) for parts in parsed.values() if isinstance(parts, dict))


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
        # Compteurs déclarés par les jobs avec DataFrame.observe (ex. lus et rejetés).
        observed = "".join(
            f" {key}={value}" for row in p.observedMetrics.values() for key, value in row.asDict().items()
        )
        print(
            f"batch={p.batchId} input_rows={p.numInputRows} "
            f"input_rate={p.inputRowsPerSecond:.1f}/s processed_rate={p.processedRowsPerSecond:.1f}/s "
            f"duration_ms={p.durationMs.get('triggerExecution', 0)} dropped_late={dropped} "
            f"offsets={offsets} lag={lag}{observed}",
            flush=True,
        )

    def onQueryIdle(self, event):
        pass

    def onQueryTerminated(self, event):
        print(f"query terminated id={event.id} exception={event.exception}", flush=True)
