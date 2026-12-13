import os
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from delta.tables import DeltaTable
from prometheus_client import REGISTRY

from alerts import (STOCK_APP_ID, create_stock_table, create_table, low_stock, merge_alerts, order_peaks,
                    parse_stock)
from events import make_event, to_bytes
from produce_stock import stock_events
from spark import ProgressLog, spark_session
from stream_orders import append_batch, orders_per_minute, parse_orders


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


def movement(product, warehouse, available, minute, second=0, kind="stock_reserved"):
    moment = datetime(2026, 11, 30, 12, minute, second, tzinfo=timezone.utc)
    return make_event(kind, f"{product}-{warehouse}", {"product_id": product, "warehouse_id": warehouse, "quantity": 1,
                                                       "available_quantity": available}, event_time=moment)


def run_stock(spark, tmp_path, batches, threshold=5):
    source, path = tmp_path / "stock", str(tmp_path / "alerts_stock")
    source.mkdir()
    for n, events in enumerate(batches):
        f = source / f"{n}.json"
        f.write_bytes(b"\n".join(e if isinstance(e, bytes) else to_bytes(e) for e in events))
        os.utime(f, (1_800_000_000 + n, 1_800_000_000 + n))
    create_stock_table(spark, path)

    query = (
        low_stock(parse_stock(spark.readStream.option("maxFilesPerTrigger", 1).text(str(source))), threshold)
        .writeStream.outputMode("update")
        .foreachBatch(lambda df, batch_id: append_batch(path, df, batch_id, STOCK_APP_ID))
        .option("checkpointLocation", str(tmp_path / "checkpoint-stock"))
        .trigger(availableNow=True)
        .start()
    )
    query.awaitTermination()

    rows = [r.asDict() for r in spark.read.format("delta").load(path).collect()]
    quality = [p.get("observedMetrics", {}).get("qualite", {}) for p in query.recentProgress]
    counts = {key: sum(q.get(key, 0) for q in quality) for key in ("lus", "rejetes")}
    return rows, counts


def current(rows):
    # Une alerte ne fait que baisser (minimum de sa minute) : sa valeur courante est la plus basse enregistrée.
    low = {}
    for r in rows:
        if r["alert_id"] not in low or r["value"] < low[r["alert_id"]]["value"]:
            low[r["alert_id"]] = r
    return low


def test_low_stock_raises_attention_then_critical(spark, tmp_path):
    batch = [
        movement(1001, 1, 7, 0, 5), movement(1001, 1, 4, 0, 30),
        movement(1002, 1, 3, 0, 10), movement(1002, 1, 0, 0, 20),
        movement(1003, 2, 8, 0, 10), movement(1003, 2, 6, 0, 50),
        movement(1001, 1, 5, 1, 5, "stock_adjusted"),
    ]

    rows, counts = run_stock(spark, tmp_path, [batch])

    assert sorted((a["alert_id"], a["type"], a["severity"], a["product_id"], a["warehouse_id"], a["value"],
                   a["threshold"]) for a in current(rows).values()) == [
        ("rupture_proche:1001:1:2026-11-30T12:00Z", "rupture_proche", "attention", 1001, 1, 4, 5),
        ("rupture_proche:1001:1:2026-11-30T12:01Z", "rupture_proche", "attention", 1001, 1, 5, 5),
        ("rupture_proche:1002:1:2026-11-30T12:00Z", "rupture_proche", "critique", 1002, 1, 0, 5),
    ]
    alert = current(rows)["rupture_proche:1002:1:2026-11-30T12:00Z"]
    assert (alert["window_start"], alert["window_end"]) == (datetime(2026, 11, 30, 12, 0), datetime(2026, 11, 30, 12, 1))
    assert alert["message"] == "Produit 1002, entrepôt 1 : 0 disponibles, seuil 5"
    assert all(a["updated_at"] is not None for a in rows)
    assert counts == {"lus": 7, "rejetes": 0}


