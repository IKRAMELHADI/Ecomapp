from datetime import datetime, timedelta, timezone

import pytest

from events import TOPICS, check_event, from_bytes, make_event, to_bytes


def order_event(**changes):
    event = make_event("order_created", 123, {"order_id": 123, "total_cents": 4990})
    event.update(changes)
    return event


def test_valid_event_has_no_error():
    event = order_event()

    assert check_event(event) == []
    assert event["event_time"].endswith("Z")
    assert event["aggregate_id"] == "123"


def test_each_event_gets_its_own_id():
    assert order_event()["event_id"] != order_event()["event_id"]


def test_event_time_is_converted_to_utc():
    paris = timezone(timedelta(hours=1))
    event = make_event("order_created", 1, {}, event_time=datetime(2026, 11, 29, 13, 0, tzinfo=paris))

    assert event["event_time"] == "2026-11-29T12:00:00.000Z"


def test_missing_event_id_is_rejected():
    event = order_event()
    del event["event_id"]

    assert check_event(event) == ["champ manquant : event_id"]


@pytest.mark.parametrize(
    "changes, error",
    [
        ({"event_id": "abc"}, "event_id n'est pas un UUID"),
        ({"event_id": "0D6F0C3A-8F4E-4C6B-9C1E-1F2A3B4C5D6E"}, "event_id n'est pas un UUID"),
        ({"event_id": None}, "event_id n'est pas un UUID"),
        ({"event_type": "order_deleted"}, "event_type inconnu : order_deleted"),
        ({"schema_version": 2}, "schema_version différent de 1"),
        ({"schema_version": True}, "schema_version différent de 1"),
        ({"event_time": "2026-11-29T12:00:00"}, "event_time n'est pas un horodatage UTC"),
        ({"event_time": "2026-11-29T13:00:00+01:00"}, "event_time n'est pas un horodatage UTC"),
        ({"event_time": "hier"}, "event_time n'est pas un horodatage UTC"),
        ({"aggregate_id": ""}, "aggregate_id vide ou non textuel"),
        ({"aggregate_id": 123}, "aggregate_id vide ou non textuel"),
        ({"correlation_id": "commande-123"}, "correlation_id n'est pas un UUID"),
        ({"payload": []}, "payload n'est pas un objet"),
    ],
)
def test_invalid_envelope_is_rejected(changes, error):
    assert check_event(order_event(**changes)) == [error]


@pytest.mark.parametrize("amount", [49.90, -1, True, "4990", None])
def test_cents_must_be_positive_int(amount):
    event = order_event(payload={"order_id": 123, "total_cents": amount})

    assert check_event(event) == ["total_cents doit être un entier positif en centimes"]



@pytest.mark.parametrize("quantity", [2.5, -1, True, "3", None])
def test_stock_quantities_must_be_positive_int(quantity):
    event = make_event("stock_reserved", "1001-1", {"product_id": 1001, "warehouse_id": 1, "quantity": 2,
                                                    "available_quantity": quantity})

    assert check_event(event) == ["available_quantity doit être un entier positif ou nul"]


def test_stock_events_have_their_topic():
    for kind in ("stock_reserved", "stock_released", "stock_confirmed", "stock_adjusted"):
        event = make_event(kind, "1001-1", {"product_id": 1001, "warehouse_id": 1, "quantity": 0, "available_quantity": 0})
        assert (TOPICS[kind], check_event(event)) == ("inventory.events", [])


def test_warehouse_event_has_its_topic():
    event = make_event("warehouse_stock_updated", "1", {"warehouse_id": 1, "stock_quantity": 0, "capacity_units": 1})

    assert (TOPICS["warehouse_stock_updated"], check_event(event)) == ("logistics.events", [])


@pytest.mark.parametrize("items", [-1, 2.5, True, "3", None])
def test_cart_items_count_must_be_positive_int(items):
    event = make_event("cart_updated", "s-1", {"session_id": "s-1", "customer_id": None, "items_count": items,
                                               "cart_total_cents": 0})

    assert check_event(event) == ["items_count doit être un entier positif ou nul"]


def test_web_events_have_their_topic():
    for kind in ("cart_updated", "checkout_started"):
        event = make_event(kind, "s-1", {"session_id": "s-1", "customer_id": 7, "items_count": 0, "cart_total_cents": 0})
        assert (TOPICS[kind], check_event(event)) == ("web.events", [])


@pytest.mark.parametrize("capacity", [0, -1, 2.5, True, "100", None])
def test_capacity_must_be_strictly_positive_int(capacity):
    event = make_event("warehouse_stock_updated", "1", {"warehouse_id": 1, "stock_quantity": 10,
                                                         "capacity_units": capacity})

    assert check_event(event) == ["capacity_units doit être un entier strictement positif"]


def test_errors_are_all_reported():
    event = order_event(event_id="abc", event_type="order_deleted", payload={"total_cents": -5})

    assert len(check_event(event)) == 3


def test_non_object_is_rejected():
    assert check_event(["order_created"]) == ["l'événement n'est pas un objet JSON"]


def test_bytes_round_trip():
    event = order_event(payload={"order_id": 123, "total_cents": 4990, "city": "Évry"})

    assert from_bytes(to_bytes(event)) == event


def test_every_topic_exists_in_compose():
    assert set(TOPICS.values()) == {
        "orders.events",
        "payments.events",
        "inventory.events",
        "logistics.events",
        "catalog.events",
        "web.events",
    }
