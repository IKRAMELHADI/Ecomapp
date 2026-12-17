import json
import logging
import os
import uuid
from datetime import datetime, timezone

logger = logging.getLogger("uvicorn.error")
TOPIC = "catalog.events"


def envelope(event_type, product_id, payload):
    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return {
        "event_id": str(uuid.uuid4()), "event_type": event_type, "schema_version": 1, "event_time": now,
        "aggregate_id": str(product_id), "correlation_id": str(uuid.uuid4()), "payload": payload,
    }


def product_payload(document):
    return {key: document[key] for key in ("product_id", "name", "category", "price_cents", "active")}


class Publisher:
    # MongoDB sans réplica n'a pas de transaction : pas d'Outbox ici. L'événement part juste après l'écriture ;
    # le producteur le garde en mémoire et réessaie 5 minutes si Kafka ne répond pas, puis le journalise perdu.
    def __init__(self, bootstrap=None):
        bootstrap = bootstrap or os.getenv("KAFKA_BOOTSTRAP")
        self.producer = None
        if bootstrap:
            from confluent_kafka import Producer
            self.producer = Producer({"bootstrap.servers": bootstrap, "acks": "all", "enable.idempotence": True})

    def publish(self, event_type, product_id, payload):
        if self.producer is None:
            return
        event = envelope(event_type, product_id, payload)
        self.producer.produce(TOPIC, key=str(product_id), value=json.dumps(event, ensure_ascii=False),
                              on_delivery=self.delivered)
        self.producer.poll(0)

    @staticmethod
    def delivered(error, message):
        if error is not None:
            logger.error("catalog_event_lost key=%s error=%s", message.key(), error)

    def close(self):
        if self.producer is not None:
            self.producer.flush(5)
