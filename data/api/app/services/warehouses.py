from datetime import datetime, timezone

from app.core import config
from app.repositories import lake
from app.services.freshness import table_source, utc


def fill_rate(stock, capacity):
    # Arrondi au dixième supérieur, en entiers, comme le pourcent de Spark : affiché au-dessus du seuil exactement quand
    # le taux réel le dépasse, sans « 90,0 % » en saturation proche.
    return -(-stock * 1000 // capacity) / 10


def build(now=None):
    now = now or datetime.now(timezone.utc)
    states, last, version = lake.warehouse_states(config.WAREHOUSE_TABLE)
    threshold = config.FILL_THRESHOLD_PCT
    warehouses = []
    for s in sorted(states, key=lambda s: s["warehouse_id"]):
        rate = fill_rate(s["stock_quantity"], s["capacity_units"])
        warehouses.append({
            "warehouse_id": s["warehouse_id"],
            "stock_quantity": s["stock_quantity"],
            "capacity_units": s["capacity_units"],
            "fill_rate_pct": rate,
            "status": "saturation_proche" if rate > threshold else "normal",
            "last_event_at": utc(s["last_event_at"]),
        })
    return {"threshold_pct": threshold, "warehouses": warehouses,
            "source": table_source(config.WAREHOUSE_TABLE, version, last, now)}
