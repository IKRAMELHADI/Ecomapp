from datetime import datetime, time, timedelta, timezone

import httpx

from app.clients import inventory
from app.core import config
from app.repositories import lake
from app.services.freshness import table_source, utc


def stockout(day, now):
    if day != now.date():
        # Stock ne donne que l'état présent : l'appliquer à un autre jour donnerait un chiffre faux.
        return None, {"status": "autre_jour", "read_at": None, "products": None, "out_of_stock": None}
    try:
        available = {}
        for line in inventory.stock_lines():
            available[line["product_id"]] = available.get(line["product_id"], 0) + line["available_quantity"]
    except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError):
        # Service arrêté, lent ou réponse hors contrat : le résumé reste servi, sans taux.
        return None, {"status": "indisponible", "read_at": None, "products": None, "out_of_stock": None}
    # Un produit est en rupture quand aucun entrepôt n'en a de disponible : le stock déjà réservé ne compte pas.
    out = sum(1 for qty in available.values() if qty <= 0)
    rate = round(100 * out / len(available), 1) if available else None
    return rate, {"status": "ok", "read_at": now, "products": len(available), "out_of_stock": out}


def build(day, now=None):
    now = now or datetime.now(timezone.utc)
    start = datetime.combine(day, time(), timezone.utc)
    rows, last, version = lake.minute_windows(config.ORDERS_TABLE, start, start + timedelta(days=1))

    hours = {}
    for r in rows:
        hour = utc(r["window_start"]).replace(minute=0, second=0, microsecond=0)
        point = hours.setdefault(hour, {"hour": hour, "orders": 0, "revenue_cents": 0})
        point["orders"] += r["orders"]
        point["revenue_cents"] += r["revenue_cents"]
    orders = sum(p["orders"] for p in hours.values())
    revenue = sum(p["revenue_cents"] for p in hours.values())
    rate, stock = stockout(day, now)

    return {
        "date": day,
        "orders": orders,
        "revenue_cents": revenue,
        "average_basket_cents": round(revenue / orders) if orders else None,
        "currency": config.CURRENCY,
        "orders_by_hour": [hours[h] for h in sorted(hours)],
        "stockout_rate_pct": rate,
        "sources": {
            "orders": table_source(config.ORDERS_TABLE, version, last, now),
            "stock": stock,
        },
    }
