from datetime import datetime, timedelta, timezone

import pyarrow as pa
import pytest
from confluent_kafka import OFFSET_INVALID, KafkaError, KafkaException, TopicPartition
from deltalake import DeltaTable

import payment_failures
from events import make_event, to_bytes
from payment_failures import (SCHEMA, append, committed_offsets, compact, failures, open_table, process, read_state,
                              start_positions)
from spark import AUTO_COMPACT


def moment(minute, second=0):
    return datetime(2026, 11, 30, 12, minute, second, tzinfo=timezone.utc)


def payment(payment_id, minute, second=0, failed=True, amount=25000):
    payload = {"payment_id": payment_id, "order_id": payment_id // 10, "amount_cents": amount, "currency": "EUR",
               "status": "failed" if failed else "succeeded", "reason": "amount_exceeds_limit" if failed else None}
    return make_event("payment_failed" if failed else "payment_succeeded", payment_id, payload,
                      event_time=moment(minute, second))


def replay(event, minute=None, second=0):
    at = datetime.fromisoformat(event["event_time"]) if minute is None else moment(minute, second)
    return make_event(event["event_type"], event["aggregate_id"], event["payload"], event_time=at)


def feed(batches, state=None, caught_up=True):
    state = state or {"seen": {}, "latest": None, "watermark": None}
    rows, counts = [], {"lus": 0, "rejetes": 0, "retards": 0}
    for events in batches:
        got, n = failures([e if e is None or isinstance(e, bytes) else to_bytes(e) for e in events], state, caught_up)
        rows += got
        counts = {key: counts[key] + n[key] for key in counts}
    return rows, counts, state


class FakeConsumer:
    def __init__(self, dt):
        self.dt, self.versions = dt, []

    def commit(self, asynchronous=True):
        assert asynchronous is False
        self.versions.append(DeltaTable(self.dt.table_uri).version())


class GroupConsumer:
    # Partition 0 : offsets déjà validés. Partitions 1 et 2 : jamais lues.
    def list_topics(self, topic, timeout):
        partitions = type("Topic", (), {"partitions": {2: None, 0: None, 1: None}})
        return type("Metadata", (), {"topics": {topic: partitions}})

    def committed(self, partitions, timeout):
        return [TopicPartition(p.topic, p.partition, 70 if p.partition == 0 else OFFSET_INVALID) for p in partitions]

    def get_watermark_offsets(self, partition, timeout):
        return (5 + partition.partition, 900)


class StartingBroker(GroupConsumer):
    def __init__(self, code, failures):
        self.code, self.failures, self.calls = code, failures, 0

    def committed(self, partitions, timeout):
        self.calls += 1
        if self.calls <= self.failures:
            raise KafkaException(KafkaError(self.code))
        return super().committed(partitions, timeout)


def test_a_group_coordinator_not_ready_yet_is_waited_for():
    consumer = StartingBroker(KafkaError.NOT_COORDINATOR, failures=2)

    positions = committed_offsets(consumer, [TopicPartition("payments.events", 0)], pause=0)

    assert consumer.calls == 3 and positions[0].offset == 70


def test_a_lasting_or_fatal_kafka_error_still_stops_the_consumer():
    lasting = StartingBroker(KafkaError.NOT_COORDINATOR, failures=99)
    with pytest.raises(KafkaException):
        committed_offsets(lasting, [TopicPartition("payments.events", 0)], attempts=3, pause=0)
    assert lasting.calls == 3

    fatal = StartingBroker(KafkaError.TOPIC_AUTHORIZATION_FAILED, failures=99)
    with pytest.raises(KafkaException):
        committed_offsets(fatal, [TopicPartition("payments.events", 0)], pause=0)
    assert fatal.calls == 1


@pytest.mark.parametrize("starting_offsets, expected", [
    ("earliest", [70, 6, 7]),
    ('{"payments.events": {"0": 40, "1": 41, "2": 42}}', [70, 41, 42]),
])
def test_committed_offsets_win_over_the_starting_offsets(starting_offsets, expected):
    positions = start_positions(GroupConsumer(), starting_offsets)

    assert [(p.topic, p.partition, p.offset) for p in positions] == [
        ("payments.events", n, offset) for n, offset in enumerate(expected)]


def test_refused_payment_raises_one_alert_and_accepted_none():
    rows, counts, _ = feed([[payment(11, 0, 5), payment(21, 0, 6, failed=False)]])

    assert rows == [{
        "alert_id": "echec_paiement:11", "type": "echec_paiement", "severity": "attention", "payment_id": "11",
        "order_id": "1", "window_start": moment(0), "window_end": moment(1), "value": 25000, "threshold": None,
        "reason": "amount_exceeds_limit", "event_at": moment(0, 5),
        "message": "Paiement 11 refusé pour la commande 1 : 25000 centimes (amount_exceeds_limit)"}]
    assert counts == {"lus": 2, "rejetes": 0, "retards": 0}


