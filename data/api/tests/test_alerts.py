from datetime import datetime, timedelta, timezone

import pyarrow as pa
import pytest
from deltalake import write_deltalake

from app.core import config
from app.services import alerts
from tests.test_routes import client, token
from tests.test_warehouses import state
from tests.test_warehouses import write as write_fill

TS = pa.timestamp("us", tz="UTC")
SCHEMA = pa.schema([("alert_id", pa.string()), ("type", pa.string()), ("severity", pa.string()), ("window_start", TS),
                    ("window_end", TS), ("value", pa.int64()), ("threshold", pa.int64()), ("message", pa.string()),
                    ("detected_at", TS), ("updated_at", TS)])
STOCK_SCHEMA = pa.schema([("alert_id", pa.string()), ("type", pa.string()), ("severity", pa.string()),
                          ("product_id", pa.int64()), ("warehouse_id", pa.int64()), ("window_start", TS),
                          ("window_end", TS), ("value", pa.int64()), ("threshold", pa.int64()), ("message", pa.string()),
                          ("updated_at", TS)])
FAILURES_SCHEMA = pa.schema([("alert_id", pa.string()), ("type", pa.string()), ("severity", pa.string()),
                             ("payment_id", pa.string()), ("order_id", pa.string()), ("window_start", TS),
                             ("window_end", TS), ("value", pa.int64()), ("threshold", pa.int64()),
                             ("reason", pa.string()), ("message", pa.string()), ("event_at", TS), ("updated_at", TS)])
PEAKS_SCHEMA = pa.schema([("window_start", TS), ("window_end", TS), ("payments", pa.int64()), ("failures", pa.int64()),
                          ("threshold", pa.int64()), ("alert_id", pa.string()), ("severity", pa.string()),
                          ("message", pa.string()), ("updated_at", TS)])
CART_SCHEMA = pa.schema([("session_id", pa.string()), ("window_start", TS), ("window_end", TS), ("updates", pa.int64()),
                         ("checked_out", pa.bool_()), ("items_count", pa.int64()), ("cart_total_cents", pa.int64()),
                         ("customer_id", pa.int64()), ("last_event_at", TS), ("alert_id", pa.string()),
                         ("severity", pa.string()), ("message", pa.string()), ("updated_at", TS)])
NOW = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
URL = "/v1/dashboard/alerts"


def alert(start, value):
    return {"alert_id": f"pic_commandes:{start:%Y-%m-%dT%H:%MZ}", "type": "pic_commandes", "severity": "attention",
            "window_start": start, "window_end": start + timedelta(minutes=1), "value": value, "threshold": 900,
            "message": f"{value} commandes en une minute, seuil 900", "detected_at": start + timedelta(seconds=40),
            "updated_at": start + timedelta(seconds=70)}


def low(start, value, written, product=1001, warehouse=1):
    return {"alert_id": f"rupture_proche:{product}:{warehouse}:{start:%Y-%m-%dT%H:%MZ}", "type": "rupture_proche",
            "severity": "critique" if value == 0 else "attention", "product_id": product, "warehouse_id": warehouse,
            "window_start": start, "window_end": start + timedelta(minutes=1), "value": value, "threshold": 5,
            "message": f"Produit {product}, entrepôt {warehouse} : {value} disponibles, seuil 5",
            "updated_at": start + timedelta(seconds=written)}


# Absente par défaut : sans cela, la configuration pointerait vers MinIO.
@pytest.fixture(autouse=True)
def stock_table(tmp_path, monkeypatch):
    path = str(tmp_path / "alerts_stock")
    monkeypatch.setattr(config, "ALERTS_STOCK_TABLE", path)
    return path


@pytest.fixture(autouse=True)
def fill_table(tmp_path, monkeypatch):
    path = str(tmp_path / "warehouse_fill")
    monkeypatch.setattr(config, "WAREHOUSE_TABLE", path)
    return path


@pytest.fixture(autouse=True)
def failures_table(tmp_path, monkeypatch):
    path = str(tmp_path / "payment_failures")
    monkeypatch.setattr(config, "PAYMENT_FAILURES_TABLE", path)
    return path


@pytest.fixture(autouse=True)
def peaks_table(tmp_path, monkeypatch):
    path = str(tmp_path / "payment_peaks")
    monkeypatch.setattr(config, "PAYMENT_PEAKS_TABLE", path)
    return path


@pytest.fixture(autouse=True)
def carts_table(tmp_path, monkeypatch):
    path = str(tmp_path / "cart_sessions")
    monkeypatch.setattr(config, "CART_SESSIONS_TABLE", path)
    return path


