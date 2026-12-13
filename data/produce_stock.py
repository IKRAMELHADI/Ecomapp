import argparse
import json
import os
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone

from events import iso_utc, make_event
from produce_orders import PRICES, send

WAREHOUSES = (1, 2)
# Un mouvement de stock commence par l'un de ces événements : ce sont eux qui rythment le débit.
OPERATIONS = ("stock_reserved", "stock_adjusted")
# Part des ventes qui vident la ligne d'un coup : la rupture arrive alors sans alerte préalable possible.
BULK = 0.03
CANCELLED = 0.1
RESTOCK = 0.3

WAREHOUSE_CAPACITIES = {1: 1000, 2: 1500, 3: 800, 4: 1200, 5: 2000}
# En part de la capacité. Les livraisons l'emportent sur les expéditions : les entrepôts se remplissent pas à pas.
DELIVERY = (0.005, 0.03)
SHIPMENT = (0.003, 0.015)
DELIVERY_SHARE = 0.6
# Part des livraisons qui remplissent l'entrepôt d'un coup : la saturation arrive alors sans alerte préalable possible.
SUDDEN = 0.005
# Un entrepôt plein se vide d'un camion, jusqu'à cette part de sa capacité.
CLEARANCE = (0.4, 0.6)


def minute(moment):
    return moment.replace(second=0, microsecond=0)


def iso_minute(moment):
    return minute(moment).strftime("%Y-%m-%dT%H:%MZ")


def stock_events(count, rate=0, seed=0, threshold=5, duplicates=0.0, late=0.0, late_minutes=15, now=None):
    rng = random.Random(seed)
    now = now or datetime.now(timezone.utc)
    first_order = int(now.timestamp() * 1_000_000)
    lines = {(p, w): {"quantity": rng.randint(10, 30), "reserved": 0} for p in sorted(PRICES) for w in WAREHOUSES}
    events, lows, ruptures = [], {}, []
    # Par ligne : instant du passage sous le seuil (depuis la dernière remontée au-dessus), et ligne à zéro.
    low_since, at_zero = {}, set()
    stats = {"operations": count, "sales": 0, "cancelled": 0, "restocks": 0, "duplicates": 0, "late": 0}

    def emit(kind, line, payload, event_time, correlation=None, backdated=False):
        state = lines[line]
        available = state["quantity"] - state["reserved"]
        event = make_event(kind, f"{line[0]}-{line[1]}",
                           {"product_id": line[0], "warehouse_id": line[1], **payload, "available_quantity": available},
                           correlation_id=correlation, event_time=event_time)
        events.append(event)
        # Même event_id : c'est à Spark de dédupliquer.
        if duplicates and rng.random() < duplicates:
            events.append(event)
            stats["duplicates"] += 1
        # L'oracle suit Spark : un événement antidaté au-delà du watermark est écarté.
        if not backdated:
            at = minute(event_time)
            lows[(line, at)] = min(lows.get((line, at), available), available)
            if available > threshold:
                low_since.pop(line, None)
            else:
                since = low_since.setdefault(line, event_time)
                # Avance possible : temps entre le passage sous le seuil et la rupture. Nulle pour une ligne vidée d'un coup.
                if available == 0 and line not in at_zero:
                    ruptures.append({"line": line, "at": event_time, "low_since": since})
            if available > 0:
                at_zero.discard(line)
            else:
                at_zero.add(line)
        return event

    for n in range(count):
        event_time = now + timedelta(seconds=n / rate if rate else 0)
        backdated = bool(late) and rng.random() < late
        if backdated:
            event_time -= timedelta(minutes=late_minutes)
            stats["late"] += 1
        line = rng.choice(sorted(lines))
        state = lines[line]
        available = state["quantity"] - state["reserved"]

        if available == 0 or (available <= threshold and rng.random() < RESTOCK):
            state["quantity"] += rng.randint(10, 25)
            # quantity : nouvelle quantité physique totale, comme le PUT /v1/inventory d'Inventory.
            emit("stock_adjusted", line, {"quantity": state["quantity"]}, event_time, backdated=backdated)
            stats["restocks"] += 1
            continue

        k = available if rng.random() < BULK else rng.randint(1, min(3, available))
        reservation = {"reservation_id": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
                       "order_id": first_order + n, "quantity": k}
        state["reserved"] += k
        reserved = emit("stock_reserved", line, reservation, event_time, backdated=backdated)
        state["reserved"] -= k
        if rng.random() < CANCELLED:
            emit("stock_released", line, reservation, event_time, reserved["correlation_id"], backdated)
            stats["cancelled"] += 1
        else:
            state["quantity"] -= k
            emit("stock_confirmed", line, reservation, event_time, reserved["correlation_id"], backdated)
            stats["sales"] += 1

    stats["alerts"] = {f"{p}:{w}:{iso_minute(m)}": low for ((p, w), m), low in sorted(lows.items()) if low <= threshold}
    stats["ruptures"] = [{"product_id": r["line"][0], "warehouse_id": r["line"][1], "at": iso_utc(r["at"]),
                          "low_since": iso_utc(r["low_since"]),
                          "lead_seconds": (r["at"] - r["low_since"]).total_seconds()} for r in ruptures]
    return events, stats


