from datetime import datetime, timezone

from deltalake.exceptions import TableNotFoundError

from app.core import config, metrics
from app.repositories import lake


def utc(moment):
    return moment.replace(tzinfo=timezone.utc) if moment and moment.tzinfo is None else moment


def table_source(table, version, last, now):
    last = utc(last)
    return {
        "table": table,
        "version": version,
        "last_update": last,
        "age_seconds": int((now - last).total_seconds()) if last else None,
        "status": "ok",
    }


def update_kpi_age(now=None):
    now = now or datetime.now(timezone.utc)
    try:
        last = utc(lake.last_update(config.ORDERS_TABLE))
    except TableNotFoundError:
        last = None
    metrics.KPI_AGE.labels("orders_per_minute").set((now - last).total_seconds() if last else float("nan"))
