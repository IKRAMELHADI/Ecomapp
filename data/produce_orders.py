import argparse
import json
import os
import random
import sys
import time
from datetime import datetime, timedelta, timezone

from confluent_kafka import Producer

from events import TOPICS, check_event, make_event, to_bytes

# Catalogue de départ d'AquaSave, le même que celui chargé dans Catalog et Inventory. Orders refuse un produit archivé
# ou un prix différent du catalogue : seuls les produits actifs, à leur prix.
CATALOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed", "aquasave_catalog.json")
with open(CATALOG, encoding="utf-8") as f:
    PRICES = {p["product_id"]: p["price_cents"] for p in json.load(f)["products"] if p["status"] == "active"}

WAREHOUSES = (1, 2)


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


# Règle du service Payments : accepté jusqu'à 200 € inclus, refusé au-dessus.
PAYMENT_LIMIT_CENTS = 20000

# Événements valides mais contraires aux règles métier, que la zone curated doit mettre en quarantaine.
INCOHERENT_KINDS = ["issue_sans_creation", "issues_contradictoires", "montant_issue", "lignes_total"]
PAYMENT_INCOHERENT_KINDS = ["montant_paiement", "paiement_sans_commande"]


def payment_id(order_id):
    # Distinct de l'identifiant de commande : une jointure sur la mauvaise colonne ne retrouverait rien.
    return order_id * 10 + 1


def payment_event(order_id, amount, paid, correlation_id, event_time):
    # Contenu du service Payments d'Ameni, clé payment_id comme son Outbox.
    payload = {"payment_id": payment_id(order_id), "order_id": order_id, "amount_cents": amount, "currency": "EUR",
               "status": "succeeded" if paid else "failed", "reason": None if paid else "amount_exceeds_limit"}
    return make_event("payment_succeeded" if paid else "payment_failed", payment_id(order_id), payload,
                      correlation_id=correlation_id, event_time=event_time)


