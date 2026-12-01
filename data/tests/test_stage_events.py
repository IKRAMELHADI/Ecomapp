import json
from datetime import datetime, timezone

import pytest
from delta.tables import DeltaTable

from events import event_errors, make_event, to_bytes
from ingest_raw import to_raw
from spark import spark_session
from stage_events import create_tables, stage_stream, write_batch

KAFKA_SCHEMA = "topic string, partition int, offset long, timestamp timestamp, key binary, value binary"


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-staging")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def order(order_id, total_cents=4990):
    moment = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
    return make_event("order_created", order_id, {"order_id": order_id, "total_cents": total_cents}, event_time=moment)


def raw_batch(spark, values, first_offset=0):
    rows = [("orders.events", 0, first_offset + n, datetime(2026, 12, 1, 9, 30), None, v) for n, v in enumerate(values)]
    return to_raw(spark.createDataFrame(rows, KAFKA_SCHEMA))


def tables(spark, tmp_path):
    paths = str(tmp_path / "events"), str(tmp_path / "quarantine")
    create_tables(spark, *paths)
    return paths


def test_event_errors():
    assert event_errors(to_bytes(order(1))) == []
    assert event_errors(bytearray(to_bytes(order(1)))) == []
    assert event_errors(to_bytes(order(1)).decode("utf-8")) == []
    assert event_errors(None) == ["message vide"]
    assert event_errors(b"\xff\xfe") == ["message non UTF-8"]
    assert event_errors(b'{"event_type": ') == ["JSON illisible"]
    assert event_errors(to_bytes(order(1, 49.9))) == ["total_cents doit être un entier positif en centimes"]


def test_batch_is_split_between_staging_and_quarantine(spark, tmp_path):
    events_path, quarantine_path = tables(spark, tmp_path)
    first, second = order(1), order(2)
    values = [to_bytes(first), to_bytes(first), to_bytes(second), b"pas du json", to_bytes(order(3, 49.9))]

    write_batch(spark, raw_batch(spark, values), 0, events_path, quarantine_path)

    staged = spark.read.format("delta").load(events_path).orderBy("aggregate_id").collect()
    bad = spark.read.format("delta").load(quarantine_path).orderBy("offset").collect()
    assert [r.event_id for r in staged] == [first["event_id"], second["event_id"]]
    assert json.loads(staged[0].payload) == {"order_id": 1, "total_cents": 4990}
    assert staged[0].event_time == datetime(2026, 12, 1, 9, 30)
    assert (staged[0].topic, staged[0].offset) == ("orders.events", 0)
    assert [(r.offset, r.errors) for r in bad] == [
        (3, ["JSON illisible"]),
        (4, ["total_cents doit être un entier positif en centimes"]),
    ]
    assert bytes(bad[0].value) == b"pas du json"


def test_duplicate_from_an_earlier_batch_is_not_inserted(spark, tmp_path):
    events_path, quarantine_path = tables(spark, tmp_path)
    first = order(1)

    write_batch(spark, raw_batch(spark, [to_bytes(first)]), 0, events_path, quarantine_path)
    write_batch(spark, raw_batch(spark, [to_bytes(first), to_bytes(order(2))], 1), 1, events_path, quarantine_path)

    assert spark.read.format("delta").load(events_path).count() == 2


def test_replayed_batch_writes_nothing(spark, tmp_path):
    events_path, quarantine_path = tables(spark, tmp_path)
    batch = raw_batch(spark, [to_bytes(order(1)), b"pas du json"])

    write_batch(spark, batch, 0, events_path, quarantine_path)
    write_batch(spark, batch, 0, events_path, quarantine_path)

    assert spark.read.format("delta").load(events_path).count() == 1
    assert spark.read.format("delta").load(quarantine_path).count() == 1
    assert DeltaTable.forPath(spark, quarantine_path).history().where("operation = 'WRITE'").count() == 1


def test_stream_from_raw_table(spark, tmp_path):
    raw_path = str(tmp_path / "raw")
    events_path, quarantine_path = tables(spark, tmp_path)
    first = order(1)
    raw_batch(spark, [to_bytes(first), to_bytes(first), b"\xff"]).write.format("delta").save(raw_path)

    query = stage_stream(spark, raw_path, events_path, quarantine_path, str(tmp_path / "checkpoint"))
    query.trigger(availableNow=True).start().awaitTermination()

    assert [r.event_id for r in spark.read.format("delta").load(events_path).collect()] == [first["event_id"]]
    assert [r.errors for r in spark.read.format("delta").load(quarantine_path).collect()] == [["message non UTF-8"]]
