import os
from datetime import datetime, timezone

import pytest
from delta.tables import DeltaTable

from alerts import create_table, merge_alerts, order_peaks
from events import make_event, to_bytes
from spark import spark_session
from stream_orders import orders_per_minute, parse_orders


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-alerts")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def order(order_id, minute, second=0):
    moment = datetime(2026, 11, 30, 12, minute, second, tzinfo=timezone.utc)
    return make_event("order_created", order_id, {"order_id": order_id, "total_cents": 1000, "currency": "EUR"},
                      event_time=moment)


def windows(spark, rows):
    return spark.createDataFrame(
        [(datetime(2026, 11, 30, 12, m), datetime(2026, 11, 30, 12, m + 1), n, n * 1000) for m, n in rows],
        "window_start timestamp, window_end timestamp, orders long, revenue_cents long",
    )


def alerts(spark, path):
    return [r.asDict() for r in spark.read.format("delta").load(path).orderBy("window_start").collect()]


def test_only_minutes_above_the_threshold_raise_an_alert(spark):
    rows = order_peaks(windows(spark, [(0, 3), (1, 2), (2, 1)]), 2).collect()

    assert [(r.alert_id, r.type, r.value, r.threshold, r.message) for r in rows] == [
        ("pic_commandes:2026-11-30T12:00Z", "pic_commandes", 3, 2, "3 commandes en une minute, seuil 2")
    ]


def test_one_alert_per_minute_updated_as_the_minute_fills(spark, tmp_path):
    source, path = tmp_path / "source", str(tmp_path / "alerts")
    source.mkdir()
    first = order(1, 0, 5)
    batches = [[first, first, order(2, 0, 10), order(3, 0, 20)], [order(4, 0, 40), order(5, 1, 5)]]
    for n, events in enumerate(batches):
        f = source / f"{n}.json"
        f.write_bytes(b"\n".join(to_bytes(e) for e in events))
        os.utime(f, (1_800_000_000 + n, 1_800_000_000 + n))
    create_table(spark, path)

    seen = []
    def write(df, batch_id):
        merge_alerts(spark, path, df, batch_id)
        # Spark ajoute un lot sans données pour faire avancer le watermark.
        if not df.isEmpty():
            seen.append(alerts(spark, path))

    query = (
        order_peaks(orders_per_minute(parse_orders(spark.readStream.option("maxFilesPerTrigger", 1).text(str(source)),
                                                     "order_created")), 2)
        .writeStream.outputMode("update")
        .foreachBatch(write)
        .option("checkpointLocation", str(tmp_path / "checkpoint"))
        .trigger(availableNow=True)
        .start()
    )
    query.awaitTermination()

    assert [[(a["alert_id"], a["value"]) for a in rows] for rows in seen] == [
        [("pic_commandes:2026-11-30T12:00Z", 3)],
        [("pic_commandes:2026-11-30T12:00Z", 4)],
    ]
    first_seen, last_seen = seen[0][0], seen[1][0]
    assert last_seen["detected_at"] == first_seen["detected_at"]
    assert last_seen["updated_at"] > first_seen["updated_at"]


def test_replayed_batch_is_ignored(spark, tmp_path):
    path = str(tmp_path / "alerts")
    create_table(spark, path)

    merge_alerts(spark, path, order_peaks(windows(spark, [(0, 5)]), 2), 0)
    merge_alerts(spark, path, order_peaks(windows(spark, [(0, 99)]), 2), 0)

    assert [a["value"] for a in alerts(spark, path)] == [5]
    assert DeltaTable.forPath(spark, path).history().where("operation = 'MERGE'").count() == 1