def test_missing_order_and_reason_are_named_in_the_message():
    event = payment(11, 0)
    event["payload"].update(order_id=None, reason=None)

    rows, _, _ = feed([[event]])

    assert (rows[0]["order_id"], rows[0]["reason"]) == (None, None)
    assert rows[0]["message"] == "Paiement 11 refusé pour la commande inconnue : 25000 centimes (motif absent)"


def test_resent_or_republished_payment_counts_once():
    first, textual = payment(11, 0, 5), payment(11, 0, 9)
    textual["payload"]["payment_id"] = "11"

    rows, counts, _ = feed([[first, first], [replay(first), replay(first, 0, 40), textual, payment(31, 0, 20)]])

    assert [r["alert_id"] for r in rows] == ["echec_paiement:11", "echec_paiement:31"]
    assert counts == {"lus": 6, "rejetes": 0, "retards": 0}


def test_late_and_invalid_payments_raise_no_alert():
    negative = payment(41, 10, 30)
    negative["payload"]["amount_cents"] = -1
    unpriced = payment(51, 10, 30)
    del unpriced["payload"]["amount_cents"]
    order = make_event("order_created", 7, {"order_id": 7, "total_cents": 1000, "currency": "EUR"})
    # Watermark à 12:08 après le premier paquet : 12:08:00 passe, 12:07:59 est en retard.
    batches = [[payment(11, 10)], [payment(31, 8), payment(21, 7, 59), negative, unpriced, b"pas du json", None, order]]

    rows, counts, _ = feed(batches)

    assert [r["alert_id"] for r in rows] == ["echec_paiement:11", "echec_paiement:31"]
    assert counts == {"lus": 8, "rejetes": 3, "retards": 1}


def test_watermark_moves_only_between_batches():
    # Même paquet : 12:00 arrive après 12:10 sans être en retard. Au paquet suivant, 12:07 l'est.
    rows, counts, state = feed([[payment(11, 10), payment(21, 0)], [payment(31, 7)]])

    assert [r["alert_id"] for r in rows] == ["echec_paiement:11", "echec_paiement:21"]
    assert counts["retards"] == 1 and state["latest"] == moment(10)


def test_late_payment_does_not_pull_the_watermark_back():
    _, counts, state = feed([[payment(11, 10)], [payment(21, 0)], [payment(31, 7, 59)]])

    assert counts["retards"] == 2 and state["latest"] == moment(10)


def test_watermark_waits_until_the_backlog_is_read():
    first = payment(11, 10)
    # Retard en cours de lecture : 12:00 arrive après 12:10, d'une autre partition, sans être écarté ni oublié.
    rows, counts, state = feed([[first], [payment(21, 0)], [replay(first)]], caught_up=False)
    assert [r["alert_id"] for r in rows] == ["echec_paiement:11", "echec_paiement:21"]
    assert counts["retards"] == 0 and state["watermark"] is None and sorted(state["seen"]) == ["11", "21"]

    # Retard rattrapé : le watermark passe à 12:08, 12:07 est écarté et 12:00 oublié.
    rows, counts, state = feed([[payment(31, 9)], [payment(41, 7)]], state)
    assert [r["alert_id"] for r in rows] == ["echec_paiement:31"]
    assert counts["retards"] == 1 and state["watermark"] == moment(8) and sorted(state["seen"]) == ["11", "31"]


def test_full_packet_means_backlog(tmp_path, monkeypatch):
    monkeypatch.setattr(payment_failures, "MAX_MESSAGES", 2)
    dt = open_table(str(tmp_path / "failures"))
    consumer, state = FakeConsumer(dt), read_state(dt)

    process(consumer, dt, state, [to_bytes(payment(11, 10)), to_bytes(payment(21, 10, 1))])
    assert state["watermark"] is None

    rows, counts, _ = process(consumer, dt, state, [to_bytes(payment(31, 0))])
    assert [r["alert_id"] for r in rows] == ["echec_paiement:31"] and state["watermark"] == moment(8, 1)

    _, counts, _ = process(consumer, dt, state, [to_bytes(payment(41, 1))])
    assert counts["retards"] == 1


def test_state_forgets_a_payment_two_watermarks_later():
    first = payment(11, 0)

    _, _, state = feed([[first], [payment(21, 4)]])
    assert sorted(state["seen"]) == ["11", "21"]

    rows, _, state = feed([[payment(31, 4, 1)], [replay(first, 3)]], state)
    # Oublié, le paiement republié avec une heure encore dans le watermark redonne une alerte, comme dans Spark.
    assert sorted(state["seen"]) == ["11", "21", "31"]
    assert [r["alert_id"] for r in rows] == ["echec_paiement:31", "echec_paiement:11"]


