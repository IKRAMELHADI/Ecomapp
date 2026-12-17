"""Kafka Outbox Relay for Orders.

Reads unpublished events from the orders.outbox table and publishes them to Kafka.
Runs as a standalone process.
"""
import json
import os
import signal
import sys
import time
from datetime import datetime, timezone

import psycopg
from confluent_kafka import Producer


# Configuration from environment
KAFKA_BOOTSTRAP = os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092")
POSTGRES_DSN = os.environ.get("ORDERS_DB_DSN", "host=postgres dbname=aquasave user=orders_service")
POLL_INTERVAL = float(os.environ.get("OUTBOX_POLL_INTERVAL", "1.0"))
BATCH_SIZE = int(os.environ.get("OUTBOX_BATCH_SIZE", "100"))
MAX_ATTEMPTS = int(os.environ.get("OUTBOX_MAX_ATTEMPTS", "10"))


# Kafka producer configuration
producer = Producer({
    "bootstrap.servers": KAFKA_BOOTSTRAP,
    "acks": "all",
    "enable.idempotence": True,
    "max.in.flight.requests.per.connection": 5,
    "linger.ms": 5,
    "compression.type": "snappy",
})


# Topic mapping
TOPICS = {
    "order_created": "orders.events",
    "order_confirmed": "orders.events",
    "order_failed": "orders.events",
    "order_cancellation_requested": "orders.events",
    "order_cancelled": "orders.events",
    "order_status_changed": "orders.events",
}


def get_unpublished_events(conn, batch_size):
    """Fetch unpublished events from the outbox, ordered by event_time."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT event_id, event_type, event_time, aggregate_id, correlation_id, payload, attempts
            FROM orders.outbox
            WHERE NOT published
            ORDER BY event_time
            LIMIT %s
            FOR UPDATE SKIP LOCKED
            """,
            (batch_size,),
        )
        return cur.fetchall()


def mark_published(conn, event_id):
    """Mark an event as published."""
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE orders.outbox
            SET published = TRUE, published_at = NOW()
            WHERE event_id = %s
            """,
            (event_id,),
        )


def increment_attempts(conn, event_id, error_msg):
    """Increment attempt counter and record error."""
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE orders.outbox
            SET attempts = attempts + 1, last_error = %s
            WHERE event_id = %s
            """,
            (error_msg, event_id),
        )


def delivery_report(err, msg):
    if err:
        sys.stderr.write(f"Kafka delivery failed: {err}\n")
    else:
        sys.stderr.write(f"Published to {msg.topic()} [{msg.partition()}] @ offset {msg.offset()}\n")


def main():
    # Signal handling for graceful shutdown
    shutdown = False

    def signal_handler(signum, frame):
        nonlocal shutdown
        sys.stderr.write("Shutdown signal received\n")
        shutdown = True

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    sys.stderr.write(f"Starting Orders Outbox Relay\n")
    sys.stderr.write(f"Kafka: {KAFKA_BOOTSTRAP}\n")
    sys.stderr.write(f"Poll interval: {POLL_INTERVAL}s, Batch size: {BATCH_SIZE}\n")

    # Connect to PostgreSQL
    password_file = os.environ.get("ORDERS_DB_PASSWORD_FILE")
    options = {}
    if password_file:
        from pathlib import Path
        options["password"] = Path(password_file).read_text(encoding="utf8").rstrip("\r\n")
    conn = psycopg.connect(POSTGRES_DSN, autocommit=True, **options)
    sys.stderr.write("Connected to PostgreSQL\n")

    try:
        while not shutdown:
            # Fetch unpublished events
            events = get_unpublished_events(conn, BATCH_SIZE)

            if not events:
                time.sleep(POLL_INTERVAL)
                continue

            sys.stderr.write(f"Processing {len(events)} events\n")

            for event in events:
                event_id, event_type, event_time, aggregate_id, correlation_id, payload, attempts = event

                if event_type not in TOPICS:
                    sys.stderr.write(f"Unknown event type: {event_type}\n")
                    continue

                try:
                    # Build event payload per Idriss contract
                    payload_dict = {
                        "event_id": str(event_id),
                        "event_type": event_type,
                        "schema_version": 1,
                        "event_time": event_time.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                        "aggregate_id": str(aggregate_id),
                        "correlation_id": str(correlation_id),
                        "payload": payload,
                    }
                    topic = TOPICS[event_type]
                    key = str(aggregate_id)  # aggregate_id as key for ordering
                    value = json.dumps(payload_dict, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

                    # Publish to Kafka
                    deliveries = []
                    producer.produce(topic, key=key, value=value,
                                     on_delivery=lambda err, msg, result=deliveries: result.append(err))
                    if producer.flush(timeout=10) or deliveries != [None]:
                        raise RuntimeError(f"Kafka delivery not acknowledged: {deliveries}")

                    mark_published(conn, event_id)
                    sys.stderr.write(f"Published {event_type} for aggregate {aggregate_id}\n")

                except Exception as e:
                    error_msg = str(e)
                    sys.stderr.write(f"Failed to publish event {event_id}: {error_msg}\n")
                    increment_attempts(conn, event_id, error_msg)

            # Small delay to prevent tight loop
            time.sleep(0.01)

    finally:
        producer.flush(timeout=30)
        conn.close()
        sys.stderr.write("Orders Outbox Relay stopped\n")


if __name__ == "__main__":
    main()