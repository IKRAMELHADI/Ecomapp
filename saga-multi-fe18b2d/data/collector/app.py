import logging
import os
from contextlib import asynccontextmanager
from typing import Literal
from uuid import UUID

import jwt
from fastapi import FastAPI, Header, HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from pydantic import BaseModel, ConfigDict, Field

from events import TOPICS, check_event, make_event, to_bytes

log = logging.getLogger("collector")
JWT_SECRET = os.environ.get("AQUASAVE_JWT_SECRET", "")
received = Counter("aquasave_web_events_total", "Événements web reçus", ["event_type", "result"])


class WebEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_type: Literal["product_clicked", "cart_updated", "checkout_started"]
    session_id: UUID
    product_id: int | None = Field(None, ge=1, le=2147483647)
    items_count: int | None = Field(None, ge=0, le=10000)
    cart_total_cents: int | None = Field(None, ge=0, le=2147483647)


class Producer:
    def __init__(self, bootstrap):
        from confluent_kafka import Producer as Kafka
        self.kafka = Kafka({"bootstrap.servers": bootstrap, "acks": "all", "enable.idempotence": True,
                            "message.timeout.ms": 30000})

    def send(self, topic, key, value):
        self.kafka.produce(topic, key=key, value=value)
        self.kafka.poll(0)

    def close(self):
        self.kafka.flush(5)


@asynccontextmanager
async def lifespan(app):
    if not hasattr(app.state, "producer"):
        app.state.producer = Producer(os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092"))
    yield
    app.state.producer.close()


app = FastAPI(title="AquaSave collecteur web", lifespan=lifespan)


def customer_of(authorization):
    # Le client vient du jeton, jamais du corps : un visiteur ne peut pas parler au nom d'un client.
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    try:
        claims = jwt.decode(token, JWT_SECRET, algorithms=["HS256"], issuer="aquasave-auth", audience="aquasave-api")
    except jwt.PyJWTError:
        raise HTTPException(401, "jeton invalide")
    return claims.get("customer_id") if claims.get("roles") == ["customer"] else None


@app.post("/v1/events/web", status_code=202)
def collect(body: WebEvent, authorization: str | None = Header(None)):
    if body.event_type == "product_clicked":
        if body.product_id is None:
            raise HTTPException(422, "product_id est requis pour un clic")
        payload = {"product_id": body.product_id}
    else:
        if body.items_count is None or body.cart_total_cents is None:
            raise HTTPException(422, "items_count et cart_total_cents sont requis pour le panier")
        payload = {"items_count": body.items_count, "cart_total_cents": body.cart_total_cents}
    session = str(body.session_id)
    payload = {"session_id": session, "customer_id": customer_of(authorization), **payload}
    event = make_event(body.event_type, session, payload)
    errors = check_event(event)
    if errors:
        received.labels(body.event_type, "refused").inc()
        raise HTTPException(422, "; ".join(errors))
    try:
        app.state.producer.send(TOPICS[body.event_type], session, to_bytes(event))
    except BufferError:
        received.labels(body.event_type, "refused").inc()
        raise HTTPException(503, "file d'envoi Kafka pleine", headers={"Retry-After": "1"})
    received.labels(body.event_type, "accepted").inc()
    return {"event_id": event["event_id"]}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
