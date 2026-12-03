from datetime import datetime, timedelta, timezone

from app.core import config
from app.repositories import lake
from app.services.freshness import table_source, utc

TIMES = ("window_start", "window_end", "detected_at", "updated_at")


def build(since=None, limit=50, now=None):
    now = now or datetime.now(timezone.utc)
    since = utc(since) if since else now - timedelta(hours=24)
    rows, last, version = lake.recent_alerts(config.ALERTS_TABLE, since, limit)
    return {
        "since": since,
        "alerts": [{**r, **{c: utc(r[c]) for c in TIMES}} for r in rows],
        "source": table_source(config.ALERTS_TABLE, version, last, now),
    }
