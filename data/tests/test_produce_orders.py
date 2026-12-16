import json
import os
from datetime import datetime, timedelta, timezone

import pytest
from confluent_kafka import Consumer, KafkaException, TopicPartition
from confluent_kafka.admin import AdminClient

from events import check_event, iso_utc
from produce_orders import (CATALOG, PAYMENT_LIMIT_CENTS, PRICES, WAREHOUSES, broken_event, operation_id,
                            order_events, payment_id, send)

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


def test_lines_use_the_catalog_products_and_prices():
    with open(CATALOG, encoding="utf-8") as f:
        catalog = {p["product_id"]: p for p in json.load(f)["products"]}
    events, _ = order_events(300, seed=21, now=NOW)

    lines = [i for e in created(events) for i in e["payload"]["items"]]
    assert {i["product_id"] for i in lines} == set(PRICES) <= set(catalog)
    assert all(catalog[i["product_id"]]["status"] == "active" for i in lines)
    assert all(i["unit_price_cents"] == catalog[i["product_id"]]["price_cents"] for i in lines)


def test_each_order_ships_from_one_known_warehouse():
    events, _ = order_events(100, seed=22, now=NOW)

    per_order = [{i["warehouse_id"] for i in e["payload"]["items"]} for e in created(events)]
    assert all(len(found) == 1 for found in per_order)
    assert set().union(*per_order) == set(WAREHOUSES)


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



def test_pace_counts_one_slot_per_order_and_none_for_broken_messages():
    events, stats = order_events(200, seed=18, duplicates=0.2, invalid=0.3, payments=True, now=NOW)

    slots = {operation_id(e, ("order_created",)) for e in events} - {None}
    assert len(slots) == stats["orders"]
    for kind in ("json_illisible", "montant_decimal", "event_id_absent", "heure_hors_utc"):
        assert operation_id(broken_event(kind, 1, NOW), ("order_created",)) is None


def test_failure_burst_forces_refused_payments():
    events, stats = order_events(60, seed=19, payments=True, failure_burst=(10, 25), now=NOW)

    first = int(NOW.timestamp() * 1_000_000)
    burst = {first + n for n in range(10, 35)}
    refused = {e["payload"]["order_id"] for e in of_type(events, "payment_failed")}
    assert stats["burst"] == 25
    assert burst <= refused
    assert all(e["payload"]["total_cents"] > PAYMENT_LIMIT_CENTS for e in created(events)
               if e["payload"]["order_id"] in burst)
    assert all(e["event_type"] == "order_failed" for e in events
               if e["event_type"].startswith("order_") and e["event_type"] != "order_created"
               and e["payload"]["order_id"] in burst)


def test_payment_replays_resend_a_payment_with_a_new_event_id():
    events, stats = order_events(50, seed=20, payments=True, payment_replays=1.0, now=NOW)

    payments = of_type(events, "payment_succeeded", "payment_failed")
    assert stats["payment_replays"] == 50 and len(payments) == 100
    assert len({p["event_id"] for p in payments}) == 100
    assert len({p["payload"]["payment_id"] for p in payments}) == 50
    by_id = {}
    for p in payments:
        by_id.setdefault(p["payload"]["payment_id"], []).append((p["event_type"], p["payload"], p["event_time"]))
    assert all(a == b for a, b in by_id.values())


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


def test_refused_order_carries_the_orders_service_reason():
    events, _ = order_events(300, seed=23, now=NOW)

    failed = of_type(events, "order_failed")
    assert failed and all(e["payload"]["status"] == "payment_failed" for e in failed)
    assert {e["payload"]["reason"] for e in failed} == {"payment_failed"}
    assert all("reason" not in e["payload"] for e in of_type(events, "order_confirmed"))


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



def of_type(events, *types):
    return [e for e in events if e["event_type"] in types]


def test_no_payment_by_default():
    events, stats = order_events(50, seed=9, now=NOW)

    assert not of_type(events, "payment_succeeded", "payment_failed")
    assert stats["payments_failed"] == 0


