from datetime import datetime, timedelta, timezone

from deltalake.exceptions import TableNotFoundError

from app.core import config
from app.repositories import lake
from app.services.freshness import table_source, utc

TIMES = ("window_start", "window_end", "detected_at", "updated_at")


def optional(table, read, since, limit, now):
    try:
        rows, last, version = read(table, since, limit)
        return rows, table_source(table, version, last, now)
    except TableNotFoundError:
        # Les alertes de pic restent servies tant qu'une requête de Spark n'a pas créé sa table.
        return [], {"table": table, "version": None, "last_update": None, "age_seconds": None, "status": "indisponible"}


def build(since=None, limit=50, now=None):
    now = now or datetime.now(timezone.utc)
    since = utc(since) if since else now - timedelta(hours=24)
    rows, last, version = lake.recent_alerts(config.ALERTS_TABLE, since, limit)
    peaks = [{**r, "product_id": None, "warehouse_id": None} for r in rows]
    stock, stock_source = optional(config.ALERTS_STOCK_TABLE, lake.stock_alerts, since, limit, now)
    full, full_source = optional(config.WAREHOUSE_TABLE, lake.warehouse_alerts, since, limit, now)
    fills = [{"alert_id": r["alert_id"], "type": "saturation_proche", "severity": r["severity"], "product_id": None,
              "warehouse_id": r["warehouse_id"], "window_start": r["window_start"], "window_end": r["window_end"],
              "value": r["peak_fill_pct"], "threshold": r["threshold"], "message": r["message"],
              "detected_at": r["detected_at"], "updated_at": r["updated_at"]} for r in full]
    alerts = [{**r, **{c: utc(r[c]) for c in TIMES}} for r in peaks + stock + fills]
    return {
        "since": since,
        "alerts": sorted(alerts, key=lambda a: (a["window_start"], a["alert_id"]), reverse=True)[:limit],
        "sources": {"pics": table_source(config.ALERTS_TABLE, version, last, now), "stock": stock_source,
                    "entrepots": full_source},
    }