def order_events(count, rate=0, seed=0, duplicates=0.0, late=0.0, late_minutes=15, now=None, invalid=0.0, replays=0.0,
                 payments=False, incoherent=0.0, payment_replays=0.0, failure_burst=None):
    rng = random.Random(seed)
    now = now or datetime.now(timezone.utc)
    events = []
    # Identifiants uniques d'un lancement à l'autre, comme ceux d'Orders : le KPI dédoublonne par commande.
    first_id = int(now.timestamp() * 1_000_000)
    stats = {"orders": count, "confirmed": 0, "failed": 0, "revenue_cents": 0, "duplicates": 0, "replays": 0, "late": 0,
             "invalid": {kind: 0 for kind in BROKEN_KINDS}, "payments_failed": 0, "payment_replays": 0, "burst": 0,
             "incoherent": {kind: [] for kind in INCOHERENT_KINDS + (PAYMENT_INCOHERENT_KINDS if payments else [])}}
    kinds = list(stats["incoherent"])
    # Ce que compte le KPI du flux : la première confirmation de chaque commande.
    kpi = {}

    # Le produit le plus cher, en quantité suffisante pour dépasser la limite de paiement.
    top = max(PRICES, key=PRICES.get)
    over_limit = PAYMENT_LIMIT_CENTS // PRICES[top] + 1

    for n in range(count):
        # Un entrepôt par commande, comme la demande reçue par Orders.
        warehouse = rng.choice(WAREHOUSES)
        items = [
            {"product_id": pid, "warehouse_id": warehouse, "quantity": rng.randint(1, 3),
             "unit_price_cents": PRICES[pid]}
            for pid in rng.sample(sorted(PRICES), rng.randint(1, 3))
        ]
        order_id = first_id + n
        # Rafale de refus : des commandes au-dessus de 200 €, pour faire un pic d'échecs de paiement.
        if failure_burst and failure_burst[0] <= n < failure_burst[0] + failure_burst[1]:
            items = [{"product_id": top, "warehouse_id": warehouse, "quantity": over_limit,
                      "unit_price_cents": PRICES[top]}]
            stats["burst"] += 1
        total = sum(i["quantity"] * i["unit_price_cents"] for i in items)
        event_time = now + timedelta(seconds=n / rate if rate else 0)
        if rng.random() < late:
            event_time -= timedelta(minutes=late_minutes)
            stats["late"] += 1
        kind = rng.choice(kinds) if incoherent and rng.random() < incoherent else None
        if kind:
            stats["incoherent"][kind].append(order_id)
        if kind == "lignes_total":
            total += 100

        created = make_event(
            "order_created",
            order_id,
            {"order_id": order_id, "customer_id": rng.randint(1, 500), "currency": "EUR", "items": items,
             "total_cents": total},
            event_time=event_time,
        )
        paid = total <= PAYMENT_LIMIT_CENTS
        outcome = {"order_id": order_id, "status": "paid" if paid else "payment_failed",
                   "total_cents": total + 100 if kind == "montant_issue" else total, "currency": "EUR"}
        if not paid:
            outcome["reason"] = "payment_failed"
        # Même instant que la création : le délai de la Saga n'a pas d'effet sur les KPI par minute.
        result = make_event("order_confirmed" if paid else "order_failed", order_id, outcome,
                            correlation_id=created["correlation_id"], event_time=event_time)
        if not paid:
            stats["failed"] += 1

        saga = [created]
        if payments:
            amount = total + 100 if kind == "montant_paiement" else total
            saga.append(payment_event(order_id, amount, paid, created["correlation_id"], event_time))
            stats["payments_failed"] += not paid
            # Un relais qui republie le paiement sans le garder : nouvel event_id, même payment_id.
            if payment_replays and rng.random() < payment_replays:
                saga.append(payment_event(order_id, amount, paid, created["correlation_id"], event_time))
                stats["payment_replays"] += 1
        saga.append(result)
        if kind == "issues_contradictoires":
            opposite = {"order_id": order_id, "status": "payment_failed" if paid else "paid", "total_cents": total,
                        "currency": "EUR"}
            if paid:
                opposite["reason"] = "payment_failed"
            saga.append(make_event("order_failed" if paid else "order_confirmed", order_id, opposite,
                                   correlation_id=created["correlation_id"], event_time=event_time))
        # Hors de la plage des commandes créées : une issue ou un paiement qui ne renvoie à aucune création.
        orphan = first_id + count + n
        if kind == "issue_sans_creation":
            saga.append(make_event("order_confirmed", orphan, {"order_id": orphan, "status": "paid", "total_cents": total,
                                                               "currency": "EUR"}, event_time=event_time))
        if kind == "paiement_sans_commande":
            saga.append(payment_event(orphan, total, True, None, event_time))

        for event in saga:
            if event["event_type"] == "order_confirmed":
                kpi.setdefault(event["payload"]["order_id"], event["payload"]["total_cents"])
            events.append(event)
            # Même event_id : l'idempotence Kafka ne le filtre pas, c'est à Spark de dédupliquer.
            if rng.random() < duplicates:
                events.append(event)
                stats["duplicates"] += 1

        # Un service qui republie sa confirmation sans la garder : nouvel event_id, même commande.
        if replays and paid and rng.random() < replays:
            events.append(make_event("order_confirmed", order_id, outcome, correlation_id=created["correlation_id"],
                                     event_time=event_time))
            stats["replays"] += 1

        # Tirage seulement si l'option est active : une graine redonne les mêmes commandes.
        if invalid and rng.random() < invalid:
            kind = rng.choice(BROKEN_KINDS)
            events.append(broken_event(kind, order_id, event_time))
            stats["invalid"][kind] += 1

    stats["confirmed"], stats["revenue_cents"] = len(kpi), sum(kpi.values())
    return events, stats


def operation_id(event, paced):
    # Le débit compte les opérations (une commande, un mouvement de stock) : la suite de la Saga, les doublons
    # et les messages cassés, même sans event_id, partent avec la leur.
    if isinstance(event, dict) and event.get("event_type") in paced and not check_event(event):
        return event["event_id"]
    return None