def test_each_order_has_one_payment_matching_its_outcome():
    events, stats = order_events(300, seed=10, payments=True, now=NOW)

    orders = {e["payload"]["order_id"]: e for e in created(events)}
    outcomes = {e["payload"]["order_id"]: e for e in of_type(events, "order_confirmed", "order_failed")}
    payments = of_type(events, "payment_succeeded", "payment_failed")
    assert sorted(p["payload"]["order_id"] for p in payments) == sorted(orders)
    for p in payments:
        order_id = p["payload"]["order_id"]
        assert p["payload"]["amount_cents"] == orders[order_id]["payload"]["total_cents"]
        assert (p["event_type"] == "payment_succeeded") == (outcomes[order_id]["event_type"] == "order_confirmed")
        assert p["correlation_id"] == orders[order_id]["correlation_id"]
        assert p["event_time"] == orders[order_id]["event_time"]
        assert p["aggregate_id"] == str(p["payload"]["payment_id"]) == str(payment_id(order_id))
    assert stats["payments_failed"] == len(of_type(events, "payment_failed")) == stats["failed"] > 0
    assert all(check_event(e) == [] for e in events)


def test_payment_follows_the_creation_and_precedes_the_outcome():
    events, _ = order_events(20, seed=11, payments=True, now=NOW)

    assert [e["event_type"].split("_")[0] for e in events] == ["order", "payment", "order"] * 20


def test_failed_payment_carries_the_payments_service_reason():
    events, _ = order_events(300, seed=12, payments=True, now=NOW)

    failed = of_type(events, "payment_failed")
    assert failed and all(p["payload"]["status"] == "failed" for p in failed)
    assert {p["payload"]["reason"] for p in failed} == {"amount_exceeds_limit"}
    assert all(p["payload"]["reason"] is None for p in of_type(events, "payment_succeeded"))


def test_incoherent_events_stay_valid_and_are_listed_by_kind():
    events, stats = order_events(400, seed=14, payments=True, incoherent=0.2, now=NOW)

    assert all(check_event(e) == [] for e in events)
    assert set(stats["incoherent"]) == {"issue_sans_creation", "issues_contradictoires", "montant_issue",
                                        "lignes_total", "montant_paiement", "paiement_sans_commande"}
    assert all(ids for ids in stats["incoherent"].values())
    flagged = [i for ids in stats["incoherent"].values() for i in ids]
    assert len(flagged) == len(set(flagged)) < 400


def test_each_incoherence_breaks_its_rule():
    events, stats = order_events(400, seed=15, payments=True, incoherent=0.3, now=NOW)
    bad = stats["incoherent"]
    orders = {e["payload"]["order_id"]: e["payload"] for e in created(events)}
    outcomes = {}
    for e in of_type(events, "order_confirmed", "order_failed"):
        outcomes.setdefault(e["payload"]["order_id"], []).append(e)
    payments = {e["payload"]["order_id"]: e["payload"] for e in of_type(events, "payment_succeeded", "payment_failed")}
    lines = lambda order: sum(i["quantity"] * i["unit_price_cents"] for i in order["items"])

    broken = {order_id for order_id, order in orders.items() if lines(order) != order["total_cents"]}
    assert broken == set(bad["lignes_total"])
    contradictory = {order_id for order_id, found in outcomes.items()
                     if len({e["event_type"] for e in found}) == 2}
    assert contradictory == set(bad["issues_contradictoires"])
    mismatched = {order_id for order_id, found in outcomes.items() if order_id in orders
                  and found[0]["payload"]["total_cents"] != orders[order_id]["total_cents"]}
    assert mismatched == set(bad["montant_issue"])
    wrong_amount = {order_id for order_id, p in payments.items() if order_id in orders
                    and p["amount_cents"] != orders[order_id]["total_cents"]}
    assert wrong_amount == set(bad["montant_paiement"])
    # Les orphelins portent un autre identifiant que la commande tirée : on en compte autant.
    assert len(set(outcomes) - set(orders)) == len(bad["issue_sans_creation"])
    assert len(set(payments) - set(orders)) == len(bad["paiement_sans_commande"])


def test_kpi_counts_first_confirmation_of_each_order_even_incoherent():
    events, stats = order_events(400, seed=16, payments=True, incoherent=0.3, replays=0.2, duplicates=0.1, now=NOW)

    first = {}
    for e in of_type(events, "order_confirmed"):
        first.setdefault(e["payload"]["order_id"], e["payload"]["total_cents"])
    assert (stats["confirmed"], stats["revenue_cents"]) == (len(first), sum(first.values()))


def test_same_seed_gives_same_incoherences():
    first, first_stats = order_events(100, seed=17, payments=True, incoherent=0.3, now=NOW)
    second, second_stats = order_events(100, seed=17, payments=True, incoherent=0.3, now=NOW)

    assert first_stats == second_stats
    assert [(e["event_type"], e["payload"]) for e in first] == [(e["event_type"], e["payload"]) for e in second]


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
