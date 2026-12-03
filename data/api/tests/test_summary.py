from datetime import date, datetime, timedelta, timezone

import pyarrow as pa
import pytest
from deltalake import write_deltalake

from app.core import config
from app.repositories import lake
from app.services import summary

TS = pa.timestamp("us", tz="UTC")
SCHEMA = pa.schema([("window_start", TS), ("window_end", TS), ("orders", pa.int64()), ("revenue_cents", pa.int64()),
                    ("updated_at", TS)])
NOW = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)


def at(hour, minute, day=2, second=0):
    return datetime(2026, 12, day, hour, minute, second, tzinfo=timezone.utc)


def write(path, windows, mode="overwrite"):
    rows = [{"window_start": s, "window_end": s + timedelta(minutes=1), "orders": n, "revenue_cents": c, "updated_at": u}
            for s, n, c, u in windows]
    write_deltalake(path, pa.Table.from_pylist(rows, schema=SCHEMA), mode=mode)


@pytest.fixture
def table(tmp_path, monkeypatch):
    path = str(tmp_path / "orders_per_minute")
    monkeypatch.setattr(config, "ORDERS_TABLE", path)
    return path


def test_day_figures_and_hours(table):
    write(table, [
        (at(23, 59, day=1), 5, 50_000, at(0, 1)),
        (at(8, 0), 2, 9_980, at(8, 1)),
        (at(8, 59), 1, 4_990, at(9, 0)),
        (at(9, 30), 3, 15_000, at(9, 59, second=30)),
        (at(0, 0, day=3), 7, 70_000, at(0, 1, day=3)),
    ])

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert (s["orders"], s["revenue_cents"], s["average_basket_cents"]) == (6, 29_970, 4_995)
    assert s["orders_by_hour"] == [
        {"hour": at(8, 0), "orders": 3, "revenue_cents": 14_970},
        {"hour": at(9, 0), "orders": 3, "revenue_cents": 15_000},
    ]
    assert (s["currency"], s["stockout_rate_pct"], s["sources"]["stock"]) == ("EUR", None, {"status": "indisponible"})


def test_freshness_comes_from_the_whole_table(table):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1)), (at(9, 59), 1, 990, at(9, 59, second=50))])

    orders = summary.build(date(2026, 12, 1), now=NOW)["sources"]["orders"]

    assert (orders["last_update"], orders["age_seconds"], orders["version"]) == (at(9, 59, second=50), 10, 0)


def test_empty_day_has_no_basket(table):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])

    s = summary.build(date(2026, 11, 30), now=NOW)

    assert (s["orders"], s["revenue_cents"], s["average_basket_cents"], s["orders_by_hour"]) == (0, 0, None, [])


def test_new_versions_are_read_without_reopening(table):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    assert summary.build(date(2026, 12, 2), now=NOW)["orders"] == 2
    cached = lake._tables[table]

    write(table, [(at(8, 1), 4, 20_000, at(8, 2))], mode="append")
    s = summary.build(date(2026, 12, 2), now=NOW)

    assert (s["orders"], s["sources"]["orders"]["version"]) == (6, 1)
    assert lake._tables[table] is cached


def test_each_minute_counts_its_latest_value_once(table):
    write(table, [(at(8, 0), 2, 9_980, at(8, 0, second=20)), (at(8, 1), 1, 4_990, at(8, 1, second=20))])
    write(table, [(at(8, 0), 5, 24_950, at(8, 0, second=40))], mode="append")

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert (s["orders"], s["revenue_cents"]) == (6, 29_940)
    assert s["orders_by_hour"] == [{"hour": at(8, 0), "orders": 6, "revenue_cents": 29_940}]
