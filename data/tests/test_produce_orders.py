import os
from datetime import datetime, timedelta, timezone

import pytest
from confluent_kafka import Consumer, KafkaException, TopicPartition
from confluent_kafka.admin import AdminClient

from events import check_event, iso_utc
from produce_orders import PAYMENT_LIMIT_CENTS, broken_event, order_events, send

NOW = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)


def created(events):
    return [e for e in events if e["event_type"] == "order_created"]


def test_every_event_is_valid():
    events, _ = order_events(50, seed=1, duplicates=0.2, late=0.2, now=NOW)

    assert all(check_event(e) == [] for e in events)


def test_total_is_sum_of_items():
    events, _ = order_events(50, seed=2, now=NOW)

    for e in created(events):
        items = e["payload"]["items"]
        assert 1 <= len(items) <= 3
        assert e["payload"]["total_cents"] == sum(i["quantity"] * i["unit_price_cents"] for i in items)


def test_key_is_order_id():
    events, _ = order_events(5, now=NOW)

    first = int(NOW.timestamp() * 1_000_000)
    assert [e["aggregate_id"] for e in created(events)] == [str(first + n) for n in range(5)]
    assert all(e["aggregate_id"] == str(e["payload"]["order_id"]) for e in events)


def test_duplicates_repeat_the_same_event():
    events, stats = order_events(10, duplicates=1.0, now=NOW)

    assert stats["duplicates"] == 20
    assert len(events) == 40
    assert all(events[n] == events[n + 1] for n in range(0, 40, 2))


def test_counts_match_events():
    events, stats = order_events(200, seed=3, duplicates=0.1, late=0.05, now=NOW)

    assert len(events) == 2 * stats["orders"] + stats["duplicates"]
    assert len({e["event_id"] for e in events}) == 2 * stats["orders"]
    assert 0 < stats["duplicates"] < 400
    assert 0 < stats["late"] < 200


def test_late_events_are_backdated():
    events, stats = order_events(5, late=1.0, late_minutes=15, now=NOW)

    assert stats["late"] == 5
    assert {e["event_time"] for e in events} == {iso_utc(NOW - timedelta(minutes=15))}


def test_event_time_follows_rate():
    events, _ = order_events(3, rate=10, now=NOW)

    assert [e["event_time"] for e in created(events)] == [
        "2026-11-30T10:00:00.000Z",
        "2026-11-30T10:00:00.100Z",
        "2026-11-30T10:00:00.200Z",
    ]


def test_invalid_messages_fail_the_check():
    events, stats = order_events(200, seed=5, invalid=0.2, now=NOW)

    broken = [e for e in events if isinstance(e, bytes) or check_event(e)]
    assert len(broken) == sum(stats["invalid"].values())
    assert all(count > 0 for count in stats["invalid"].values())
    assert len(events) - len(broken) == 400


def test_each_broken_kind_gives_the_expected_error():
    moment = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)

    assert isinstance(broken_event("json_illisible", 1, moment), bytes)
    assert check_event(broken_event("montant_decimal", 1, moment)) == [
        "total_cents doit être un entier positif en centimes"
    ]
    assert check_event(broken_event("event_id_absent", 1, moment)) == ["champ manquant : event_id"]
    assert check_event(broken_event("heure_hors_utc", 1, moment)) == ["event_time n'est pas un horodatage UTC"]


def test_same_seed_gives_same_orders():
    first, _ = order_events(20, seed=7, duplicates=0.3, late=0.3, now=NOW)
    second, _ = order_events(20, seed=7, duplicates=0.3, late=0.3, now=NOW)

    assert [(e["payload"], e["event_time"]) for e in first] == [(e["payload"], e["event_time"]) for e in second]


def test_order_ids_do_not_repeat_between_runs():
    first, _ = order_events(1000, rate=0, now=NOW)
    second, _ = order_events(1000, rate=0, now=NOW + timedelta(seconds=1))

    ids = lambda events: {e["payload"]["order_id"] for e in events}
    assert not ids(first) & ids(second)


def test_each_order_ends_paid_or_refused_by_the_payment_limit():
    events, stats = order_events(300, seed=4, now=NOW)

    totals = {e["payload"]["order_id"]: e["payload"]["total_cents"] for e in created(events)}
    outcomes = [e for e in events if e["event_type"] != "order_created"]
    confirmed = [e for e in outcomes if e["event_type"] == "order_confirmed"]
    assert sorted(e["payload"]["order_id"] for e in outcomes) == sorted(totals)
    assert all((e["event_type"] == "order_confirmed") == (totals[e["payload"]["order_id"]] <= PAYMENT_LIMIT_CENTS)
               for e in outcomes)
    assert (stats["confirmed"], stats["failed"]) == (len(confirmed), len(outcomes) - len(confirmed))
    assert 0 < stats["failed"] < 300
    assert stats["revenue_cents"] == sum(e["payload"]["total_cents"] for e in confirmed)


def test_outcome_shares_the_correlation_of_its_order():
    events, _ = order_events(20, seed=6, now=NOW)

    correlation = {e["payload"]["order_id"]: e["correlation_id"] for e in created(events)}
    assert all(e["correlation_id"] == correlation[e["payload"]["order_id"]] for e in events)


def test_replays_resend_a_confirmation_with_a_new_event_id():
    events, stats = order_events(100, seed=8, replays=1.0, now=NOW)

    confirmations = [e for e in events if e["event_type"] == "order_confirmed"]
    assert stats["replays"] == stats["confirmed"] > 0
    assert len(confirmations) == 2 * stats["confirmed"]
    assert len({e["event_id"] for e in confirmations}) == len(confirmations)
    assert len({e["payload"]["order_id"] for e in confirmations}) == stats["confirmed"]


def kafka_or_skip(bootstrap):
    try:
        AdminClient({"bootstrap.servers": bootstrap}).list_topics(timeout=3)
    except KafkaException:
        pytest.skip(f"Kafka injoignable sur {bootstrap}")


def end_offsets(bootstrap, topic):
    consumer = Consumer({"bootstrap.servers": bootstrap, "group.id": "test-produce-orders"})
    parts = consumer.list_topics(topic, timeout=5).topics[topic].partitions
    total = sum(consumer.get_watermark_offsets(TopicPartition(topic, p), timeout=5)[1] for p in parts)
    consumer.close()
    return total


def test_events_reach_kafka():
    bootstrap = os.environ.get("KAFKA_BOOTSTRAP", "localhost:9094")
    kafka_or_skip(bootstrap)
    before = end_offsets(bootstrap, "orders.events")

    events, stats = order_events(20, invalid=0.5)
    errors, _ = send(events, bootstrap)

    assert errors == 0
    assert end_offsets(bootstrap, "orders.events") - before == 40 + sum(stats["invalid"].values())