def session(minutes_ago, session_id, total, paid=False, written=45):
    start = NOW - timedelta(minutes=minutes_ago)
    end = start + timedelta(minutes=34)
    return {"session_id": session_id, "window_start": start, "window_end": end, "updates": 2, "checked_out": paid,
            "items_count": 3, "cart_total_cents": total, "customer_id": None, "last_event_at": end - timedelta(minutes=30),
            "alert_id": None if paid else f"panier_abandonne:{session_id}:{start:%Y-%m-%dT%H:%MZ}",
            "severity": None if paid else "attention",
            "message": None if paid else f"Panier abandonné, session {session_id} : 3 articles, {total} centimes",
            "updated_at": start + timedelta(minutes=written)}


def refusal(minutes_ago, payment_id, amount, written=2):
    start = NOW - timedelta(minutes=minutes_ago)
    return {"alert_id": f"echec_paiement:{payment_id}", "type": "echec_paiement", "severity": "attention",
            "payment_id": str(payment_id), "order_id": str(payment_id // 10), "window_start": start,
            "window_end": start + timedelta(minutes=1), "value": amount, "threshold": None,
            "reason": "amount_exceeds_limit",
            "message": f"Paiement {payment_id} refusé pour la commande {payment_id // 10} : {amount} centimes "
                       "(amount_exceeds_limit)",
            "event_at": start + timedelta(seconds=1), "updated_at": start + timedelta(seconds=written)}


def minute(minutes_ago, failures, written, payments=30, threshold=20):
    start = NOW - timedelta(minutes=minutes_ago)
    above = failures > threshold
    return {"window_start": start, "window_end": start + timedelta(minutes=1), "payments": payments,
            "failures": failures, "threshold": threshold,
            "alert_id": f"pic_echecs_paiement:{start:%Y-%m-%dT%H:%MZ}" if above else None,
            "severity": "critique" if above else None,
            "message": f"{failures} paiements refusés en une minute sur {payments}, seuil {threshold}" if above else None,
            "updated_at": start + timedelta(seconds=written)}


def write_rows(path, rows, schema):
    write_deltalake(path, pa.Table.from_pylist(rows, schema=schema), mode="append")


def write_stock(path, rows):
    write_deltalake(path, pa.Table.from_pylist(rows, schema=STOCK_SCHEMA), mode="append")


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
    assert (result["sources"]["pics"]["last_update"], result["sources"]["pics"]["version"]) == (NOW - timedelta(hours=1) + timedelta(seconds=70), 0)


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


def test_stock_alerts_are_merged_with_the_peaks(table, stock_table):
    write_stock(stock_table, [low(NOW - timedelta(minutes=30), 3, 5), low(NOW - timedelta(hours=2), 0, 5, product=1002),
                              low(NOW - timedelta(hours=30), 1, 5, product=1003)])

    result = alerts.build(limit=3, now=NOW)

    assert [(a["type"], a["product_id"], a["value"]) for a in result["alerts"]] == [
        ("rupture_proche", 1001, 3), ("pic_commandes", None, 901), ("rupture_proche", 1002, 0)]
    assert result["alerts"][1]["warehouse_id"] is None
    stock = result["sources"]["stock"]
    assert (stock["table"], stock["version"], stock["status"]) == (stock_table, 0, "ok")
    assert stock["last_update"] == NOW - timedelta(minutes=30) + timedelta(seconds=5)


def test_a_stock_alert_shows_its_lowest_value(table, stock_table):
    start = NOW - timedelta(minutes=10)
    # Ordre des lignes volontairement mélangé : seule la valeur compte, pas la position dans la table.
    write_stock(stock_table, [low(start, 0, 30), low(start, 4, 10)])
    write_stock(stock_table, [low(start, 2, 20)])

    [alert] = [a for a in alerts.build(now=NOW)["alerts"] if a["type"] == "rupture_proche"]

    assert (alert["value"], alert["severity"], alert["message"]) == (0, "critique", "Produit 1001, entrepôt 1 : 0 disponibles, seuil 5")
    assert (alert["detected_at"], alert["updated_at"]) == (start + timedelta(seconds=10), start + timedelta(seconds=30))


def test_peaks_are_served_without_the_stock_table(table):
    result = alerts.build(now=NOW)

    assert [a["value"] for a in result["alerts"]] == [901, 903]
    assert result["sources"]["stock"]["status"] == "indisponible"
    assert result["sources"]["stock"]["version"] is None


def test_route_returns_the_stock_alerts(table, stock_table):
    write_stock(stock_table, [low(NOW - timedelta(minutes=30), 2, 5, warehouse=2)])

    response = client.get(URL, headers={"Authorization": f"Bearer {token(['logistics'])}"},
                          params={"since": "2026-12-01T00:00:00Z"})

    assert response.status_code == 200
    first = response.json()["alerts"][0]
    assert (first["alert_id"], first["product_id"], first["warehouse_id"], first["severity"]) == (
        "rupture_proche:1001:2:2026-12-03T09:30Z", 1001, 2, "attention")
    assert response.json()["sources"]["stock"]["status"] == "ok"


def test_route_without_the_stock_table_still_answers(table):
    response = client.get(URL, headers={"Authorization": f"Bearer {token(['logistics'])}"})

    assert response.status_code == 200
    assert response.json()["sources"]["stock"] == {"table": config.ALERTS_STOCK_TABLE, "version": None,
                                                   "last_update": None, "age_seconds": None, "status": "indisponible"}
    assert response.json()["sources"]["entrepots"]["status"] == "indisponible"
    assert response.json()["sources"]["paiements"]["status"] == "indisponible"
    assert response.json()["sources"]["pics_paiement"]["status"] == "indisponible"


def test_warehouse_alerts_are_merged_with_the_others(table, fill_table):
    # state() date ses minutes depuis 10 h : -45 = 09:15, après le pic de 09:00 et avant la rupture de 09:30.
    write_fill(fill_table, [state(2, -45, 930, 10, 12), state(1, -45, 500, 20, 22), state(3, -20, 800, 5, 7, capacity=800)])
    write_stock(config.ALERTS_STOCK_TABLE, [low(NOW - timedelta(minutes=30), 3, 5)])

    result = alerts.build(limit=4, now=NOW)

    assert [(a["type"], a["warehouse_id"], a["value"], a["threshold"], a["severity"]) for a in result["alerts"]] == [
        ("saturation_proche", 3, 100, 90, "critique"), ("rupture_proche", 1, 3, 5, "attention"),
        ("saturation_proche", 2, 93, 90, "attention"), ("pic_commandes", None, 901, 900, "attention")]
    first = result["alerts"][0]
    assert (first["alert_id"], first["product_id"], first["message"]) == (
        "saturation_proche:3:2026-12-03T09:40Z", None, "Entrepôt 3 : rempli à 100 %, seuil 90 %")
    source = result["sources"]["entrepots"]
    assert (source["table"], source["version"], source["status"]) == (fill_table, 0, "ok")


def test_a_warehouse_alert_shows_its_highest_value(table, fill_table):
    # Ordre des lignes volontairement mélangé : seule la valeur compte, pas la position dans la table.
    write_fill(fill_table, [state(1, -10, 1000, 30, 30), state(1, -10, 930, 10, 10)])
    write_fill(fill_table, [state(1, -10, 960, 20, 20)])

    [alert] = [a for a in alerts.build(now=NOW)["alerts"] if a["type"] == "saturation_proche"]

    start = NOW - timedelta(minutes=10)
    assert (alert["value"], alert["severity"]) == (100, "critique")
    assert (alert["detected_at"], alert["updated_at"]) == (start + timedelta(seconds=10), start + timedelta(seconds=30))


def test_route_returns_the_warehouse_alerts(table, fill_table):
    write_fill(fill_table, [state(2, -5, 950, 10, 12)])

    response = client.get(URL, headers={"Authorization": f"Bearer {token(['logistics'])}"},
                          params={"since": "2026-12-01T00:00:00Z"})

    assert response.status_code == 200
    first = response.json()["alerts"][0]
    assert (first["alert_id"], first["type"], first["product_id"], first["warehouse_id"], first["value"]) == (
        "saturation_proche:2:2026-12-03T09:55Z", "saturation_proche", None, 2, 95)
    assert response.json()["sources"]["entrepots"]["status"] == "ok"


def test_payment_alerts_are_merged_with_the_others(table, failures_table, peaks_table):
    write_rows(failures_table, [refusal(20, 51, 31800), refusal(90, 41, 25000), refusal(60 * 30, 31, 22000)],
               FAILURES_SCHEMA)
    write_rows(peaks_table, [minute(40, 24, 30), minute(50, 12, 30)], PEAKS_SCHEMA)

    result = alerts.build(limit=4, now=NOW)

    assert [(a["type"], a["value"], a["threshold"], a["severity"]) for a in result["alerts"]] == [
        ("echec_paiement", 31800, None, "attention"), ("pic_echecs_paiement", 24, 20, "critique"),
        ("pic_commandes", 901, 900, "attention"), ("echec_paiement", 25000, None, "attention")]
    first, peak = result["alerts"][:2]
    assert (first["alert_id"], first["product_id"], first["warehouse_id"], first["message"]) == (
        "echec_paiement:51", None, None, "Paiement 51 refusé pour la commande 5 : 31800 centimes (amount_exceeds_limit)")
    assert (peak["alert_id"], peak["message"]) == (
        "pic_echecs_paiement:2026-12-03T09:20Z", "24 paiements refusés en une minute sur 30, seuil 20")
    for name, path in (("paiements", failures_table), ("pics_paiement", peaks_table)):
        source = result["sources"][name]
        assert (source["table"], source["version"], source["status"]) == (path, 0, "ok")


def test_a_payment_peak_shows_its_highest_count(table, peaks_table):
    # La minute passe le seuil à la deuxième écriture ; lignes volontairement mélangées.
    write_rows(peaks_table, [minute(10, 26, 30), minute(10, 15, 5)], PEAKS_SCHEMA)
    write_rows(peaks_table, [minute(10, 22, 20)], PEAKS_SCHEMA)

    [alert] = [a for a in alerts.build(now=NOW)["alerts"] if a["type"] == "pic_echecs_paiement"]

    start = NOW - timedelta(minutes=10)
    assert (alert["value"], alert["message"]) == (26, "26 paiements refusés en une minute sur 30, seuil 20")
    assert (alert["detected_at"], alert["updated_at"]) == (start + timedelta(seconds=20), start + timedelta(seconds=30))


def test_a_minute_at_the_threshold_is_not_an_alert(table, peaks_table):
    write_rows(peaks_table, [minute(10, 20, 30)], PEAKS_SCHEMA)

    assert [a["type"] for a in alerts.build(now=NOW)["alerts"]] == ["pic_commandes", "pic_commandes"]


def test_a_refusal_written_twice_gives_one_alert(table, failures_table):
    write_rows(failures_table, [refusal(10, 51, 31800, written=2)], FAILURES_SCHEMA)
    write_rows(failures_table, [refusal(10, 51, 31800, written=9)], FAILURES_SCHEMA)

    [alert] = [a for a in alerts.build(now=NOW)["alerts"] if a["type"] == "echec_paiement"]

    start = NOW - timedelta(minutes=10)
    assert (alert["detected_at"], alert["updated_at"]) == (start + timedelta(seconds=2), start + timedelta(seconds=9))


def test_route_returns_the_payment_alerts(table, failures_table):
    write_rows(failures_table, [refusal(5, 51, 31800)], FAILURES_SCHEMA)

    response = client.get(URL, headers={"Authorization": f"Bearer {token(['analyst'])}"},
                          params={"since": "2026-12-01T00:00:00Z"})

    assert response.status_code == 200
    first = response.json()["alerts"][0]
    assert (first["alert_id"], first["type"], first["value"], first["threshold"], first["window_start"]) == (
        "echec_paiement:51", "echec_paiement", 31800, None, "2026-12-03T09:55:00Z")
    assert response.json()["sources"]["paiements"]["status"] == "ok"


def test_abandoned_carts_are_merged_with_the_others(table, carts_table):
    write_rows(carts_table, [session(50, "s1", 4970), session(70, "s2", 2990, paid=True), session(60 * 30, "s3", 990)],
               CART_SCHEMA)

    result = alerts.build(limit=3, now=NOW)

    assert [(a["type"], a["value"], a["threshold"]) for a in result["alerts"]] == [
        ("panier_abandonne", 4970, None), ("pic_commandes", 901, 900), ("pic_commandes", 903, 900)]
    cart = result["alerts"][0]
    start = NOW - timedelta(minutes=50)
    assert (cart["alert_id"], cart["severity"], cart["product_id"], cart["warehouse_id"], cart["message"]) == (
        "panier_abandonne:s1:2026-12-03T09:10Z", "attention", None, None,
        "Panier abandonné, session s1 : 3 articles, 4970 centimes")
    assert (cart["window_start"], cart["window_end"]) == (start, start + timedelta(minutes=34))
    source = result["sources"]["paniers"]
    assert (source["table"], source["version"], source["status"]) == (carts_table, 0, "ok")


def test_a_session_written_twice_gives_one_alert(table, carts_table):
    write_rows(carts_table, [session(50, "s1", 4970, written=40)], CART_SCHEMA)
    write_rows(carts_table, [session(50, "s1", 4970, written=41)], CART_SCHEMA)

    [cart] = [a for a in alerts.build(now=NOW)["alerts"] if a["type"] == "panier_abandonne"]

    start = NOW - timedelta(minutes=50)
    assert (cart["detected_at"], cart["updated_at"]) == (start + timedelta(minutes=40), start + timedelta(minutes=41))


def test_route_returns_the_cart_alerts_and_answers_without_their_table(table, carts_table):
    headers = {"Authorization": f"Bearer {token(['analyst'])}"}
    assert client.get(URL, headers=headers).json()["sources"]["paniers"]["status"] == "indisponible"

    write_rows(carts_table, [session(5, "s1", 4970)], CART_SCHEMA)
    response = client.get(URL, headers=headers, params={"since": "2026-12-01T00:00:00Z"})

    assert response.status_code == 200
    carts = [a for a in response.json()["alerts"] if a["type"] == "panier_abandonne"]
    assert [(a["value"], a["threshold"], a["window_start"]) for a in carts] == [(4970, None, "2026-12-03T09:55:00Z")]
