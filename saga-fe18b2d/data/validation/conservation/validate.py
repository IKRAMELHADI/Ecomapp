# Durée de conservation : 61 jours d'événements bruts, purgés à 30 jours comme raw/kafka_events.
# Montre que le DELETE seul ne suffit pas (l'ancienne version reste lisible) et que VACUUM efface les fichiers.
# Depuis la racine du dépôt :
#   docker compose run --rm -e PYTHONPATH=/app -v ./data/validation/conservation:/validation \
#     --entrypoint python purge-lake /validation/validate.py
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from delta.tables import DeltaTable
from pyspark.sql import functions as F

from ingest_raw import to_raw
from load_olist_raw import minio_client
from purge_lake import purge
from spark import spark_session

OUT = Path(__file__).resolve().parent
NOW = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)
STAMP = f"{NOW:%Y%m%dT%H%M%SZ}"
RUN = OUT / f"run-{STAMP}"
PREFIX = f"preuve-conservation/{STAMP}/kafka_events"
URI = f"s3a://raw/{PREFIX}"
DAYS, PER_DAY, KEEP = 61, 20, 30
IDLE = 20


def emails(df):
    # Lit vraiment les messages : un count() seul serait servi par les statistiques du journal Delta.
    old = df.where(F.col("kafka_date") < F.date_sub(F.current_date(), KEEP)).select("value").collect()
    return sum(1 for r in old if b"@exemple.test" in bytes(r.value))


def parquet_files(client):
    return sorted(o.object_name for o in client.list_objects("raw", prefix=f"{PREFIX}/", recursive=True)
                  if o.object_name.endswith(".parquet"))


def main():
    RUN.mkdir(parents=True)
    spark = spark_session("preuve-conservation")
    spark.sparkContext.setLogLevel("ERROR")
    # Pour cette table seulement : VACUUM sans attendre les 7 jours de rétention.
    spark.conf.set("spark.databricks.delta.retentionDurationCheck.enabled", "false")
    client = minio_client()

    rows = [("orders.events", 0, age * PER_DAY + i, NOW - timedelta(days=age), f"c{i}".encode(),
             json.dumps({"event_id": f"{age}-{i}", "email": f"client{age}-{i}@exemple.test"}).encode())
            for age in range(DAYS) for i in range(PER_DAY)]
    kafka_df = spark.createDataFrame(rows, "topic string, partition int, offset long, timestamp timestamp, key binary, value binary")
    to_raw(kafka_df).write.format("delta").partitionBy("topic", "kafka_date").save(URI)
    expected_deleted = sum(PER_DAY for age in range(DAYS) if age > KEEP)
    files_before = parquet_files(client)
    cutoff = f"kafka_date={(NOW - timedelta(days=KEEP)).date()}"
    purged_files = [f for f in files_before if f.split("/")[-2] < cutoff]

    refused = purge(spark, URI, KEEP, "kafka_date", idle=IDLE)
    time.sleep(IDLE + 1)
    t = time.monotonic()
    done = purge(spark, URI, KEEP, "kafka_date", idle=IDLE)
    purge_s = round(time.monotonic() - t, 1)

    table = DeltaTable.forPath(spark, URI)
    old_emails = emails(spark.read.format("delta").option("versionAsOf", 0).load(URI))
    current = spark.read.format("delta").load(URI)
    current_oldest = current.agg(F.min("kafka_date")).first()[0]

    t = time.monotonic()
    table.vacuum(0)
    vacuum_s = round(time.monotonic() - t, 1)
    files_after = parquet_files(client)
    try:
        old_after_vacuum = f"lisible ({emails(spark.read.format('delta').option('versionAsOf', 0).load(URI))} e-mails)"
    except Exception as e:
        old_after_vacuum = "illisible" if "FileNotFound" in str(e) or "No such file" in str(e) else str(e)[:300]
    current_after = spark.read.format("delta").load(URI).count()

    for name in [o.object_name for o in client.list_objects("raw", prefix=f"{PREFIX}/", recursive=True)]:
        client.remove_object("raw", name)
    spark.stop()

    checks = [
        ("table écrite il y a moins de 20 s : purge refusée, flux supposé actif", refused["etat"] == "flux actif"),
        (f"purge : les {expected_deleted} lignes de plus de {KEEP} jours supprimées, les autres gardées",
         done["etat"] == "purgee" and done["supprimees"] == expected_deleted
         and done["restantes"] == DAYS * PER_DAY - expected_deleted),
        (f"plus aucune ligne de plus de {KEEP} jours dans la version courante",
         str(current_oldest) >= str((NOW - timedelta(days=KEEP)).date())),
        ("avant VACUUM, les e-mails des lignes purgées restent lisibles dans la version d'avant", old_emails == expected_deleted),
        (f"VACUUM efface les fichiers des {DAYS - KEEP - 1} jours purgés, et seulement eux",
         set(files_after) == set(files_before) - set(purged_files) and len(purged_files) >= DAYS - KEEP - 1),
        ("après VACUUM, la version d'avant la purge n'est plus lisible : fichiers effacés", old_after_vacuum == "illisible"),
        ("la version courante reste intacte après VACUUM", current_after == done["restantes"]),
    ]
    state = "OK" if all(ok for _, ok in checks) else "ECHEC"
    results = {
        "execution_utc": STAMP, "etat": state, "controles": [{"controle": c, "ok": ok} for c, ok in checks],
        "table": URI, "jours": DAYS, "lignes_par_jour": PER_DAY, "conservation_jours": KEEP,
        "refus": refused, "purge": done, "purge_s": purge_s, "lignes_anciennes_avant_vacuum": old_emails,
        "jour_le_plus_ancien": str(current_oldest), "fichiers_avant": len(files_before), "fichiers_apres": len(files_after),
        "vacuum_s": vacuum_s, "ancienne_version_apres_vacuum": old_after_vacuum,
    }
    (RUN / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    lines = [
        "# Durée de conservation (D6b)",
        "",
        f"Exécution UTC : {STAMP}. Statut : **{state}**.",
        "",
        f"Une table au format de `raw/kafka_events` reçoit {DAYS} jours d'événements, {PER_DAY} par jour, avec une adresse "
        f"e-mail fictive dans chaque message. Elle est purgée par la même fonction que `purge-lake`, à {KEEP} jours, "
        "puis passée à `VACUUM` sans délai de rétention (réglage réservé à cette table de preuve ; le lake garde 7 jours).",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        "| Mesure | Valeur |",
        "|---|---|",
        f"| Lignes supprimées / gardées | {done.get('supprimees')} / {done.get('restantes')} |",
        f"| Jour le plus ancien après purge | {current_oldest} |",
        f"| E-mails des lignes supprimées encore lisibles par time travel avant VACUUM | {old_emails} |",
        f"| Version d'avant la purge, après VACUUM | {old_after_vacuum} |",
        f"| Fichiers Parquet avant / après VACUUM | {len(files_before)} / {len(files_after)} |",
        f"| Durée de la purge / du VACUUM | {purge_s} s / {vacuum_s} s |",
        "",
        "La table de preuve est supprimée à la fin du run.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for c, ok in checks:
        print(f"conservation {'OK' if ok else 'ECHEC'} {c}", flush=True)
    print(f"conservation etat={state} rapport={RUN}", flush=True)
    return 0 if state == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