def test_table_keeps_the_columns_written_by_the_former_spark_query(tmp_path):
    text, number, moment_ = pa.string(), pa.int64(), pa.timestamp("us", tz="UTC")
    assert [(f.name, f.type) for f in SCHEMA] == [
        ("alert_id", text), ("type", text), ("severity", text), ("payment_id", text), ("order_id", text),
        ("window_start", moment_), ("window_end", moment_), ("value", number), ("threshold", number), ("reason", text),
        ("message", text), ("event_at", moment_), ("updated_at", moment_)]

    dt = open_table(str(tmp_path / "failures"))
    assert dt.metadata().configuration[AUTO_COMPACT] == "true"
    assert dt.to_pyarrow_table().schema.names == SCHEMA.names and dt.to_pyarrow_table().num_rows == 0


def test_existing_table_is_kept(tmp_path):
    path = str(tmp_path / "failures")
    rows, _, _ = feed([[payment(11, 0)]])
    append(open_table(path), rows)

    assert open_table(path).to_pyarrow_table().num_rows == 1


def test_written_rows_carry_the_write_time(tmp_path):
    dt = open_table(str(tmp_path / "failures"))
    rows, _, _ = feed([[payment(11, 0, 5)]])
    before = datetime.now(timezone.utc)

    append(dt, rows)

    written = DeltaTable(dt.table_uri).to_pyarrow_table().to_pylist()
    assert [{k: v for k, v in r.items() if k != "updated_at"} for r in written] == rows
    assert before <= written[0]["updated_at"] <= datetime.now(timezone.utc)


def test_restart_between_write_and_commit_writes_nothing_twice(tmp_path):
    path = str(tmp_path / "failures")
    dt = open_table(path)
    values = [to_bytes(e) for e in (payment(11, 0, 5), payment(21, 0, 6, failed=False), payment(31, 0, 7))]

    class Stopped(Exception):
        pass

    class DyingConsumer:
        def commit(self, asynchronous=True):
            raise Stopped

    with pytest.raises(Stopped):
        process(DyingConsumer(), dt, read_state(dt), values)

    # Relance : l'état repart de la table, le paquet non validé est relu, suivi d'un nouveau refus.
    dt = open_table(path)
    consumer = FakeConsumer(dt)
    rows, counts, _ = process(consumer, dt, read_state(dt), values + [to_bytes(payment(41, 0, 8))])

    assert [r["alert_id"] for r in rows] == ["echec_paiement:41"]
    assert counts == {"lus": 4, "rejetes": 0, "retards": 0}
    assert sorted(DeltaTable(path).to_pyarrow_table()["alert_id"].to_pylist()) == [
        "echec_paiement:11", "echec_paiement:31", "echec_paiement:41"]


def test_offsets_are_committed_after_the_write_even_without_alert(tmp_path):
    dt = open_table(str(tmp_path / "failures"))
    consumer, state = FakeConsumer(dt), read_state(dt)

    process(consumer, dt, state, [to_bytes(payment(11, 0, 5))])
    process(consumer, dt, state, [to_bytes(payment(21, 0, 6, failed=False))])

    # La table était déjà à la version 1 quand les offsets du premier paquet ont été validés.
    assert consumer.versions == [1, 1]


def test_state_read_from_the_table_keeps_recent_payments_only(tmp_path):
    dt = open_table(str(tmp_path / "failures"))
    assert read_state(dt) == {"seen": {}, "latest": None, "watermark": None}

    rows, _, state = feed([[payment(11, 0), payment(21, 0, 30)], [payment(31, 4, 15)]])
    append(dt, rows)

    assert read_state(dt) == state == {"seen": {"21": moment(0, 30), "31": moment(4, 15)}, "latest": moment(4, 15),
                                       "watermark": moment(2, 15)}


def test_compaction_starts_at_the_file_limit_and_keeps_the_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(payment_failures, "COMPACT_FILES", 3)
    dt = open_table(str(tmp_path / "failures"))
    rows, _, _ = feed([[payment(11, 0), payment(21, 0), payment(31, 0)]])

    append(dt, rows[:1])
    append(dt, rows[1:2])
    assert compact(dt) is False and len(dt.file_uris()) == 2

    append(dt, rows[2:])
    assert compact(dt) is True

    after = DeltaTable(dt.table_uri)
    assert len(after.file_uris()) == 1
    assert sorted(after.to_pyarrow_table()["alert_id"].to_pylist()) == [
        "echec_paiement:11", "echec_paiement:21", "echec_paiement:31"]
    # La table ouverte par le consommateur suit : l'ajout suivant part de la version compactée.
    append(dt, rows[:1])
    assert DeltaTable(dt.table_uri).to_pyarrow_table().num_rows == 4


def test_defaults_match_the_spark_job():
    assert payment_failures.WATERMARK == timedelta(minutes=2)
    assert (payment_failures.TOPIC, payment_failures.GROUP) == ("payments.events", "payment-failures")
    assert payment_failures.STARTING_OFFSETS == "earliest"
    assert payment_failures.TABLE == "s3://consumption/payment_failures"
