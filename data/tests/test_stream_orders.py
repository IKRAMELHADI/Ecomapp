import importlib
import os
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from delta.tables import DeltaTable
from prometheus_client import REGISTRY
from pyspark.sql import Row

from events import make_event, to_bytes
from spark import ProgressLog, offset_total, spark_session
from stream_orders import append_batch, create_table, current_windows, orders_per_minute, parse_orders


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def order(order_id, total_cents, hour, minute, second=0, event_type="order_confirmed", currency="EUR"):
    moment = datetime(2026, 11, 30, hour, minute, second, tzinfo=timezone.utc)
    payload = {"order_id": order_id, "total_cents": total_cents, "currency": currency}
    if currency is None:
        del payload["currency"]
    return make_event(event_type, order_id, payload, event_time=moment)


def raw(spark, events):
    return spark.createDataFrame([(to_bytes(e) if isinstance(e, dict) else e,) for e in events], "value binary")


def test_offset_total_sums_partitions():
    assert offset_total('{"orders.events":{"0":120,"1":95,"2":0}}') == 215
    assert offset_total(None) == 0
    assert offset_total('{"sourceVersion":1,"reservoirVersion":4,"index":-1}') == 0
    assert offset_total("null") == 0
    assert offset_total("None") == 0


def test_progress_feeds_the_stream_metrics(capsys):
    progress = SimpleNamespace(
        batchId=4, numInputRows=10, inputRowsPerSecond=5.0, processedRowsPerSecond=8.0,
        durationMs={"triggerExecution": 1500, "addBatch": 1200},
        stateOperators=[SimpleNamespace(numRowsDroppedByWatermark=3, commitTimeMs=40)],
        sources=[SimpleNamespace(endOffset='{"orders.events":{"0":10}}', latestOffset='{"orders.events":{"0":10}}')],
        observedMetrics={"qualite": Row(lus=10, rejetes=2, autre_devise=1)},
    )
    listener = ProgressLog("test_metriques")

    listener.onQueryProgress(SimpleNamespace(progress=progress))
    listener.onQueryProgress(SimpleNamespace(progress=progress))

    value = lambda name: REGISTRY.get_sample_value(name, {"stream": "test_metriques"})
    assert (value("aquasave_stream_input_rows_total"), value("aquasave_stream_rejected_events_total"),
            value("aquasave_stream_late_events_total"),
            value("aquasave_stream_other_currency_events_total")) == (20, 4, 6, 2)
    assert (value("aquasave_stream_batch_duration_seconds_count"), value("aquasave_stream_batch_duration_seconds_sum")) == (2, 3.0)
    assert value("aquasave_stream_last_batch_timestamp_seconds") > 0
    assert "lus=10 rejetes=2 autre_devise=1 detail=addBatch:1200,etat:40" in capsys.readouterr().out


def test_parse_keeps_valid_orders_only(spark):
    good = order(1, 4990, 12, 0, 30)
    payment = make_event("payment_failed", 1, {"order_id": 1, "amount_cents": 4990})
    decimal_total = order(2, 4990, 12, 0)
    decimal_total["payload"]["total_cents"] = 49.9

    rows = parse_orders(raw(spark, [good, payment, decimal_total, b"pas du json"])).collect()

    assert [(r.event_id, r.order_id, r.total_cents) for r in rows] == [(good["event_id"], 1, 4990)]
    assert rows[0].event_ts == datetime(2026, 11, 30, 12, 0, 30)


def run_stream(spark, tmp_path, batches):
    source, table = tmp_path / "source", str(tmp_path / "table")
    source.mkdir()
    for n, events in enumerate(batches):
        path = source / f"{n}.json"
        path.write_bytes(b"\n".join(e if isinstance(e, bytes) else to_bytes(e) for e in events))
        # Le source fichier lit par date de modification : on fixe l'ordre des micro-lots.
        os.utime(path, (1_800_000_000 + n, 1_800_000_000 + n))
    create_table(spark, table)

    query = (
        orders_per_minute(parse_orders(spark.readStream.option("maxFilesPerTrigger", 1).text(str(source))))
        .writeStream.outputMode("update")
        .foreachBatch(lambda df, batch_id: append_batch(table, df, batch_id))
        .option("checkpointLocation", str(tmp_path / "checkpoint"))
        .trigger(availableNow=True)
        .start()
    )
    query.awaitTermination()

    rows = current_windows(spark.read.format("delta").load(table)).orderBy("window_start").collect()
    dropped = sum(s["numRowsDroppedByWatermark"] for p in query.recentProgress for s in p["stateOperators"])
    quality = [p.get("observedMetrics", {}).get("qualite", {}) for p in query.recentProgress]
    counts = {key: sum(q.get(key, 0) for q in quality) for key in ("lus", "rejetes", "autre_devise")}
    return [(r.window_start.minute, r.orders, r.revenue_cents) for r in rows], dropped, counts


def test_orders_per_minute_dedups_and_windows(spark, tmp_path):
    first = order(1, 1000, 12, 0, 10)
    batch = [first, first, order(2, 2500, 12, 0, 50), order(3, 990, 12, 1, 5)]

    rows, dropped, counts = run_stream(spark, tmp_path, [batch])

    assert rows == [(0, 2, 3500), (1, 1, 990)]
    assert dropped == 0
    assert counts == {"lus": 4, "rejetes": 0, "autre_devise": 0}