def send(events, bootstrap, rate=0, topic=None, paced=("order_created",), at=None):
    producer = Producer({"bootstrap.servers": bootstrap, "enable.idempotence": True, "acks": "all"})
    failed = []

    def on_delivery(err, msg):
        if err:
            failed.append(err)

    start = time.monotonic()
    seen, slot = set(), -1
    for n, event in enumerate(events):
        operation = operation_id(event, paced)
        if at:
            # Heure d'envoi imposée, en secondes depuis le début : le temps accéléré du producteur web.
            delay = start + at[n] - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        elif operation and operation not in seen:
            seen.add(operation)
            slot += 1
            delay = start + slot / rate - time.monotonic() if rate else 0
            if delay > 0:
                time.sleep(delay)
        if isinstance(event, bytes):
            target, key, value = "orders.events", None, event
        else:
            target, key, value = TOPICS[event["event_type"]], event["aggregate_id"], to_bytes(event)
        target = topic or target
        try:
            producer.produce(target, key=key, value=value, on_delivery=on_delivery)
        except BufferError:
            producer.poll(1)
            producer.produce(target, key=key, value=value, on_delivery=on_delivery)
        producer.poll(0)

    unsent = producer.flush(30)
    return len(failed) + unsent, time.monotonic() - start


def main():
    parser = argparse.ArgumentParser(description="Envoie des commandes de test dans orders.events")
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--rate", type=float, default=10, help="commandes par seconde, 0 = sans limite")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--duplicates", type=float, default=0.0, help="part des événements renvoyés")
    parser.add_argument("--late", type=float, default=0.0, help="part des événements antidatés")
    parser.add_argument("--late-minutes", type=int, default=15)
    parser.add_argument("--invalid", type=float, default=0.0, help="part de messages cassés envoyés en plus")
    parser.add_argument("--replays", type=float, default=0.0,
                        help="part des confirmations republiées avec un nouvel event_id")
    parser.add_argument("--topic", help="topic imposé à tous les messages, pour les preuves")
    parser.add_argument("--payments", action="store_true", help="publie aussi les paiements dans payments.events")
    parser.add_argument("--incoherent", type=float, default=0.0,
                        help="part des commandes avec une incohérence métier (événements valides)")
    parser.add_argument("--payment-replays", type=float, default=0.0,
                        help="part des paiements republiés avec un nouvel event_id")
    parser.add_argument("--failure-burst", type=lambda v: tuple(int(x) for x in v.split(":")),
                        help="DEBUT:NOMBRE, commandes forcées au-dessus de 200 €, donc refusées")
    parser.add_argument("--oracle", help="fichier JSON où écrire les compteurs et les incohérences, pour les preuves")
    args = parser.parse_args()

    events, stats = order_events(
        args.count, args.rate, args.seed, args.duplicates, args.late, args.late_minutes, invalid=args.invalid,
        replays=args.replays, payments=args.payments, incoherent=args.incoherent, payment_replays=args.payment_replays,
        failure_burst=args.failure_burst,
    )
    errors, elapsed = send(events, os.environ.get("KAFKA_BOOTSTRAP", "localhost:9094"), args.rate, args.topic)

    print(f"Commandes uniques : {stats['orders']}")
    print(f"Commandes confirmées : {stats['confirmed']}")
    print(f"Commandes refusées : {stats['failed']}")
    print(f"Chiffre d'affaires confirmé (centimes) : {stats['revenue_cents']}")
    print(f"Doublons : {stats['duplicates']}")
    print(f"Confirmations republiées : {stats['replays']}")
    print(f"En retard de {args.late_minutes} min : {stats['late']}")
    print(f"Invalides : {sum(stats['invalid'].values())} {stats['invalid']}")
    if args.payments:
        print(f"Paiements refusés : {stats['payments_failed']}, republiés : {stats['payment_replays']}")
    if args.failure_burst:
        print(f"Commandes de la rafale de refus : {stats['burst']}")
    if args.incoherent:
        print(f"Incohérences : { {kind: len(ids) for kind, ids in stats['incoherent'].items()} }")
    if args.oracle:
        with open(args.oracle, "w", encoding="utf-8") as f:
            json.dump(stats, f)
    print(f"Messages envoyés : {len(events)}")
    print(f"Erreurs d'envoi : {errors}")
    print(f"Durée : {elapsed:.2f} s, débit : {len(events) / elapsed:.0f} msg/s")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
