import os

from delta.tables import DeltaTable
from pyspark.sql import functions as F

from build_catalog import load_entries
from spark import spark_session

# Le LogStore S3 ne protège qu'un écrivain : un commit récent veut dire que le flux tourne sans doute encore.
IDLE_SECONDS = int(os.environ.get("PURGE_IDLE_SECONDS", "120"))


def expired(column, days):
    return F.to_date(column) < F.date_sub(F.current_date(), days)


def idle_seconds(table):
    age = F.unix_timestamp(F.current_timestamp()) - F.unix_timestamp("timestamp")
    return table.history(1).select(age.alias("age")).first().age


def purge(spark, uri, days, column, idle=IDLE_SECONDS):
    table = DeltaTable.forPath(spark, uri)
    age = idle_seconds(table)
    if age < idle:
        return {"table": uri, "etat": "flux actif", "dernier_commit_s": age}
    old = table.toDF().where(expired(column, days)).count()
    # Pas de DELETE sans ligne à supprimer : pas de commit vide dans l'historique.
    if old:
        table.delete(expired(column, days))
    return {"table": uri, "etat": "purgee", "supprimees": old, "restantes": table.toDF().count(),
            "version": table.history(1).first().version}


def main():
    spark = spark_session("purge_lake")
    spark.sparkContext.setLogLevel("WARN")
    results = []
    for e in load_entries():
        if "purge" not in e:
            continue
        uri = f"s3a://{e['chemin']}"
        if not DeltaTable.isDeltaTable(spark, uri):
            print(f"purge table={e['chemin']} etat=absente", flush=True)
            continue
        r = purge(spark, uri, e["purge"]["jours"], e["purge"]["colonne"])
        results.append(r)
        print(f"purge table={e['chemin']} jours={e['purge']['jours']} "
              + " ".join(f"{k}={v}" for k, v in r.items() if k != "table"), flush=True)
    spark.stop()
    return 1 if any(r["etat"] != "purgee" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