def test_rejected_events_are_counted_not_aggregated(spark, tmp_path):
    good = order(1, 1000, 12, 0, 10)
    non_canonical = order(2, 500, 12, 0, 20)
    non_canonical["event_id"] = non_canonical["event_id"].upper()
    payment = make_event("payment_failed", 1, {"order_id": 1, "amount_cents": 1000})
    batch = [good, b"pas du json", order(3, 49.9, 12, 0, 30), non_canonical, payment]

    rows, _, counts = run_stream(spark, tmp_path, [batch])

    # Le paiement est valide mais n'est pas une commande : ni compté dans le KPI, ni rejeté.
    assert rows == [(0, 1, 1000)]
    assert counts == {"lus": 5, "rejetes": 3, "autre_devise": 0}


def test_only_confirmed_orders_count_once_each(spark, tmp_path):
    paid = order(1, 1000, 12, 0, 10)
    resent = order(1, 1000, 12, 0, 15)
    batch = [
        order(1, 1000, 12, 0, 5, "order_created"),
        paid,
        paid,
        resent,
        order(2, 25000, 12, 0, 20, "order_created"),
        order(2, 25000, 12, 0, 20, "order_failed"),
        order(3, 700, 12, 0, 30, "order_created"),
    ]

    rows, _, _ = run_stream(spark, tmp_path, [batch])

    # Refusée, ou créée sans confirmation : hors KPI. Republiée avec un autre event_id : comptée une fois.
    assert resent["event_id"] != paid["event_id"]
    assert rows == [(0, 1, 1000)]


def test_order_without_id_is_not_counted(spark, tmp_path):
    anonymous = make_event("order_confirmed", 9, {"total_cents": 500},
                           event_time=datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc))

    rows, _, counts = run_stream(spark, tmp_path, [[order(1, 1000, 12, 0, 10), anonymous]])

    assert rows == [(0, 1, 1000)]
    assert counts == {"lus": 2, "rejetes": 0, "autre_devise": 0}


def test_only_orders_in_euros_are_counted(spark, tmp_path):
    batch = [
        order(1, 1000, 12, 0, 10),
        order(2, 5000, 12, 0, 20, currency="BRL"),
        order(3, 700, 12, 0, 30, currency=None),
        order(4, 900, 12, 0, 40, "order_created", currency="BRL"),
    ]

    rows, _, counts = run_stream(spark, tmp_path, [batch])

    # Une création en BRL n'est pas une confirmation : ni comptée, ni dans autre_devise.
    assert rows == [(0, 1, 1000)]
    assert counts == {"lus": 4, "rejetes": 0, "autre_devise": 2}


def window_row(spark, minute, orders, revenue):
    start = datetime(2026, 11, 30, 12, minute)
    end = datetime(2026, 11, 30, 12, minute + 1)
    return spark.createDataFrame(
        [(start, end, orders, revenue)], "window_start timestamp, window_end timestamp, orders long, revenue_cents long"
    )


def test_replayed_batch_is_ignored(spark, tmp_path):
    path = str(tmp_path / "orders_per_minute")
    create_table(spark, path)

    append_batch(path, window_row(spark, 0, 2, 3500), 0)
    append_batch(path, window_row(spark, 0, 99, 99000), 0)
    append_batch(path, window_row(spark, 0, 3, 4490).union(window_row(spark, 1, 1, 990)), 1)
    append_batch(path, window_row(spark, 0, 0, 0).limit(0), 2)

    table = spark.read.format("delta").load(path)
    rows = current_windows(table).orderBy("window_start").collect()
    writes = DeltaTable.forPath(spark, path).history().where("operation = 'WRITE'").count()
    assert [(r.window_start.minute, r.orders, r.revenue_cents) for r in rows] == [(0, 3, 4490), (1, 1, 990)]
    assert (writes, table.count()) == (2, 3)


def test_stream_drops_late_and_duplicate_events(spark, tmp_path):
    on_time = order(1, 1000, 12, 30)
    # Deux opérateurs à état : le watermark du lot 0 n'écarte les retardataires qu'au lot 2.
    batches = [
        [on_time],
        [order(3, 700, 12, 30, 20)],
        [order(2, 500, 12, 5), on_time],
    ]

    rows, dropped, _ = run_stream(spark, tmp_path, batches)

    assert rows == [(30, 2, 1700)]
    assert dropped == 1


def test_trigger_interval_comes_from_the_environment(monkeypatch):
    import stream_orders

    monkeypatch.setenv("ORDERS_TRIGGER_SECONDS", "10")
    assert importlib.reload(stream_orders).TRIGGER == "10 seconds"
    monkeypatch.delenv("ORDERS_TRIGGER_SECONDS")
    assert importlib.reload(stream_orders).TRIGGER == "2 seconds"


def test_kafka_timeout_is_off_unless_asked(monkeypatch):
    import stream_orders

    monkeypatch.setenv("ORDERS_KAFKA_TIMEOUT_MS", "10000")
    assert importlib.reload(stream_orders).KAFKA_OPTIONS == {
        "kafka.request.timeout.ms": "10000", "kafka.default.api.timeout.ms": "10000", "fetchOffset.numRetries": "5"}
    monkeypatch.setenv("ORDERS_KAFKA_TIMEOUT_MS", "")
    assert importlib.reload(stream_orders).KAFKA_OPTIONS == {}
    monkeypatch.delenv("ORDERS_KAFKA_TIMEOUT_MS")
    assert importlib.reload(stream_orders).KAFKA_OPTIONS == {}
