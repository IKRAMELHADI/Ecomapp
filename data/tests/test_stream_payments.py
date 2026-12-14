import os
from datetime import datetime, timezone

import pytest

from events import make_event, to_bytes
from produce_orders import order_events
from spark import checkpoint_interval, spark_session
from stream_orders import append_batch
import stream_payments
from stream_payments import PEAKS_SCHEMA, create_table, parse_payments, payment_peaks

START = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-payments")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def payment(payment_id, minute, second=0, failed=True, amount=25000):
    moment = datetime(2026, 11, 30, 12, minute, second, tzinfo=timezone.utc)
    payload = {"payment_id": payment_id, "order_id": payment_id // 10, "amount_cents": amount, "currency": "EUR",
               "status": "failed" if failed else "succeeded", "reason": "amount_exceeds_limit" if failed else None}
    return make_event("payment_failed" if failed else "payment_succeeded", payment_id, payload, event_time=moment)


def replay(event):
    return make_event(event["event_type"], event["aggregate_id"], event["payload"], event_time=datetime.fromisoformat(
        event["event_time"].replace("Z", "+00:00")))


def run(spark, tmp_path, batches, threshold=2, cache=False):
    source, path = tmp_path / "source", str(tmp_path / "peaks")
    source.mkdir()
    for n, events in enumerate(batches):
        f = source / f"{n}.json"
        f.write_bytes(b"\n".join(e if isinstance(e, bytes) else to_bytes(e) for e in events))
        os.utime(f, (1_800_000_000 + n, 1_800_000_000 + n))
    payments = parse_payments(spark.readStream.option("maxFilesPerTrigger", 1).text(str(source)))
    create_table(spark, path, PEAKS_SCHEMA)
    query = (
        payment_peaks(payments, threshold).writeStream.outputMode("update")
        .foreachBatch(lambda df, batch_id: append_batch(path, df, batch_id, "peaks", cache))
        .option("checkpointLocation", str(tmp_path / "checkpoint"))
        .trigger(availableNow=True)
        .start()
    )
    query.awaitTermination()
    rows = [r.asDict() for r in spark.read.format("delta").load(path).collect()]
    quality = [p.get("observedMetrics", {}).get("qualite", {}) for p in query.recentProgress]
    return rows, {key: sum(q.get(key, 0) for q in quality) for key in ("lus", "rejetes")}


def peaks(rows):
    # Les paiements et les refus d'une minute ne font que croître : sa valeur courante est la plus haute enregistrée.
    high = {}
    for r in rows:
        current = high.get(r["window_start"])
        if current is None or (r["payments"], r["failures"]) > (current["payments"], current["failures"]):
            high[r["window_start"]] = r
    return high


def counted(rows):
    return {start.minute: (m["payments"], m["failures"]) for start, m in peaks(rows).items()}


def test_resent_or_republished_payment_counts_once(spark, tmp_path):
    first = payment(11, 0, 5)

    rows, counts = run(spark, tmp_path, [[first, first], [replay(first), payment(31, 0, 20, failed=False)]])

    assert counted(rows) == {0: (2, 1)}
    assert counts == {"lus": 4, "rejetes": 0}


def test_late_and_invalid_payments_are_not_counted(spark, tmp_path):
    negative = payment(41, 10, 30)
    negative["payload"]["amount_cents"] = -1
    order = make_event("order_created", 7, {"order_id": 7, "total_cents": 1000, "currency": "EUR"})
    # Le watermark du lot 0 (12:08) n'écarte les retardataires qu'au lot 2.
    batches = [[payment(11, 10)], [payment(31, 9, 30)], [payment(21, 1, 30), negative, b"pas du json", order]]

    rows, counts = run(spark, tmp_path, batches)

    assert counted(rows) == {9: (1, 1), 10: (1, 1)}
    assert counts == {"lus": 6, "rejetes": 2}


