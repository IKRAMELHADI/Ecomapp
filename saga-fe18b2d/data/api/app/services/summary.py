from datetime import datetime, time, timedelta, timezone

import httpx
from deltalake.exceptions import TableNotFoundError

from app.clients import inventory
from app.core import config
from app.repositories import lake
from app.services.freshness import missing_source, table_source, utc

# Avec le catalogue Olist chargé dans Stock, la liste complète pourrait compter des milliers de lignes.
LOW_STOCK_SHOWN = 20


def stockout(day, now):
    if day != now.date():
        # Stock ne donne que l'état présent : l'appliquer à un autre jour donnerait un chiffre faux.
        return None, None, {"status": "autre_jour", "read_at": None, "products": None, "out_of_stock": None,
                            "low_stock_lines": None}
    try:
        available, low = {}, []
        for line in inventory.stock_lines():
            available[line["product_id"]] = available.get(line["product_id"], 0) + line["available_quantity"]
            # Par ligne et non par produit, comme l'alerte : une ligne vide dans un entrepôt y figure même si un autre
            # entrepôt a du stock (le taux de rupture, lui, ne la compte pas).
            if line["available_quantity"] <= config.LOW_STOCK_THRESHOLD:
                low.append({k: line[k] for k in ("product_id", "warehouse_id", "available_quantity")})
    except (httpx.HTTPError, TimeoutError, inventory.Paused, ValueError, KeyError, TypeError):
        # Service arrêté, lent, en pause après un échec ou réponse hors contrat : le résumé reste servi, sans taux.
        return None, None, {"status": "indisponible", "read_at": None, "products": None, "out_of_stock": None,
                            "low_stock_lines": None}
    # Un produit est en rupture quand aucun entrepôt n'en a de disponible : le stock déjà réservé ne compte pas.
    out = sum(1 for qty in available.values() if qty <= 0)
    rate = round(100 * out / len(available), 1) if available else None
    low.sort(key=lambda l: (l["available_quantity"], l["product_id"], l["warehouse_id"]))
    return rate, low[:LOW_STOCK_SHOWN], {"status": "ok", "read_at": now, "products": len(available),
                                         "out_of_stock": out, "low_stock_lines": len(low)}


def rate_pct(part, whole):
    # Arrondi au dixième, moitié vers le haut, en entiers : 1 abandon sur 16 donne 6,3 et non 6,2.
    return (2 * part * 1000 + whole) // (2 * whole) / 10 if whole else None


def carts(start, now):
    try:
        sessions, abandoned, last, version = lake.closed_sessions(config.CART_SESSIONS_TABLE, start,
                                                                  start + timedelta(days=1))
    except TableNotFoundError:
        # Le résumé reste servi tant que la requête des paniers n'a pas créé sa table.
        return None, None, missing_source(config.CART_SESSIONS_TABLE)
    return abandoned, rate_pct(abandoned, sessions), table_source(config.CART_SESSIONS_TABLE, version, last, now)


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
    rate, low, stock = stockout(day, now)
    abandoned, abandon_rate, carts_source = carts(start, now)

    return {
        "date": day,
        "orders": orders,
        "revenue_cents": revenue,
        "average_basket_cents": round(revenue / orders) if orders else None,
        "currency": config.CURRENCY,
        "orders_by_hour": [hours[h] for h in sorted(hours)],
        "stockout_rate_pct": rate,
        "low_stock": low,
        "abandoned_carts": abandoned,
        "cart_abandonment_rate_pct": abandon_rate,
        "sources": {
            "orders": table_source(config.ORDERS_TABLE, version, last, now),
            "stock": stock,
            "paniers": carts_source,
        },
    }
