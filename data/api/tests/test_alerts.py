from datetime import datetime, timedelta, timezone

import pyarrow as pa
import pytest
from deltalake import write_deltalake

from app.core import config
from app.services import alerts
from tests.test_routes import client, token

TS = pa.timestamp("us", tz="UTC")
SCHEMA = pa.schema([("alert_id", pa.string()), ("type", pa.string()), ("severity", pa.string()), ("window_start", TS),
                    ("window_end", TS), ("value", pa.int64()), ("threshold", pa.int64()), ("message", pa.string()),
                    ("detected_at", TS), ("updated_at", TS)])
NOW = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
URL = "/v1/dashboard/alerts"


def alert(start, value):
    return {"alert_id": f"pic_commandes:{start:%Y-%m-%dT%H:%MZ}", "type": "pic_commandes", "severity": "attention",
            "window_start": start, "window_end": start + timedelta(minutes=1), "value": value, "threshold": 900,
            "message": f"{value} commandes en une minute, seuil 900", "detected_at": start + timedelta(seconds=40),
            "updated_at": start + timedelta(seconds=70)}


@pytest.fixture
def table(tmp_path, monkeypatch):
    path = str(tmp_path / "alerts")
    monkeypatch.setattr(config, "ALERTS_TABLE", path)
    rows = [alert(NOW - timedelta(hours=h), 900 + h) for h in (30, 3, 1)]
    write_deltalake(path, pa.Table.from_pylist(rows, schema=SCHEMA))
    return path


def test_last_24_hours_most_recent_first(table):
    result = alerts.build(now=NOW)

    assert [a["value"] for a in result["alerts"]] == [901, 903]
    assert result["since"] == NOW - timedelta(hours=24)
    assert (result["source"]["last_update"], result["source"]["version"]) == (NOW - timedelta(hours=1) + timedelta(seconds=70), 0)


def test_since_and_limit(table):
    assert [a["value"] for a in alerts.build(since=NOW - timedelta(hours=48), limit=2, now=NOW)["alerts"]] == [901, 903]
    assert [a["value"] for a in alerts.build(since=NOW - timedelta(hours=48), now=NOW)["alerts"]] == [901, 903, 930]


def test_route_returns_the_alerts(table):
    response = client.get(URL, headers={"Authorization": f"Bearer {token(['logistics'])}"},
                          params={"since": "2026-12-01T00:00:00Z", "limit": 2})

    assert response.status_code == 200
    first = response.json()["alerts"][0]
    assert (first["alert_id"], first["window_start"], first["value"]) == ("pic_commandes:2026-12-03T09:00Z", "2026-12-03T09:00:00Z", 901)


@pytest.mark.parametrize("roles, status", [(None, 401), (["service_account"], 403), (["analyst"], 200)])
def test_route_checks_the_role(table, roles, status):
    headers = {"Authorization": f"Bearer {token(roles)}"} if roles else {}

    assert client.get(URL, headers=headers).status_code == status


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 501}, {"since": "hier"}])
def test_bad_parameters_give_422(table, params):
    assert client.get(URL, headers={"Authorization": f"Bearer {token(['analyst'])}"}, params=params).status_code == 422


def test_missing_table_gives_503(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ALERTS_TABLE", str(tmp_path / "absente"))

    assert client.get(URL, headers={"Authorization": f"Bearer {token(['analyst'])}"}).status_code == 503
