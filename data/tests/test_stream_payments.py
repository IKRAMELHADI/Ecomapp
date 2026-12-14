import os
from datetime import datetime, timezone

import pytest

from events import make_event, to_bytes
from payment_failures import failures
from produce_orders import order_events
from spark import checkpoint_interval, spark_session
from stream_orders import append_batch
import stream_payments
from stream_payments import (FAILURES_SCHEMA, PEAKS_SCHEMA, create_table, parse_payments, payment_failures,
                             payment_peaks)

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


def run(spark, tmp_path, batches, kind="failures", threshold=2, cache=False):
    source, path = tmp_path / f"source-{kind}", str(tmp_path / kind)
    source.mkdir()
    for n, events in enumerate(batches):
        f = source / f"{n}.json"
        f.write_bytes(b"\n".join(e if isinstance(e, bytes) else to_bytes(e) for e in events))
        os.utime(f, (1_800_000_000 + n, 1_800_000_000 + n))
    payments = parse_payments(spark.readStream.option("maxFilesPerTrigger", 1).text(str(source)))
    if kind == "failures":
        create_table(spark, path, FAILURES_SCHEMA)
        stream, mode = payment_failures(payments), "append"
    else:
        create_table(spark, path, PEAKS_SCHEMA)
        stream, mode = payment_peaks(payments, threshold), "update"
    query = (
        stream.writeStream.outputMode(mode)
        .foreachBatch(lambda df, batch_id: append_batch(path, df, batch_id, kind, cache))
        .option("checkpointLocation", str(tmp_path / f"checkpoint-{kind}"))
        .trigger(availableNow=True)
        .start()
    )
    query.awaitTermination()
    rows = [r.asDict() for r in spark.read.format("delta").load(path).collect()]
    quality = [p.get("observedMetrics", {}).get("qualite", {}) for p in query.recentProgress]
    return rows, {key: sum(q.get(key, 0) for q in quality) for key in ("lus", "rejetes")}


def peaks(rows):
    # Le nombre de refus d'une minute ne fait que croître : sa valeur courante est la plus haute enregistrée.
    high = {}
    for r in rows:
        if r["window_start"] not in high or r["failures"] > high[r["window_start"]]["failures"]:
            high[r["window_start"]] = r
    return high


def test_refused_payment_raises_one_alert_and_accepted_none(spark, tmp_path):
    rows, _ = run(spark, tmp_path, [[payment(11, 0, 5), payment(21, 0, 6, failed=False)]])

    assert [(r["alert_id"], r["type"], r["severity"], r["payment_id"], r["order_id"], r["value"], r["threshold"],
             r["window_start"], r["window_end"]) for r in rows] == [
        ("echec_paiement:11", "echec_paiement", "attention", "11", "1", 25000, None,
         datetime(2026, 11, 30, 12, 0), datetime(2026, 11, 30, 12, 1))]
    assert rows[0]["message"] == "Paiement 11 refusé pour la commande 1 : 25000 centimes (amount_exceeds_limit)"


def test_resent_or_republished_payment_counts_once(spark, tmp_path):
    first = payment(11, 0, 5)

    rows, counts = run(spark, tmp_path, [[first, first], [replay(first), payment(31, 0, 20)]])

    assert sorted(r["alert_id"] for r in rows) == ["echec_paiement:11", "echec_paiement:31"]
    assert counts == {"lus": 4, "rejetes": 0}


def test_late_and_invalid_payments_raise_no_alert(spark, tmp_path):
    negative = payment(41, 10, 30)
    negative["payload"]["amount_cents"] = -1
    order = make_event("order_created", 7, {"order_id": 7, "total_cents": 1000, "currency": "EUR"})
    # Le watermark du lot 0 (12:08) n'écarte les retardataires qu'au lot 2, même avec un seul opérateur à état.
    batches = [[payment(11, 10)], [payment(31, 9, 30)], [payment(21, 1, 30), negative, b"pas du json", order]]

    rows, counts = run(spark, tmp_path, batches)

    assert sorted(r["alert_id"] for r in rows) == ["echec_paiement:11", "echec_paiement:31"]
    assert counts == {"lus": 6, "rejetes": 2}