def fill_pct(stock, capacity):
    # Arrondi au-dessus, en entiers : arrondi > seuil exactement quand le taux réel dépasse le seuil.
    return (stock * 100 + capacity - 1) // capacity


def warehouse_events(count, rate=0, seed=0, threshold_pct=90, duplicates=0.0, late=0.0, late_minutes=15, now=None):
    rng = random.Random(seed)
    now = now or datetime.now(timezone.utc)
    stocks = {w: int(c * rng.uniform(0.5, 0.7)) for w, c in WAREHOUSE_CAPACITIES.items()}
    events, peaks, fills, saturations = [], {}, {}, []
    # Par entrepôt : instant du passage au-dessus du seuil (depuis le dernier retour en dessous), et entrepôt plein.
    high_since, full = {}, set()
    stats = {"operations": count, "deliveries": 0, "shipments": 0, "sudden": 0, "clearances": 0, "duplicates": 0,
             "late": 0}

    for n in range(count):
        event_time = now + timedelta(seconds=n / rate if rate else 0)
        backdated = bool(late) and rng.random() < late
        if backdated:
            event_time -= timedelta(minutes=late_minutes)
            stats["late"] += 1
        w = rng.choice(sorted(stocks))
        capacity, stock = WAREHOUSE_CAPACITIES[w], stocks[w]

        if stock == capacity:
            stocks[w] = int(capacity * rng.uniform(*CLEARANCE))
            stats["clearances"] += 1
        elif fill_pct(stock, capacity) <= threshold_pct and rng.random() < SUDDEN:
            stocks[w] = capacity
            stats["sudden"] += 1
        elif rng.random() < DELIVERY_SHARE:
            # Inventory refuse un stock au-delà de la capacité : la livraison s'arrête au plein.
            stocks[w] = min(capacity, stock + max(1, int(capacity * rng.uniform(*DELIVERY))))
            stats["deliveries"] += 1
        else:
            stocks[w] = max(0, stock - max(1, int(capacity * rng.uniform(*SHIPMENT))))
            stats["shipments"] += 1

        stock = stocks[w]
        event = make_event("warehouse_stock_updated", w,
                           {"warehouse_id": w, "stock_quantity": stock, "capacity_units": capacity},
                           event_time=event_time)
        events.append(event)
        if duplicates and rng.random() < duplicates:
            events.append(event)
            stats["duplicates"] += 1
        # Comme pour le stock, un événement antidaté au-delà du watermark est écarté par Spark, donc par l'oracle.
        if backdated:
            continue
        pct = fill_pct(stock, capacity)
        at = minute(event_time)
        peaks[(w, at)] = max(peaks.get((w, at), pct), pct)
        fills[w] = {"stock_quantity": stock, "capacity_units": capacity, "at": iso_utc(event_time)}
        if pct <= threshold_pct:
            high_since.pop(w, None)
        else:
            since = high_since.setdefault(w, event_time)
            # Avance possible : temps entre le passage au-dessus du seuil et le plein. Nulle si l'entrepôt est rempli
            # d'un coup.
            if stock == capacity and w not in full:
                saturations.append({"warehouse_id": w, "at": iso_utc(event_time), "high_since": iso_utc(since),
                                    "lead_seconds": (event_time - since).total_seconds()})
        if stock == capacity:
            full.add(w)
        else:
            full.discard(w)

    stats["alerts"] = {f"{w}:{iso_minute(m)}": pct for (w, m), pct in sorted(peaks.items()) if pct > threshold_pct}
    stats["fills"] = {str(w): fill for w, fill in sorted(fills.items())}
    stats["saturations"] = saturations
    return events, stats


