from datetime import datetime, timedelta, timezone

from deltalake.exceptions import TableNotFoundError

from app.core import config
from app.repositories import lake
from app.services.freshness import table_source, utc

TIMES = ("window_start", "window_end", "detected_at", "updated_at")


def build(since=None, limit=50, now=None):
    now = now or datetime.now(timezone.utc)
    since = utc(since) if since else now - timedelta(hours=24)
    rows, last, version = lake.recent_alerts(config.ALERTS_TABLE, since, limit)
    peaks = [{**r, "product_id": None, "warehouse_id": None} for r in rows]
    try:
        stock, stock_last, stock_version = lake.stock_alerts(config.ALERTS_STOCK_TABLE, since, limit)
        stock_source = table_source(config.ALERTS_STOCK_TABLE, stock_version, stock_last, now)
    except TableNotFoundError:
        # Les alertes de pic restent servies tant que la requête de stock n'a pas créé sa table.
        stock = []
        stock_source = {"table": config.ALERTS_STOCK_TABLE, "version": None, "last_update": None, "age_seconds": None,
                        "status": "indisponible"}
    alerts = [{**r, **{c: utc(r[c]) for c in TIMES}} for r in peaks + stock]
    return {
        "since": since,
        "alerts": sorted(alerts, key=lambda a: (a["window_start"], a["alert_id"]), reverse=True)[:limit],
        "sources": {"pics": table_source(config.ALERTS_TABLE, version, last, now), "stock": stock_source},
    }
