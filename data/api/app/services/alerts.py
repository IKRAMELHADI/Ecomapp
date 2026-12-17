from datetime import datetime, timedelta, timezone

from deltalake.exceptions import TableNotFoundError

from app.core import config
from app.repositories import lake
from app.services.freshness import missing_source, table_source, utc

TIMES = ("window_start", "window_end", "detected_at", "updated_at")
COMMON = ("alert_id", "severity", "window_start", "window_end", "threshold", "message", "detected_at", "updated_at")


def optional(table, read, since, limit, now):
    try:
        rows, last, version = read(table, since, limit)
        return rows, table_source(table, version, last, now)
    except TableNotFoundError:
        # Les alertes de pic restent servies tant qu'une requête de Spark n'a pas créé sa table.
        return [], missing_source(table)


def as_alert(row, kind, value, warehouse_id=None):
    return {**{c: row[c] for c in COMMON}, "type": kind, "value": row[value], "product_id": None,
            "warehouse_id": warehouse_id}


def build(since=None, limit=50, now=None):
    now = now or datetime.now(timezone.utc)
    since = utc(since) if since else now - timedelta(hours=24)
    rows, last, version = lake.recent_alerts(config.ALERTS_TABLE, since, limit)
    peaks = [{**r, "product_id": None, "warehouse_id": None} for r in rows]
    stock, stock_source = optional(config.ALERTS_STOCK_TABLE, lake.stock_alerts, since, limit, now)
    full, full_source = optional(config.WAREHOUSE_TABLE, lake.warehouse_alerts, since, limit, now)
    fills = [as_alert(r, "saturation_proche", "peak_fill_pct", r["warehouse_id"]) for r in full]
    failed, failed_source = optional(config.PAYMENT_FAILURES_TABLE, lake.payment_failures, since, limit, now)
    refusals = [as_alert(r, "echec_paiement", "value") for r in failed]
    bursts, bursts_source = optional(config.PAYMENT_PEAKS_TABLE, lake.payment_peaks, since, limit, now)
    refusal_peaks = [as_alert(r, "pic_echecs_paiement", "failures") for r in bursts]
    carts, carts_source = optional(config.CART_SESSIONS_TABLE, lake.cart_alerts, since, limit, now)
    # Un panier abandonné n'a pas de seuil ; sa fenêtre est la session.
    abandoned = [as_alert({**r, "threshold": None}, "panier_abandonne", "cart_total_cents") for r in carts]
    merged = peaks + stock + fills + refusals + refusal_peaks + abandoned
    alerts = [{**r, **{c: utc(r[c]) for c in TIMES}} for r in merged]
    return {
        "since": since,
        "alerts": sorted(alerts, key=lambda a: (a["window_start"], a["alert_id"]), reverse=True)[:limit],
        "sources": {"pics": table_source(config.ALERTS_TABLE, version, last, now), "stock": stock_source,
                    "entrepots": full_source, "paiements": failed_source, "pics_paiement": bursts_source,
                    "paniers": carts_source},
    }
