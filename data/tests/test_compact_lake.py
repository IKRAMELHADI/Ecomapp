from datetime import datetime
from pathlib import Path

import pytest
from delta.tables import DeltaTable

from compact_lake import MIN_FILES, compact, fingerprint, needs_compaction, render, skip_reason, vacuum
from spark import AUTO_COMPACT, auto_compact, spark_session

MB = 1024 * 1024


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-compact")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def local_sizes(root):
    return {p.name: p.stat().st_size for p in Path(root).rglob("*.parquet") if "_delta_log" not in p.parts}


def small_appends(spark, uri, count):
    for n in range(count):
        df = spark.createDataFrame([(f"e{n}", "orders.events" if n % 2 else "web.events", n * 100)],
                                   "event_id string, topic string, amount_cents long")
        df.write.format("delta").mode("append").partitionBy("topic").save(uri)


def test_rule_keeps_tables_with_few_or_large_files():
    assert needs_compaction(MIN_FILES, MIN_FILES * MB)
    assert not needs_compaction(MIN_FILES - 1, 1000)
    assert not needs_compaction(40, 40 * 64 * MB)
    assert not needs_compaction(0, 0)


def test_tables_written_by_a_stream_are_left_to_it():
    assert skip_reason({AUTO_COMPACT: "true"}, 300, 300 * 1000) == "compactée par son flux"
    assert skip_reason({}, 3, 9 * MB) == "sous le seuil"
    assert skip_reason({AUTO_COMPACT: "false"}, 300, 300 * 1000) is None


def test_auto_compaction_runs_inside_the_writer(spark, tmp_path):
    uri = str(tmp_path / "raw")
    spark.conf.set("spark.databricks.delta.autoCompact.minNumFiles", "2")
    try:
        auto_compact(spark, uri)
        small_appends(spark, uri, 6)
    finally:
        spark.conf.unset("spark.databricks.delta.autoCompact.minNumFiles")
        spark.conf.unset("spark.databricks.delta.properties.defaults.autoOptimize.autoCompact")

    table = DeltaTable.forPath(spark, uri)
    assert table.detail().first().properties[AUTO_COMPACT] == "true"
    auto = table.history().where("operation = 'OPTIMIZE'").collect()
    assert auto and all(r.operationParameters["auto"] == "true" for r in auto)
    assert table.detail().first().numFiles < 6
    assert spark.read.format("delta").load(uri).count() == 6


def test_auto_compact_is_set_once_on_an_existing_table(spark, tmp_path):
    uri = str(tmp_path / "events")
    small_appends(spark, uri, 1)
    try:
        auto_compact(spark, uri)
        auto_compact(spark, uri)
    finally:
        spark.conf.unset("spark.databricks.delta.properties.defaults.autoOptimize.autoCompact")

    ops = [r.operation for r in DeltaTable.forPath(spark, uri).history().orderBy("version").collect()]
    assert ops == ["WRITE", "SET TBLPROPERTIES"]


def test_fingerprint_ignores_order_and_files_but_not_values(spark):
    schema = "event_id string, amount_cents long, tags map<string,string>"
    rows = [("e1", 100, {"src": "web"}), ("e2", 250, {})]
    same = spark.createDataFrame(rows[::-1], schema).repartition(2)
    changed = spark.createDataFrame([("e1", 100, {"src": "web"}), ("e2", 251, {})], schema)

    assert fingerprint(spark.createDataFrame(rows, schema).coalesce(1)) == fingerprint(same)
    assert fingerprint(changed) != fingerprint(same)
    assert fingerprint(changed)[0] == 2