def test_peak_above_the_threshold_only(spark, tmp_path):
    at_threshold = [payment(11, 0, 1), payment(21, 0, 2), payment(31, 0, 3, failed=False)]
    above = [payment(41, 1, 1), payment(51, 1, 2), payment(61, 1, 3)]

    rows, _ = run(spark, tmp_path, [at_threshold, above + [replay(above[0])]], kind="peaks", threshold=2)

    minutes = peaks(rows)
    assert [(m["payments"], m["failures"], m["alert_id"], m["severity"]) for _, m in sorted(minutes.items())] == [
        (3, 2, None, None), (3, 3, "pic_echecs_paiement:2026-11-30T12:01Z", "critique")]
    assert minutes[datetime(2026, 11, 30, 12, 1)]["message"] == "3 paiements refusés en une minute sur 3, seuil 2"


@pytest.mark.parametrize("cache", [False, True])
def test_replayed_batch_is_ignored(spark, tmp_path, cache):
    path = str(tmp_path / "failures")
    create_table(spark, path, FAILURES_SCHEMA)
    alert = lambda value: spark.createDataFrame(
        [("echec_paiement:11", "echec_paiement", "attention", "11", "1", datetime(2026, 11, 30, 12, 0),
          datetime(2026, 11, 30, 12, 1), value, None, "amount_exceeds_limit", "message", datetime(2026, 11, 30, 12, 0))],
        "alert_id string, type string, severity string, payment_id string, order_id string, window_start timestamp, "
        "window_end timestamp, value long, threshold long, reason string, message string, event_at timestamp",
    )

    append_batch(path, alert(25000), 0, "failures", cache)
    append_batch(path, alert(1), 0, "failures", cache)

    assert [r.value for r in spark.read.format("delta").load(path).collect()] == [25000]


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
    append_batch("inutilise", batch, 0, "failures", cache=True)
    assert batch.calls == ["persist", "isEmpty", "unpersist"]

    batch = EmptyBatch()
    append_batch("inutilise", batch, 0, "failures")
    assert batch.calls == ["isEmpty"]


def test_delta_checkpoint_interval_is_set_only_when_asked(spark, tmp_path):
    path = str(tmp_path / "failures")
    create_table(spark, path, FAILURES_SCHEMA)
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
def test_stream_gives_exactly_the_refused_payments_and_peaks(spark, tmp_path, cache):
    events, stats = order_events(400, rate=2, seed=25, payments=True, duplicates=0.05, payment_replays=0.1,
                                 failure_burst=(150, 40), now=START)
    batches = [events[i:i + 200] for i in range(0, len(events), 200)]
    refused, minutes = {}, {}
    for e in events:
        if e["event_type"] in ("payment_succeeded", "payment_failed"):
            p = e["payload"]
            minute = e["event_time"][:16]
            minutes.setdefault(minute, {})[p["payment_id"]] = e["event_type"] == "payment_failed"
            if e["event_type"] == "payment_failed":
                refused[f"echec_paiement:{p['payment_id']}"] = p["amount_cents"]
    expected_peaks = {f"pic_echecs_paiement:{m}Z": sum(ids.values()) for m, ids in minutes.items()
                      if sum(ids.values()) > 20}

    failures, counts = run(spark, tmp_path, batches, cache=cache)
    peak_rows, _ = run(spark, tmp_path, batches, kind="peaks", threshold=20, cache=cache)

    assert {r["alert_id"]: r["value"] for r in failures} == refused
    assert len(failures) == len(refused) == stats["payments_failed"]
    assert counts == {"lus": len(events), "rejetes": 0}
    found = {m["alert_id"]: m["failures"] for m in peaks(peak_rows).values() if m["alert_id"]}
    assert found == expected_peaks and stats["payment_replays"] > 0 and len(found) >= 1


def test_consumer_raises_the_same_alerts_as_the_spark_query(spark, tmp_path):
    events, stats = order_events(400, rate=2, seed=25, payments=True, duplicates=0.05, payment_replays=0.1,
                                 failure_burst=(150, 40), now=START)
    batches = [events[i:i + 200] for i in range(0, len(events), 200)]

    expected, _ = run(spark, tmp_path, batches)
    state, got = {"seen": {}, "latest": None}, []
    for batch in batches:
        got += failures([to_bytes(e) for e in batch], state)[0]

    # Spark rend des heures UTC sans fuseau.
    naive = [{k: v.replace(tzinfo=None) if isinstance(v, datetime) else v for k, v in r.items()} for r in got]
    by_alert = lambda rows: sorted(rows, key=lambda r: r["alert_id"])
    assert by_alert(naive) == by_alert([{k: v for k, v in r.items() if k != "updated_at"} for r in expected])
    assert len(got) == stats["payments_failed"] > 0
