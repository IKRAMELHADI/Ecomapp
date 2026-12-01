import argparse
import os
import random
import sys
import time
from datetime import datetime, timedelta, timezone

from confluent_kafka import Producer

from events import TOPICS, make_event, to_bytes

# Identifiants et prix provisoires, en attendant le format de product_id décidé en équipe.
PRICES = {
    1001: 4990,
    1002: 1290,
    1003: 8990,
    1004: 15900,
    1005: 2490,
    1006: 3990,
    1007: 6490,
    1008: 990,
    1009: 12900,
    1010: 5490,
}


BROKEN_KINDS = ["json_illisible", "montant_decimal", "event_id_absent", "heure_hors_utc"]


def broken_event(kind, order_id, event_time):
    if kind == "json_illisible":
        return b'{"event_type": "order_created", "payload": '
    event = make_event("order_created", order_id, {"order_id": order_id, "total_cents": 4990}, event_time=event_time)
    if kind == "montant_decimal":
        event["payload"]["total_cents"] = 49.9
    elif kind == "event_id_absent":
        del event["event_id"]
    else:
        event["event_time"] = event_time.astimezone(timezone(timedelta(hours=1))).isoformat()
    return event


def order_events(count, rate=0, seed=0, duplicates=0.0, late=0.0, late_minutes=15, now=None, invalid=0.0):
    rng = random.Random(seed)
    now = now or datetime.now(timezone.utc)
    events = []
    stats = {"orders": count, "duplicates": 0, "late": 0, "invalid": {kind: 0 for kind in BROKEN_KINDS}}

    for n in range(count):
        items = [
            {"product_id": pid, "quantity": rng.randint(1, 3), "unit_price_cents": PRICES[pid]}
            for pid in rng.sample(sorted(PRICES), rng.randint(1, 3))
        ]
        order_id = n + 1
        event_time = now + timedelta(seconds=n / rate if rate else 0)
        if rng.random() < late:
            event_time -= timedelta(minutes=late_minutes)
            stats["late"] += 1

        event = make_event(
            "order_created",
            order_id,
            {
                "order_id": order_id,
                "customer_id": rng.randint(1, 500),
                "items": items,
                "total_cents": sum(i["quantity"] * i["unit_price_cents"] for i in items),
            },
            event_time=event_time,
        )
        events.append(event)

        # Renvoi applicatif à l'identique (même event_id) : l'idempotence du producteur Kafka ne le filtre pas,
        # c'est à Spark de le dédupliquer.
        if rng.random() < duplicates:
            events.append(event)
            stats["duplicates"] += 1

        # Message cassé envoyé en plus de la commande valide. Tirage seulement si l'option est active,
        # pour qu'une graine donne toujours les mêmes commandes qu'avant.
        if invalid and rng.random() < invalid:
            kind = rng.choice(BROKEN_KINDS)
            events.append(broken_event(kind, order_id, event_time))
            stats["invalid"][kind] += 1

    return events, stats


def send(events, bootstrap, rate=0):
    producer = Producer({"bootstrap.servers": bootstrap, "enable.idempotence": True, "acks": "all"})
    failed = []

    def on_delivery(err, msg):
        if err:
            failed.append(err)

    start = time.monotonic()
    for n, event in enumerate(events):
        if rate:
            delay = start + n / rate - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        if isinstance(event, bytes):
            topic, key, value = "orders.events", None, event
        else:
            topic, key, value = TOPICS[event["event_type"]], event["aggregate_id"], to_bytes(event)
        try:
            producer.produce(topic, key=key, value=value, on_delivery=on_delivery)
        except BufferError:
            # File d'envoi locale pleine sans limite de débit : on laisse partir des messages puis on réessaie.
            producer.poll(1)
            producer.produce(topic, key=key, value=value, on_delivery=on_delivery)
        producer.poll(0)

    unsent = producer.flush(30)
    return len(failed) + unsent, time.monotonic() - start


def main():
    parser = argparse.ArgumentParser(description="Envoie des commandes de test dans orders.events")
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--rate", type=float, default=10, help="événements par seconde, 0 = sans limite")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--duplicates", type=float, default=0.0, help="part des événements renvoyés")
    parser.add_argument("--late", type=float, default=0.0, help="part des événements antidatés")
    parser.add_argument("--late-minutes", type=int, default=15)
    parser.add_argument("--invalid", type=float, default=0.0, help="part de messages cassés envoyés en plus")
    args = parser.parse_args()

    events, stats = order_events(
        args.count, args.rate, args.seed, args.duplicates, args.late, args.late_minutes, invalid=args.invalid
    )
    errors, elapsed = send(events, os.environ.get("KAFKA_BOOTSTRAP", "localhost:9094"), args.rate)

    print(f"Commandes uniques : {stats['orders']}")
    print(f"Doublons : {stats['duplicates']}")
    print(f"En retard de {args.late_minutes} min : {stats['late']}")
    print(f"Invalides : {sum(stats['invalid'].values())} {stats['invalid']}")
    print(f"Messages envoyés : {len(events)}")
    print(f"Erreurs d'envoi : {errors}")
    print(f"Durée : {elapsed:.2f} s, débit : {len(events) / elapsed:.0f} msg/s")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