def main():
    parser = argparse.ArgumentParser(description="Envoie des mouvements de stock de test dans inventory.events, ou "
                                                 "l'état des entrepôts dans logistics.events")
    parser.add_argument("--count", type=int, default=500)
    parser.add_argument("--rate", type=float, default=10, help="mouvements par seconde, 0 = sans limite")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--threshold", type=int, default=int(os.environ.get("LOW_STOCK_THRESHOLD", "5")))
    parser.add_argument("--warehouses", action="store_true", help="remplissage des entrepôts au lieu des lignes")
    parser.add_argument("--fill-threshold", type=int,
                        default=int(os.environ.get("WAREHOUSE_FILL_THRESHOLD_PCT", "90")), help="en %%")
    parser.add_argument("--duplicates", type=float, default=0.0, help="part des événements renvoyés")
    parser.add_argument("--late", type=float, default=0.0, help="part des mouvements antidatés")
    parser.add_argument("--late-minutes", type=int, default=15)
    parser.add_argument("--topic", help="topic imposé à tous les messages, pour les preuves")
    args = parser.parse_args()
    bootstrap = os.environ.get("KAFKA_BOOTSTRAP", "localhost:9094")

    if args.warehouses:
        events, stats = warehouse_events(args.count, args.rate, args.seed, args.fill_threshold, args.duplicates,
                                         args.late, args.late_minutes)
        errors, elapsed = send(events, bootstrap, args.rate, args.topic, paced=("warehouse_stock_updated",))
        critical = sum(1 for pct in stats["alerts"].values() if pct >= 100)
        sudden = sum(1 for s in stats["saturations"] if s["lead_seconds"] == 0)
        print(f"Opérations : {stats['operations']} (livraisons {stats['deliveries']}, expéditions "
              f"{stats['shipments']}, remplissages d'un coup {stats['sudden']}, vidages {stats['clearances']})")
        print(f"Alertes attendues (au-dessus de {args.fill_threshold} %) : {len(stats['alerts'])}, "
              f"dont {critical} critiques")
        print(f"Saturations : {len(stats['saturations'])}, dont {sudden} sans passage préalable au-dessus du seuil")
        print(f"Doublons : {stats['duplicates']}, antidatés de {args.late_minutes} min : {stats['late']}")
        print(f"Messages envoyés : {len(events)}, erreurs d'envoi : {errors}")
        print(f"Durée : {elapsed:.2f} s, débit : {len(events) / elapsed:.0f} msg/s")
        print(json.dumps({"threshold_pct": args.fill_threshold, **stats}))
        return 1 if errors else 0

    events, stats = stock_events(args.count, args.rate, args.seed, args.threshold, args.duplicates, args.late,
                                 args.late_minutes)
    errors, elapsed = send(events, bootstrap, args.rate, args.topic, paced=OPERATIONS)

    critical = sum(1 for low in stats["alerts"].values() if low == 0)
    sudden = sum(1 for r in stats["ruptures"] if r["lead_seconds"] == 0)
    print(f"Mouvements : {stats['operations']} (ventes {stats['sales']}, annulations {stats['cancelled']}, "
          f"réapprovisionnements {stats['restocks']})")
    print(f"Alertes attendues (seuil {args.threshold}) : {len(stats['alerts'])}, dont {critical} critiques")
    print(f"Ruptures : {len(stats['ruptures'])}, dont {sudden} sans passage préalable sous le seuil")
    print(f"Doublons : {stats['duplicates']}, antidatés de {args.late_minutes} min : {stats['late']}")
    print(f"Messages envoyés : {len(events)}, erreurs d'envoi : {errors}")
    print(f"Durée : {elapsed:.2f} s, débit : {len(events) / elapsed:.0f} msg/s")
    print(json.dumps({"threshold": args.threshold, **stats}))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
