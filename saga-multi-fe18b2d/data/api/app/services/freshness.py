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


def missing_source(table):
    return {"table": table, "version": None, "last_update": None, "age_seconds": None, "status": "indisponible"}


def update_kpi_age(now=None):
    now = now or datetime.now(timezone.utc)
    ready = 1
    try:
        last = utc(lake.last_update(config.ORDERS_TABLE))
    except (TableNotFoundError, OSError):
        # Table absente ou MinIO injoignable (delta-rs lève OSError) : le KPI ne peut pas être servi.
        last, ready = None, 0
    metrics.READY.set(ready)
    metrics.KPI_AGE.labels("orders_per_minute").set((now - last).total_seconds() if last else float("nan"))
