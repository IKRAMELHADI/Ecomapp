import json
import os

from delta.tables import DeltaTable
from prometheus_client import Counter, Gauge, Histogram, start_http_server
from pyspark.sql import SparkSession
from pyspark.sql.streaming import StreamingQueryListener

# Versions alignées sur pyspark 3.5.9 (Scala 2.12, Hadoop 3.3.4 embarqué) et delta-spark 3.3.3.
AUTO_COMPACT = "delta.autoOptimize.autoCompact"
CHECKPOINT_INTERVAL = "delta.checkpointInterval"

PACKAGES = [
    "org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.9",
    "io.delta:delta-spark_2.12:3.3.3",
    "org.apache.hadoop:hadoop-aws:3.3.4",
]

# Label « stream » et non « job » : Prometheus ajoute déjà son propre label job à chaque cible.
INPUT_ROWS = Counter("aquasave_stream_input_rows", "Lignes lues par le flux", ["stream"])
REJECTED = Counter("aquasave_stream_rejected_events", "Événements rejetés par le contrôle", ["stream"])
OTHER_CURRENCY = Counter("aquasave_stream_other_currency_events", "Événements écartés du KPI car pas en euros",
                         ["stream"])
LATE = Counter("aquasave_stream_late_events", "Événements écartés par le watermark", ["stream"])
BATCH_SECONDS = Histogram("aquasave_stream_batch_duration_seconds", "Durée d'un lot", ["stream"],
                          buckets=(0.5, 1, 2, 3, 5, 10, 30, 60))
LAST_BATCH = Gauge("aquasave_stream_last_batch_timestamp_seconds", "Heure de fin du dernier lot", ["stream"])


def spark_session(app):
    return (
        SparkSession.builder.appName(app)
        .master(os.environ.get("SPARK_MASTER", "local[*]"))
        # 1 Go, la valeur par défaut de Spark ; le compose en donne plus aux jobs qui parcourent tout le lake.
        .config("spark.driver.memory", os.environ.get("SPARK_DRIVER_MEMORY", "1g"))
        .config("spark.jars.packages", ",".join(PACKAGES))
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.sql.session.timeZone", "UTC")
        # Date illisible : null au lieu d'une exception.
        .config("spark.sql.legacy.timeParserPolicy", "CORRECTED")
        # Une partition d'état par partition Kafka ; figé une fois le checkpoint créé.
        .config("spark.sql.shuffle.partitions", "3")
        .config("spark.hadoop.fs.s3a.endpoint", os.environ.get("MINIO_ENDPOINT", "http://minio:9000"))
        .config("spark.hadoop.fs.s3a.access.key", os.environ.get("MINIO_ACCESS_KEY", ""))
        .config("spark.hadoop.fs.s3a.secret.key", os.environ.get("MINIO_SECRET_KEY", ""))
        .config("spark.hadoop.fs.s3a.path.style.access", "true")
        .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")
        .getOrCreate()
    )


def clear_delta_cache(spark):
    # Delta garde en mémoire l'état de chaque table ouverte, environ 7 Mo par table mesurés le 15/12. Un job qui
    # parcourt tout le lake remplissait ainsi son tas de 1 Go vers la 127e table : il vide ce cache à chaque table.
    spark._jvm.org.apache.spark.sql.delta.DeltaLog.clearCache()


def auto_compact(spark, path):
    # Le LogStore S3 ne protège qu'un seul écrivain : le flux compacte lui-même sa table.
    # Le réglage par défaut couvre une table créée au premier lot.
    spark.conf.set(f"spark.databricks.delta.properties.defaults.{AUTO_COMPACT.removeprefix('delta.')}", "true")
    if DeltaTable.isDeltaTable(spark, path):
        if DeltaTable.forPath(spark, path).detail().first().properties.get(AUTO_COMPACT) != "true":
            spark.sql(f"ALTER TABLE delta.`{path}` SET TBLPROPERTIES ('{AUTO_COMPACT}' = 'true')")


def checkpoint_interval(spark, path, interval):
    # Delta réécrit un checkpoint de son journal toutes les 10 écritures par défaut, et ce lot-là est le plus lent.
    if not interval:
        return
    if DeltaTable.forPath(spark, path).detail().first().properties.get(CHECKPOINT_INTERVAL) != str(interval):
        spark.sql(f"ALTER TABLE delta.`{path}` SET TBLPROPERTIES ('{CHECKPOINT_INTERVAL}' = '{interval}')")


def offset_total(offsets):
    # Une source Delta n'a pas d'offsets Kafka, et pas toujours du JSON valide : elle compte 0.
    try:
        parsed = json.loads(offsets) if offsets else None
    except ValueError:
        return 0
    if not isinstance(parsed, dict):
        return 0
    return sum(sum(parts.values()) for parts in parsed.values() if isinstance(parts, dict))


def steps(progress):
    # Où part le temps d'un lot : traitement et écriture (addBatch), journal des offsets (walCommit), commit, état.
    parts = {k: v for k, v in progress.durationMs.items() if k != "triggerExecution"}
    parts["etat"] = sum(s.commitTimeMs for s in progress.stateOperators)
    return ",".join(f"{k}:{v}" for k, v in sorted(parts.items()))


def serve_metrics():
    start_http_server(int(os.environ.get("METRICS_PORT", "9108")))


class ProgressLog(StreamingQueryListener):
    def __init__(self, stream):
        self.stream = stream

    def onQueryStarted(self, event):
        print(f"query started id={event.id}", flush=True)

    def onQueryProgress(self, event):
        p = event.progress
        # Une application peut lancer plusieurs requêtes : chacune nommée a ses propres métriques.
        stream = getattr(p, "name", None) or self.stream
        dropped = sum(s.numRowsDroppedByWatermark for s in p.stateOperators)
        source = p.sources[0]
        offsets = offset_total(source.endOffset)
        # Sans maxOffsetsPerTrigger ce lag reste nul : le vrai lag est calculé par exporter.py.
        lag = max(offset_total(source.latestOffset) - offsets, 0)
        observed = {key: value for row in p.observedMetrics.values() for key, value in row.asDict().items()}
        INPUT_ROWS.labels(stream).inc(p.numInputRows)
        REJECTED.labels(stream).inc(observed.get("rejetes", 0))
        OTHER_CURRENCY.labels(stream).inc(observed.get("autre_devise", 0))
        LATE.labels(stream).inc(dropped)
        BATCH_SECONDS.labels(stream).observe(p.durationMs.get("triggerExecution", 0) / 1000)
        LAST_BATCH.labels(stream).set_to_current_time()
        print(
            f"batch={p.batchId} input_rows={p.numInputRows} "
            f"input_rate={p.inputRowsPerSecond:.1f}/s processed_rate={p.processedRowsPerSecond:.1f}/s "
            f"duration_ms={p.durationMs.get('triggerExecution', 0)} dropped_late={dropped} "
            f"offsets={offsets} lag={lag}{''.join(f' {k}={v}' for k, v in observed.items())} detail={steps(p)} stream={stream}",
            flush=True,
        )

    def onQueryIdle(self, event):
        pass

    def onQueryTerminated(self, event):
        print(f"query terminated id={event.id} exception={event.exception}", flush=True)
