import json
import os
import time
import uuid

os.environ["AQUASAVE_JWT_SECRET"] = "s" * 32

import jwt
import pytest
from fastapi.testclient import TestClient

import app as collector
from events import check_event

SESSION = str(uuid.uuid4())


class Sent:
    def __init__(self):
        self.messages = []

    def send(self, topic, key, value):
        self.messages.append((topic, key, json.loads(value)))

    def close(self):
        pass


@pytest.fixture
def sent():
    collector.app.state.producer = Sent()
    with TestClient(collector.app) as client:
        yield client, collector.app.state.producer.messages
    del collector.app.state.producer


def token(roles, **claims):
    now = int(time.time())
    return "Bearer " + jwt.encode({"iss": "aquasave-auth", "aud": "aquasave-api", "sub": "x", "roles": roles,
                                   "iat": now, "exp": now + 900, **claims}, "s" * 32, algorithm="HS256")


def test_click_of_a_visitor(sent):
    client, messages = sent
    response = client.post("/v1/events/web", json={"event_type": "product_clicked", "session_id": SESSION,
                                                   "product_id": 1001})
    assert response.status_code == 202
    topic, key, event = messages[0]
    assert (topic, key, event["aggregate_id"]) == ("web.events", SESSION, SESSION)
    assert event["payload"] == {"session_id": SESSION, "customer_id": None, "product_id": 1001}
    assert check_event(event) == []


def test_cart_of_a_customer_takes_the_id_from_the_token(sent):
    client, messages = sent
    body = {"event_type": "cart_updated", "session_id": SESSION, "items_count": 2, "cart_total_cents": 1580}
    client.post("/v1/events/web", json=body, headers={"Authorization": token(["customer"], customer_id=7)})
    client.post("/v1/events/web", json={**body, "event_type": "checkout_started"},
                headers={"Authorization": token(["admin"])})
    assert [m[2]["payload"]["customer_id"] for m in messages] == [7, None]
    assert messages[1][2]["event_type"] == "checkout_started"


@pytest.mark.parametrize("body", [
    {"event_type": "product_clicked", "session_id": SESSION},
    {"event_type": "cart_updated", "session_id": SESSION, "items_count": 1},
    {"event_type": "order_created", "session_id": SESSION, "product_id": 1},
    {"event_type": "product_clicked", "session_id": "pas-un-uuid", "product_id": 1},
    {"event_type": "cart_updated", "session_id": SESSION, "items_count": 1, "cart_total_cents": -5},
    {"event_type": "product_clicked", "session_id": SESSION, "product_id": 1, "customer_id": 3},
])
def test_invalid_events_are_refused(sent, body):
    client, messages = sent
    assert client.post("/v1/events/web", json=body).status_code == 422
    assert messages == []


def test_forged_token_is_refused(sent):
    client, messages = sent
    forged = "Bearer " + jwt.encode({"roles": ["customer"], "customer_id": 1}, "autre-cle" * 4, algorithm="HS256")
    response = client.post("/v1/events/web", headers={"Authorization": forged},
                           json={"event_type": "product_clicked", "session_id": SESSION, "product_id": 1})
    assert response.status_code == 401 and messages == []


def test_metrics_count_accepted_events(sent):
    client, _ = sent
    client.post("/v1/events/web", json={"event_type": "product_clicked", "session_id": SESSION, "product_id": 5})
    assert 'aquasave_web_events_total{event_type="product_clicked",result="accepted"}' in client.get("/metrics").text