def test_compaction_keeps_the_data_and_the_previous_version(spark, tmp_path):
    uri = str(tmp_path / "events")
    small_appends(spark, uri, 8)

    result = compact(spark, uri, lambda: local_sizes(uri))

    assert (result["version_avant"], result["version_apres"], result["tentatives"]) == (7, 8, 1)
    assert (result["fichiers_avant"], result["fichiers_apres"]) == (8, 2)
    assert result["octets_avant"] > result["octets_apres"] > 0
    assert (result["lignes"], result["identique"]) == (8, True)
    assert DeltaTable.forPath(spark, uri).history(1).first().operation == "OPTIMIZE"
    old = spark.read.format("delta").option("versionAsOf", 7).load(uri)
    assert len(old.inputFiles()) == 8 and old.count() == 8


def test_nothing_to_compact_creates_no_version(spark, tmp_path):
    uri = str(tmp_path / "single")
    spark.createDataFrame([("e1", 1)], "event_id string, amount_cents long").coalesce(1).write.format("delta").save(uri)

    assert compact(spark, uri, lambda: local_sizes(uri)) is None
    assert DeltaTable.forPath(spark, uri).history().count() == 1


def test_vacuum_keeps_files_inside_the_retention(spark, tmp_path):
    uri = str(tmp_path / "events")
    small_appends(spark, uri, 6)
    compact(spark, uri, lambda: local_sizes(uri))

    result = vacuum(spark, uri, lambda: local_sizes(uri))

    assert result == {"non_references": 6, "octets_non_references": result["octets_non_references"],
                      "supprimes": 0, "octets_supprimes": 0}
    assert len(local_sizes(uri)) == 8
    assert spark.read.format("delta").option("versionAsOf", 5).load(uri).count() == 6


def test_report_flags_a_changed_content():
    ok = {"table": "raw/kafka_events", "etat": "OK", "version_avant": 4, "version_apres": 5, "fichiers_avant": 300,
          "fichiers_apres": 6, "octets_avant": 3_000_000, "octets_apres": 2_400_000, "lecture_avant_ms": 2100,
          "lecture_apres_ms": 400, "lignes": 9000, "identique": True}
    bad = dict(ok, table="staging/events", identique=False, etat="ALERTE")
    vac = {"table": "raw/kafka_events", "non_references": 300, "octets_non_references": 3_000_000, "supprimes": 0,
           "octets_supprimes": 0}

    skipped = [{"table": "curated/olist/sales", "fichiers": 3, "octets": 9e6, "raison": "sous le seuil"}]
    text = render(datetime(2026, 12, 2, 9), [ok, bad], skipped, [vac], {"compaction_s": 40, "vacuum_s": 90})

    assert "État : **ALERTE**" in text
    assert "| `raw/kafka_events` | 4 → 5 | 300 → 6 | 10.0 Ko → 400.0 Ko | 2100 → 400 ms | 9000 | identique | OK |" in text
    assert "DIFFÉRENT | ALERTE |" in text
    assert "| `curated/olist/sales` | 3 | 3000.0 Ko | sous le seuil |" in text
    assert "| `raw/kafka_events` | 300 (3.00 Mo) | 0 (0.00 Mo) |" in text


def test_vacuum_after_the_retention_deletes_old_versions(spark, tmp_path):
    uri = str(tmp_path / "events")
    small_appends(spark, uri, 4)
    compact(spark, uri, lambda: local_sizes(uri))
    # Rétention ramenée à zéro sur cette seule table : c'est ce qui se passe au bout de 7 jours en vrai.
    spark.sql(f"ALTER TABLE delta.`{uri}` SET TBLPROPERTIES ('delta.deletedFileRetentionDuration' = 'interval 0 hours')")
    spark.conf.set("spark.databricks.delta.retentionDurationCheck.enabled", "false")
    try:
        result = vacuum(spark, uri, lambda: local_sizes(uri))
    finally:
        spark.conf.set("spark.databricks.delta.retentionDurationCheck.enabled", "true")

    assert (result["non_references"], result["supprimes"]) == (4, 4)
    assert result["octets_supprimes"] == result["octets_non_references"] > 0
    assert len(local_sizes(uri)) == 2
    with pytest.raises(Exception):
        spark.read.format("delta").option("versionAsOf", 3).load(uri).collect()
