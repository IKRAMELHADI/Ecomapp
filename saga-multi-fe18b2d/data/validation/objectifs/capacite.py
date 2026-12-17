"""Taille du lake par zone, et octets par événement dans les tables qui grossissent avec le trafic.

Lancé par validate.py dans l'image market-data, avec le compte lake-maintenance : le seul qui lit toutes les zones.
"""
import json

from delta.tables import DeltaTable

from load_olist_raw import minio_client
from spark import spark_session

BUCKETS = ["raw", "staging", "curated", "consumption", "checkpoints"]
TABLES = ["raw/kafka_events", "staging/events", "staging/quarantine_events"]


def main():
    client = minio_client()
    zones = {}
    for bucket in BUCKETS:
        sizes = [o.size for o in client.list_objects(bucket, recursive=True)]
        zones[bucket] = {"objets": len(sizes), "octets": sum(sizes)}

    spark = spark_session("capacite")
    spark.sparkContext.setLogLevel("ERROR")
    tables = {}
    for t in TABLES:
        detail = DeltaTable.forPath(spark, f"s3a://{t}").detail().first()
        tables[t] = {"lignes": spark.read.format("delta").load(f"s3a://{t}").count(),
                     "octets": detail.sizeInBytes, "fichiers": detail.numFiles}
    spark.stop()
    print(json.dumps({"zones": zones, "tables": tables}))


if __name__ == "__main__":
    main()
