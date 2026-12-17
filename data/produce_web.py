import argparse
import json
import os
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone

from events import iso_utc, make_event
from produce_orders import PRICES, send

# Énoncé : panier abandonné, fenêtre de session de 30 min. Un clic n'a pas de panier : seuls ces deux types font une
# session, et un écart de plus de 30 min entre deux d'entre eux en ouvre une nouvelle.
CART_TYPES = ("cart_updated", "checkout_started")
GAP_MINUTES = 30
WATERMARK_MINUTES = 10
# Entre deux événements d'une même session, en minutes simulées : toujours sous l'écart de session.
STEP_MINUTES = (1, 12)
NO_CART = 0.15
# Part des sessions reprises après une pause de plus de 30 min : deux sessions pour un même session_id.
RESUMED = 0.1


def session_uuid(rng):
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


def minute(moment):
    return moment.strftime("%Y-%m-%dT%H:%MZ")


def rate_pct(part, whole):
    # Arrondi au dixième, moitié vers le haut, en entiers : comme l'API.
    return (2 * part * 1000 + whole) // (2 * whole) / 10 if whole else None


def web_events(count, rate=0, seed=0, abandon=0.3, duplicates=0.0, late=0, speed=1.0, now=None):
    rng = random.Random(seed)
    now = now or datetime.now(timezone.utc)
    gap = timedelta(minutes=GAP_MINUTES)
    step = lambda: timedelta(minutes=rng.uniform(*STEP_MINUTES))
    timeline, sessions = [], []
    stats = {"sessions_started": count, "no_cart": 0, "resumed": 0, "clicks": 0, "duplicates": 0}

    for n in range(count):
        # Temps accéléré : la session n démarre n / rate secondes réelles après le début, soit speed fois plus en
        # temps simulé. L'écart de 30 min reste celui de l'énoncé, en temps simulé. Au-delà de 1, seulement vers des
        # checkpoints isolés (preuves) : le temps simulé part dans le futur, le watermark du job réel avec lui, et les
        # vrais événements seraient ensuite écartés comme retards.
        t = now + timedelta(seconds=(n + rng.random()) / rate * speed if rate else n * 60)
        sid = session_uuid(rng)
        customer = rng.randint(1, 500) if rng.random() < 0.5 else None
        for _ in range(rng.randint(1, 3)):
            timeline.append(make_event("product_clicked", sid, {"session_id": sid, "product_id": rng.choice(sorted(PRICES))},
                                       event_time=t))
            stats["clicks"] += 1
            t += step()
        if rng.random() < NO_CART:
            stats["no_cart"] += 1
            continue
        items, total = 0, 0
        parts = 2 if rng.random() < RESUMED else 1
        stats["resumed"] += parts == 2
        for part in range(parts):
            if part:
                t += gap + timedelta(minutes=rng.uniform(1, 20))
            session = {"session_id": sid, "start": t, "updates": 0, "checked_out": False, "customer_id": customer}
            for _ in range(rng.randint(1, 3)):
                quantity, pid = rng.randint(1, 2), rng.choice(sorted(PRICES))
                items, total = items + quantity, total + quantity * PRICES[pid]
                timeline.append(make_event("cart_updated", sid, {"session_id": sid, "customer_id": customer,
                                                                 "items_count": items, "cart_total_cents": total},
                                           event_time=t))
                session.update(updates=session["updates"] + 1, last=t)
                t += step()
            if rng.random() >= abandon:
                timeline.append(make_event("checkout_started", sid, {"session_id": sid, "customer_id": customer,
                                                                     "items_count": items, "cart_total_cents": total},
                                           event_time=t))
                session.update(checked_out=True, last=t)
                t += step()
            session.update(items_count=items, cart_total_cents=total)
            sessions.append(session)

    timeline.sort(key=lambda e: e["event_time"])
    t0 = now
    last_cart = max(datetime.fromisoformat(e["event_time"].replace("Z", "+00:00"))
                    for e in timeline if e["event_type"] in CART_TYPES)
    # Pousse le watermark au-delà de la fin de toutes les sessions, qui peuvent alors se clore. Sa propre session reste
    # ouverte.
    closing_at = last_cart + gap + timedelta(minutes=WATERMARK_MINUTES + 1)
    closing_sid = session_uuid(rng)
    closing = make_event("cart_updated", closing_sid, {"session_id": closing_sid, "customer_id": None, "items_count": 1,
                                                       "cart_total_cents": PRICES[1008]}, event_time=closing_at)

    events = []
    for event in timeline + [closing]:
        events.append(event)
        if duplicates and rng.random() < duplicates:
            events.append(event)
            stats["duplicates"] += 1

    # Retards envoyés après coup : une mise à jour d'une session déjà close, datée bien avant le watermark final.
    # Spark doit l'écarter et la compter, sans toucher à la session.
    old = [s for s in sessions if s["last"] < last_cart - timedelta(minutes=2 * WATERMARK_MINUTES)]
    late_events = []
    for s in rng.sample(old, min(late, len(old))):
        late_events.append(make_event("cart_updated", s["session_id"],
                                      {"session_id": s["session_id"], "customer_id": s["customer_id"],
                                       "items_count": s["items_count"] + 1, "cart_total_cents": s["cart_total_cents"] + 990},
                                      event_time=s["last"] + timedelta(minutes=1)))
    events += late_events
    at = [(datetime.fromisoformat(e["event_time"].replace("Z", "+00:00")) - t0).total_seconds() / speed
          for e in events] if rate else None
    if at:
        # Les retards partent juste après l'événement de clôture, pas à leur heure simulée.
        for n in range(len(events) - len(late_events), len(events)):
            at[n] = at[len(events) - len(late_events) - 1]

    # Instant où chaque session peut se clore : le premier événement de panier, dans l'ordre d'envoi, qui porte le
    # watermark au-delà de sa fin.
    carts = [(datetime.fromisoformat(e["event_time"].replace("Z", "+00:00")), e["event_id"])
             for e in timeline + [closing] if e["event_type"] in CART_TYPES]
    closed, by_day = [], {}
    for s in sessions:
        end = s["last"] + gap
        closer = next(event_id for t, event_id in carts if t - timedelta(minutes=WATERMARK_MINUTES) > end)
        abandoned = not s["checked_out"]
        closed.append({"alert_id": f"panier_abandonne:{s['session_id']}:{minute(s['start'])}",
                       "session_id": s["session_id"], "start": iso_utc(s["start"]), "end": iso_utc(end),
                       "updates": s["updates"], "checked_out": s["checked_out"], "abandoned": abandoned,
                       "items_count": s["items_count"], "cart_total_cents": s["cart_total_cents"],
                       "customer_id": s["customer_id"], "closed_by": closer})
        day = by_day.setdefault(end.strftime("%Y-%m-%d"), {"sessions": 0, "abandoned": 0})
        day["sessions"] += 1
        day["abandoned"] += abandoned
    for day in by_day.values():
        day["rate_pct"] = rate_pct(day["abandoned"], day["sessions"])
    stats.update(sessions=len(closed), abandoned=sum(s["abandoned"] for s in closed), by_day=by_day,
                 late=[e["event_id"] for e in late_events], closing_event=closing["event_id"],
                 alerts={s["alert_id"]: s["cart_total_cents"] for s in closed if s["abandoned"]})
    return events, at, closed, stats