def test_peak_above_the_threshold_only(spark, tmp_path):
    at_threshold = [payment(11, 0, 1), payment(21, 0, 2), payment(31, 0, 3, failed=False)]
    above = [payment(41, 1, 1), payment(51, 1, 2), payment(61, 1, 3)]

    rows, _ = run(spark, tmp_path, [at_threshold, above + [replay(above[0])]], threshold=2)

    minutes = peaks(rows)
    assert [(m["payments"], m["failures"], m["alert_id"], m["severity"]) for _, m in sorted(minutes.items())] == [
        (3, 2, None, None), (3, 3, "pic_echecs_paiement:2026-11-30T12:01Z", "critique")]
    assert minutes[datetime(2026, 11, 30, 12, 1)]["message"] == "3 paiements refusés en une minute sur 3, seuil 2"


@pytest.mark.parametrize("cache", [False, True])
def test_replayed_batch_is_ignored(spark, tmp_path, cache):
    path = str(tmp_path / "peaks")
    create_table(spark, path, PEAKS_SCHEMA)
    minute = lambda failures: spark.createDataFrame(
        [(datetime(2026, 11, 30, 12, 0), datetime(2026, 11, 30, 12, 1), 5, failures, 2, None, None, None)],
        "window_start timestamp, window_end timestamp, payments long, failures long, threshold long, alert_id string, "
        "severity string, message string",
    )

    append_batch(path, minute(3), 0, "peaks", cache)
    append_batch(path, minute(1), 0, "peaks", cache)

    assert [r.failures for r in spark.read.format("delta").load(path).collect()] == [3]


class EmptyBatch:
    def __init__(self):
        self.calls = []

    def persist(self):
        self.calls.append("persist")
        return self

    def unpersist(self):
        self.calls.append("unpersist")

    def isEmpty(self):
        self.calls.append("isEmpty")
        return True


def test_cached_batch_is_released_even_when_empty():
    batch = EmptyBatch()
    append_batch("inutilise", batch, 0, "peaks", cache=True)
    assert batch.calls == ["persist", "isEmpty", "unpersist"]

    batch = EmptyBatch()
    append_batch("inutilise", batch, 0, "peaks")
    assert batch.calls == ["isEmpty"]


def test_delta_checkpoint_interval_is_set_only_when_asked(spark, tmp_path):
    path = str(tmp_path / "peaks")
    create_table(spark, path, PEAKS_SCHEMA)
    properties = lambda: spark.sql(f"DESCRIBE DETAIL delta.`{path}`").first().properties

    checkpoint_interval(spark, path, None)
    assert "delta.checkpointInterval" not in properties()

    checkpoint_interval(spark, path, 100)
    assert properties()["delta.checkpointInterval"] == "100"


def test_latency_levers_are_off_by_default():
    assert stream_payments.CACHE_BATCH is False
    assert stream_payments.DELTA_CHECKPOINT_INTERVAL is None
    assert stream_payments.AUTOCOMPACT_MIN_FILES is None


@pytest.mark.parametrize("cache", [False, True])
def test_stream_gives_exactly_the_payments_and_peaks_per_minute(spark, tmp_path, cache):
    events, stats = order_events(400, rate=2, seed=25, payments=True, duplicates=0.05, payment_replays=0.1,
                                 failure_burst=(150, 40), now=START)
    batches = [events[i:i + 200] for i in range(0, len(events), 200)]
    minutes = {}
    for e in events:
        if e["event_type"] in ("payment_succeeded", "payment_failed"):
            minutes.setdefault(e["event_time"][:16], {})[e["payload"]["payment_id"]] = e["event_type"] == "payment_failed"
    expected = {datetime.fromisoformat(m): (len(ids), sum(ids.values())) for m, ids in minutes.items()}
    expected_peaks = {f"pic_echecs_paiement:{m}Z": sum(ids.values()) for m, ids in minutes.items()
                      if sum(ids.values()) > 20}

    rows, counts = run(spark, tmp_path, batches, threshold=20, cache=cache)

    current = peaks(rows)
    assert {start: (m["payments"], m["failures"]) for start, m in current.items()} == expected
    assert sum(failures for _, failures in expected.values()) == stats["payments_failed"]
    assert counts == {"lus": len(events), "rejetes": 0}
    found = {m["alert_id"]: m["failures"] for m in current.values() if m["alert_id"]}
    assert found == expected_peaks and stats["payment_replays"] > 0 and len(found) >= 1
