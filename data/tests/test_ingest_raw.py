from datetime import date, datetime

import pytest

from events import make_event, to_bytes
import ingest_raw
from ingest_raw import to_raw
from spark import spark_session

KAFKA_SCHEMA = "topic string, partition int, offset long, timestamp timestamp, key binary, value binary"


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-raw")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def kafka_rows(spark, rows):
    return spark.createDataFrame(rows, KAFKA_SCHEMA)


def test_message_is_kept_byte_for_byte(spark):
    value = to_bytes(make_event("order_created", 7, {"order_id": 7, "total_cents": 4990, "city": "Évry"}))
    df = kafka_rows(spark, [("orders.events", 2, 41, datetime(2026, 12, 1, 23, 59, 59), b"7", value)])

    row = to_raw(df).first()

    assert (row.topic, row.partition, row.offset, row.key) == ("orders.events", 2, 41, b"7")
    assert bytes(row.value) == value
    assert row.schema_version == 1
    assert row.kafka_date == date(2026, 12, 1)
    assert row.ingested_at is not None


def test_unreadable_message_is_kept_too(spark):
    df = kafka_rows(
        spark,
        [
            ("web.events", 0, 0, datetime(2026, 12, 1, 8, 0), None, b"pas du json"),
            ("web.events", 0, 1, datetime(2026, 12, 1, 8, 0), None, b"\xff\xfe"),
        ],
    )

    rows = to_raw(df).collect()

    assert [bytes(r.value) for r in rows] == [b"pas du json", b"\xff\xfe"]
    assert [r.schema_version for r in rows] == [None, None]


def test_raw_columns(spark):
    df = to_raw(kafka_rows(spark, []))

    assert df.columns == [
        "topic",
        "partition",
        "offset",
        "kafka_ts",
        "key",
        "value",
        "schema_version",
        "ingested_at",
        "kafka_date",
    ]


def test_raw_starts_from_the_oldest_kept_message_by_default():
    assert ingest_raw.STARTING_OFFSETS == "earliest"