def main():
    parser = argparse.ArgumentParser(description="Envoie des sessions de navigation de test dans web.events")
    parser.add_argument("--count", type=int, default=100, help="sessions")
    parser.add_argument("--rate", type=float, default=1, help="sessions par seconde réelle, 0 = sans limite")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--abandon", type=float, default=0.3, help="part des paniers abandonnés")
    parser.add_argument("--speed", type=float, default=1,
                        help="secondes simulées par seconde réelle ; plus de 1 seulement vers un checkpoint isolé")
    parser.add_argument("--duplicates", type=float, default=0.0, help="part des événements renvoyés")
    parser.add_argument("--late", type=int, default=0, help="mises à jour de sessions closes, envoyées après coup")
    parser.add_argument("--topic", help="topic imposé à tous les messages, pour les preuves")
    parser.add_argument("--oracle", help="fichier JSON où écrire les sessions attendues, pour les preuves")
    args = parser.parse_args()

    events, at, closed, stats = web_events(args.count, args.rate, args.seed, args.abandon, args.duplicates, args.late,
                                           args.speed)
    errors, elapsed = send(events, os.environ.get("KAFKA_BOOTSTRAP", "localhost:9094"), args.rate, args.topic,
                           paced=(), at=at)
    print(f"Sessions démarrées : {stats['sessions_started']}, sans panier : {stats['no_cart']}, "
          f"reprises après plus de {GAP_MINUTES} min : {stats['resumed']}")
    print(f"Sessions avec panier attendues : {stats['sessions']}, dont abandonnées : {stats['abandoned']}")
    print(f"Doublons : {stats['duplicates']}, retards : {len(stats['late'])}")
    print(f"Messages envoyés : {len(events)}, erreurs d'envoi : {errors}")
    print(f"Durée : {elapsed:.2f} s, débit : {len(events) / elapsed:.0f} msg/s")
    if args.oracle:
        with open(args.oracle, "w", encoding="utf-8") as f:
            json.dump({**stats, "closed": closed}, f, ensure_ascii=False)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
