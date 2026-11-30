import os

from pyspark.sql import SparkSession

# Versions alignées sur pyspark 3.5.9 (Scala 2.12, Hadoop 3.3.4 embarqué) et delta-spark 3.3.3.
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
        # Une partition d'état par partition Kafka au lieu de 200 ; ne peut plus changer une fois le checkpoint créé.
        .config("spark.sql.shuffle.partitions", "3")
        .config("spark.hadoop.fs.s3a.endpoint", os.environ.get("MINIO_ENDPOINT", "http://minio:9000"))
        .config("spark.hadoop.fs.s3a.access.key", os.environ.get("MINIO_ROOT_USER", ""))
        .config("spark.hadoop.fs.s3a.secret.key", os.environ.get("MINIO_ROOT_PASSWORD", ""))
        .config("spark.hadoop.fs.s3a.path.style.access", "true")
        .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")
        .getOrCreate()
    )
