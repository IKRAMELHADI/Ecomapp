import copy
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "data"))

from events import FIELDS, TOPICS, check_event
from produce_orders import order_events
from produce_stock import stock_events, warehouse_events
from produce_web import web_events

CONTRACT = yaml.safe_load((ROOT / "contracts/events/asyncapi.yaml").read_text(encoding="utf-8"))
REAL = [json.loads(line) for line in
        (ROOT / "contracts/events/examples/ameni-essai.jsonl").read_text(encoding="utf-8").splitlines()]
NOW = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)


def validator(event_type):
    # Le contrat sert de document racine : les $ref "#/components/..." s'y résolvent.
    schema = {"allOf": [{"$ref": f"#/components/messages/{event_type}/payload"}], "components": CONTRACT["components"]}
    return Draft202012Validator(schema)


def schema_errors(event):
    return [error.message for error in validator(event["event_type"]).iter_errors(event)]


def channels():
    return {name: channel for name, channel in CONTRACT["channels"].items()}


def contract_topics():
    return {kind: channel["address"] for channel in channels().values() for kind in channel["messages"]}


def expected_key(event):
    channel = next(c for c in channels().values() if c["address"] == TOPICS[event["event_type"]])
    return channel["x-key"].format(**event["payload"])


def producer_events():
    orders, _ = order_events(200, seed=1, payments=True, now=NOW)
    stock, _ = stock_events(300, seed=2, now=NOW)
    warehouses, _ = warehouse_events(100, seed=3, now=NOW)
    web = web_events(100, seed=4, now=NOW)[0]
    return orders + stock + warehouses + web


def examples():
    return [(kind, example["payload"]) for kind, message in CONTRACT["components"]["messages"].items()
            for example in message.get("examples", [])]


def test_contract_lists_the_same_events_and_topics_as_the_code():
    assert contract_topics() == TOPICS


def test_contract_envelope_is_the_code_envelope():
    envelope = CONTRACT["components"]["schemas"]["Envelope"]
    assert tuple(envelope["required"]) == FIELDS
    assert set(envelope["properties"]) == set(FIELDS)


def test_contract_is_a_valid_json_schema():
    Draft202012Validator.check_schema({"components": CONTRACT["components"]})


@pytest.mark.parametrize("kind,event", examples(), ids=[kind for kind, _ in examples()])
def test_examples_pass_the_contract_and_the_lake_check(kind, event):
    assert event["event_type"] == kind
    assert schema_errors(event) == []
    assert check_event(event) == []
    assert event["aggregate_id"] == expected_key(event)


def test_every_published_event_has_an_example():
    reserved = {kind for kind, message in CONTRACT["components"]["messages"].items()
                if "Réservé" in message["summary"]}
    assert {kind for kind, _ in examples()} == set(TOPICS) - reserved


def test_producer_events_follow_the_contract():
    events = producer_events()
    assert {e["event_type"] for e in events} >= {"order_created", "order_confirmed", "order_failed",
                                                 "payment_succeeded", "payment_failed", "stock_reserved",
                                                 "stock_released", "stock_confirmed", "stock_adjusted",
                                                 "warehouse_stock_updated", "product_clicked", "cart_updated",
                                                 "checkout_started"}
    wrong = [(e["event_type"], schema_errors(e)) for e in events if schema_errors(e)]
    assert wrong == []
    assert [e for e in events if e["aggregate_id"] != expected_key(e)] == []


def test_messages_published_by_the_services_follow_the_contract():
    assert len(REAL) == 35
    for message in REAL:
        event = message["value"]
        assert message["topic"] == TOPICS[event["event_type"]]
        assert schema_errors(event) == [], event["event_type"]
        assert check_event(event) == []
        assert message["key"] == event["aggregate_id"] == expected_key(event)


def broken(change):
    event = copy.deepcopy(examples()[0][1])
    change(event)
    return event


@pytest.mark.parametrize("change", [
    lambda e: e.pop("event_id"),
    lambda e: e.update(event_id=e["event_id"].upper()),
    lambda e: e.update(event_time="2026-12-16T23:33:01.053+02:00"),
    lambda e: e.update(schema_version=2),
    lambda e: e.update(aggregate_id=""),
    lambda e: e["payload"].update(total_cents=1580.5),
    lambda e: e["payload"].update(total_cents=-1),
    lambda e: e["payload"].update(discount_cents=-5),
    lambda e: e["payload"].update(quantity=-2),
    lambda e: e["payload"].update(capacity_units=0),
    lambda e: e.update(payload=[]),
], ids=["sans-event_id", "uuid-majuscules", "heure-hors-utc", "version-2", "agregat-vide", "montant-decimal",
        "montant-negatif", "champ-cents-en-plus", "quantite-negative", "capacite-nulle", "contenu-non-objet"])
def test_contract_refuses_what_the_lake_refuses(change):
    event = broken(change)
    assert check_event(event) != []
    assert schema_errors(event) != []


def test_order_without_lines_is_refused_by_the_contract_only():
    # Écart écrit dans le contrat : le contrôle d'entrée du lake ne connaît que les règles communes,
    # la zone curated écarte cette commande.
    event = broken(lambda e: e["payload"].pop("items"))
    assert check_event(event) == []
    assert schema_errors(event) != []


def test_dashboard_contract_is_the_copy_read_by_the_api():
    # L'image de l'API est construite depuis data/api et ne voit pas contracts/ : elle garde une copie du contrat.
    reference = (ROOT / "contracts/openapi/dashboard.yaml").read_text(encoding="utf-8").splitlines()
    served = (ROOT / "data/api/openapi.yaml").read_text(encoding="utf-8").splitlines()
    assert reference == served
