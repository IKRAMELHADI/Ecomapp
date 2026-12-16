from datetime import date, timedelta

import pytest
from delta.tables import DeltaTable

from alerts import CART_TABLE_SCHEMA
from build_catalog import load_entries
from purge_lake import purge
from spark import spark_session


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-purge")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def events_table(spark, path, ages):
    rows = [(i, date.today() - timedelta(days=age)) for i, age in enumerate(ages)]
    spark.createDataFrame(rows, "id int, kafka_date date").write.format("delta").partitionBy("kafka_date").save(path)
    return path


def test_purge_deletes_only_rows_past_the_retention(spark, tmp_path):
    path = events_table(spark, str(tmp_path / "events"), [0, 10, 30, 31, 45, 45])

    r = purge(spark, path, 30, "kafka_date", idle=0)

    assert (r["etat"], r["supprimees"], r["restantes"]) == ("purgee", 3, 3)
    kept = sorted(row.id for row in spark.read.format("delta").load(path).collect())
    assert kept == [0, 1, 2]


def test_purge_refuses_a_table_written_moments_ago(spark, tmp_path):
    path = events_table(spark, str(tmp_path / "busy"), [0, 40])

    r = purge(spark, path, 30, "kafka_date", idle=120)

    assert r["etat"] == "flux actif"
    assert spark.read.format("delta").load(path).count() == 2


def test_nothing_expired_leaves_no_empty_commit(spark, tmp_path):
    path = events_table(spark, str(tmp_path / "fresh"), [0, 1])
    before = DeltaTable.forPath(spark, path).history(1).first().version

    r = purge(spark, path, 30, "kafka_date", idle=0)

    assert (r["supprimees"], r["version"]) == (0, before)


def test_purge_rules_target_real_tables():
    rules = {e["chemin"]: e["purge"] for e in load_entries() if "purge" in e}

    assert rules == {
        "raw/kafka_events": {"jours": 30, "colonne": "kafka_date"},
        "staging/events": {"jours": 365, "colonne": "kafka_ts"},
        "staging/quarantine_events": {"jours": 30, "colonne": "kafka_ts"},
        "consumption/cart_sessions": {"jours": 365, "colonne": "window_start"},
    }
    assert "window_start" in CART_TABLE_SCHEMA.fieldNames()