@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0)])
def test_minimum_does_not_depend_on_arrival_order(spark, tmp_path, order):
    events = [movement(1001, 1, 4, 0, 10), movement(1001, 1, 2, 0, 30), movement(1001, 1, 3, 0, 50)]

    rows, _ = run_stock(spark, tmp_path, [[events[i]] for i in order])

    assert {k: a["value"] for k, a in current(rows).items()} == {"rupture_proche:1001:1:2026-11-30T12:00Z": 2}


def test_resent_movement_does_not_rewrite_the_alert(spark, tmp_path):
    first = movement(1001, 1, 3, 0, 10)

    rows, _ = run_stock(spark, tmp_path, [[first], [first]])

    assert [(a["alert_id"], a["value"]) for a in rows] == [("rupture_proche:1001:1:2026-11-30T12:00Z", 3)]


def test_late_and_invalid_movements_raise_no_alert(spark, tmp_path):
    negative = movement(1004, 1, 0, 9, 10)
    negative["payload"]["available_quantity"] = -1
    order = make_event("order_created", 7, {"order_id": 7, "total_cents": 1000, "currency": "EUR"})
    # Deux opérateurs à état : le watermark du lot 0 (12:08) n'écarte les retardataires qu'au lot 2.
    # La minute 12:01 est alors close, la minute 12:09 encore ouverte.
    batches = [
        [movement(1001, 1, 9, 10)],
        [movement(1001, 1, 8, 10, 20)],
        [movement(1002, 1, 0, 1, 30), movement(1003, 1, 2, 9, 30), negative, b"pas du json", order],
    ]

    rows, counts = run_stock(spark, tmp_path, batches)

    assert sorted(current(rows)) == ["rupture_proche:1003:1:2026-11-30T12:09Z"]
    assert counts == {"lus": 7, "rejetes": 2}


def test_replayed_stock_batch_is_ignored(spark, tmp_path):
    path = str(tmp_path / "alerts_stock")
    create_stock_table(spark, path)
    alert = lambda value: spark.createDataFrame(
        [("rupture_proche:1001:1:2026-11-30T12:00Z", "rupture_proche", "attention", 1001, 1,
          datetime(2026, 11, 30, 12, 0), datetime(2026, 11, 30, 12, 1), value, 5, "message")],
        "alert_id string, type string, severity string, product_id long, warehouse_id long, "
        "window_start timestamp, window_end timestamp, value long, threshold long, message string",
    )

    append_batch(path, alert(3), 0, STOCK_APP_ID)
    append_batch(path, alert(0), 0, STOCK_APP_ID)

    assert [r.value for r in spark.read.format("delta").load(path).collect()] == [3]


def test_stream_gives_exactly_the_producer_alerts(spark, tmp_path):
    events, stats = stock_events(400, rate=5, seed=7, threshold=5, duplicates=0.05,
                                 now=datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc))
    batches = [events[i:i + 150] for i in range(0, len(events), 150)]

    rows, counts = run_stock(spark, tmp_path, batches)

    alerts = current(rows)
    assert {k: a["value"] for k, a in alerts.items()} == {f"rupture_proche:{k}": v for k, v in stats["alerts"].items()}
    assert all((a["severity"] == "critique") == (a["value"] == 0) for a in alerts.values())
    assert len(alerts) >= 10 and any(a["value"] == 0 for a in alerts.values())
    assert counts == {"lus": len(events), "rejetes": 0}


def test_each_named_query_has_its_own_metrics():
    progress = lambda name: SimpleNamespace(
        name=name, batchId=1, numInputRows=4, inputRowsPerSecond=1.0, processedRowsPerSecond=2.0,
        durationMs={"triggerExecution": 100}, stateOperators=[],
        sources=[SimpleNamespace(endOffset=None, latestOffset=None)], observedMetrics={},
    )
    listener = ProgressLog("test_app")

    listener.onQueryProgress(SimpleNamespace(progress=progress("test_alerts_stock")))
    listener.onQueryProgress(SimpleNamespace(progress=progress(None)))

    value = lambda stream: REGISTRY.get_sample_value("aquasave_stream_input_rows_total", {"stream": stream})
    assert (value("test_alerts_stock"), value("test_app")) == (4, 4)
