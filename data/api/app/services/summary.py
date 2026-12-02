from datetime import datetime, time, timedelta, timezone

from app.core import config
from app.repositories import lake


def utc(moment):
    return moment.replace(tzinfo=timezone.utc) if moment and moment.tzinfo is None else moment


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
    last = utc(last)

    return {
        "date": day,
        "orders": orders,
        "revenue_cents": revenue,
        "average_basket_cents": round(revenue / orders) if orders else None,
        "currency": config.CURRENCY,
        "orders_by_hour": [hours[h] for h in sorted(hours)],
        # Viendra du service Stock d'Ameni : null tant qu'il n'existe pas, jamais une valeur inventée.
        "stockout_rate_pct": None,
        "sources": {
            "orders": {
                "table": config.ORDERS_TABLE,
                "version": version,
                "last_update": last,
                "age_seconds": int((now - last).total_seconds()) if last else None,
                "status": "ok",
            },
            "stock": {"status": "indisponible"},
        },
    }
