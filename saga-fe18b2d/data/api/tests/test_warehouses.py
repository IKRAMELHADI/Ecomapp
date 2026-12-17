from datetime import datetime, timedelta, timezone

import pyarrow as pa
import pytest
from deltalake import write_deltalake

from app.core import config
from app.services import warehouses
from tests.test_routes import client, token

TS = pa.timestamp("us", tz="UTC")
SCHEMA = pa.schema([("warehouse_id", pa.int64()), ("window_start", TS), ("window_end", TS),
                    ("peak_fill_pct", pa.int64()), ("stock_quantity", pa.int64()), ("capacity_units", pa.int64()),
                    ("last_event_at", TS), ("threshold", pa.int64()), ("alert_id", pa.string()),
                    ("severity", pa.string()), ("message", pa.string()), ("updated_at", TS)])
NOW = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
URL = "/v1/dashboard/warehouses"


def state(warehouse, minute, stock, second, written, capacity=1000, peak=None):
    start = NOW + timedelta(minutes=minute)
    peak = peak if peak is not None else -(-stock * 100 // capacity)
    alert = peak > 90
    return {"warehouse_id": warehouse, "window_start": start, "window_end": start + timedelta(minutes=1),
            "peak_fill_pct": peak, "stock_quantity": stock, "capacity_units": capacity,
            "last_event_at": start + timedelta(seconds=second), "threshold": 90,
            "alert_id": f"saturation_proche:{warehouse}:{start:%Y-%m-%dT%H:%MZ}" if alert else None,
            "severity": ("critique" if peak >= 100 else "attention") if alert else None,
            "message": f"Entrepôt {warehouse} : rempli à {peak} %, seuil 90 %" if alert else None,
            "updated_at": start + timedelta(seconds=written)}


def write(path, rows):
    write_deltalake(path, pa.Table.from_pylist(rows, schema=SCHEMA), mode="append")


@pytest.fixture
def table(tmp_path, monkeypatch):
    path = str(tmp_path / "warehouse_fill")
    monkeypatch.setattr(config, "WAREHOUSE_TABLE", path)
    return path


def test_last_state_of_each_warehouse(table):
    # Ordre des lignes volontairement mélangé : seul le dernier événement compte.
    write(table, [state(1, 2, 640, 10, 12), state(2, 0, 920, 30, 32, capacity=1000), state(1, 0, 980, 50, 52)])
    write(table, [state(1, 2, 700, 40, 42), state(1, 1, 500, 5, 7)])

    result = warehouses.build(now=NOW + timedelta(minutes=3))

    assert [(w["warehouse_id"], w["stock_quantity"], w["fill_rate_pct"], w["status"], w["last_event_at"])
            for w in result["warehouses"]] == [
        (1, 700, 70.0, "normal", NOW + timedelta(minutes=2, seconds=40)),
        (2, 920, 92.0, "saturation_proche", NOW + timedelta(seconds=30)),
    ]
    assert result["threshold_pct"] == 90
    source = result["source"]
    assert (source["table"], source["version"], source["last_update"], source["age_seconds"], source["status"]) == (
        table, 1, NOW + timedelta(minutes=2, seconds=42), 18, "ok")


def test_same_last_event_keeps_the_latest_write(table):
    write(table, [state(1, 0, 950, 10, 20)])
    write(table, [state(1, 0, 960, 10, 30)])

    [w] = warehouses.build(now=NOW)["warehouses"]

    assert w["stock_quantity"] == 960


@pytest.mark.parametrize("stock, capacity, rate, status", [
    (900, 1000, 90.0, "normal"),
    (901, 1000, 90.1, "saturation_proche"),
    # 90,05 % : arrondi au dixième supérieur, jamais affiché 90,0 % en saturation proche.
    (1801, 2000, 90.1, "saturation_proche"),
    (1000, 1000, 100.0, "saturation_proche"),
    (0, 800, 0.0, "normal"),
])
def test_status_and_rate_at_the_threshold(table, stock, capacity, rate, status):
    write(table, [state(1, 0, stock, 10, 20, capacity=capacity)])

    [w] = warehouses.build(now=NOW)["warehouses"]

    assert (w["fill_rate_pct"], w["status"], w["capacity_units"]) == (rate, status, capacity)


def test_status_follows_the_current_fill_not_the_peak_of_the_minute(table):
    write(table, [state(1, 0, 500, 50, 52, peak=100)])

    [w] = warehouses.build(now=NOW)["warehouses"]

    assert (w["fill_rate_pct"], w["status"]) == (50.0, "normal")


def test_route_returns_the_warehouses(table):
    write(table, [state(3, 0, 750, 10, 12, capacity=800)])

    response = client.get(URL, headers={"Authorization": f"Bearer {token(['logistics'])}"})

    assert response.status_code == 200
    body = response.json()
    assert body["warehouses"] == [{"warehouse_id": 3, "stock_quantity": 750, "capacity_units": 800,
                                   "fill_rate_pct": 93.8, "status": "saturation_proche",
                                   "last_event_at": "2026-12-03T10:00:10Z"}]
    assert (body["threshold_pct"], body["source"]["status"]) == (90, "ok")


@pytest.mark.parametrize("roles, status", [(None, 401), (["catalog_manager"], 403), (["service_account"], 403),
                                           (["analyst"], 200), (["logistics"], 200), (["admin"], 200)])
def test_route_checks_the_role(table, roles, status):
    write(table, [state(1, 0, 500, 10, 12)])
    headers = {"Authorization": f"Bearer {token(roles)}"} if roles else {}

    assert client.get(URL, headers=headers).status_code == status


def test_missing_table_gives_503(table):
    response = client.get(URL, headers={"Authorization": f"Bearer {token(['logistics'])}"})

    assert response.status_code == 503
    assert response.json() == {"type": "about:blank", "title": "Erreur de l'API Dashboard", "status": 503,
                               "detail": "table du remplissage des entrepôts indisponible", "instance": URL}
