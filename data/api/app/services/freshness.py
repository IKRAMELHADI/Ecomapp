from datetime import timezone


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
