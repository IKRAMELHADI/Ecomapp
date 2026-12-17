import json
import logging
import socket
import threading
import time
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import jwt
import pyarrow as pa
import pytest
from deltalake import write_deltalake

from app.clients import inventory as stock_client
from app.core import config
from app.repositories import lake
from app.services import summary

TS = pa.timestamp("us", tz="UTC")
SCHEMA = pa.schema([("window_start", TS), ("window_end", TS), ("orders", pa.int64()), ("revenue_cents", pa.int64()),
                    ("updated_at", TS)])
CART_SCHEMA = pa.schema([("session_id", pa.string()), ("window_start", TS), ("window_end", TS),
                         ("alert_id", pa.string()), ("updated_at", TS)])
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


# Absente par défaut : sans cela, la configuration pointerait vers MinIO.
@pytest.fixture(autouse=True)
def carts(tmp_path, monkeypatch):
    path = str(tmp_path / "cart_sessions")
    monkeypatch.setattr(config, "CART_SESSIONS_TABLE", path)
    return path


def write_sessions(path, sessions):
    # Une session par (identifiant, fin) ; elle commence 34 min avant sa fin.
    rows = [{"session_id": sid, "window_start": end - timedelta(minutes=34), "window_end": end,
             "alert_id": f"panier_abandonne:{sid}" if abandoned else None, "updated_at": end + timedelta(minutes=10)}
            for sid, end, abandoned in sessions]
    write_deltalake(path, pa.Table.from_pylist(rows, schema=CART_SCHEMA), mode="append")


class Inventory(BaseHTTPRequestHandler):
    status, body, delay, paths, tokens = 503, {"detail": "arrêté"}, 0, [], []

    def do_GET(self):
        Inventory.paths.append(self.path)
        Inventory.tokens.append(self.headers.get("Authorization"))
        time.sleep(Inventory.delay)
        self.send_response(Inventory.status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(Inventory.body).encode())

    def log_message(self, *args):
        pass


# Un vrai serveur HTTP local plutôt qu'un simulacre : le client, son délai et le décodage sont testés.
@pytest.fixture(autouse=True)
def inventory(monkeypatch):
    Inventory.status, Inventory.body, Inventory.delay, Inventory.paths = 503, {"detail": "arrêté"}, 0, []
    Inventory.tokens = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Inventory)
    server.handle_error = lambda *args: None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(config, "INVENTORY_URL", f"http://127.0.0.1:{server.server_port}")
    # La pause après un échec est gardée par le module : chaque test repart sans pause.
    monkeypatch.setattr(stock_client, "_retry_at", 0.0)
    yield Inventory
    server.shutdown()
    server.server_close()


def line(product, warehouse, quantity, reserved=0):
    return {"product_id": product, "warehouse_id": warehouse, "quantity": quantity,
            "reserved_quantity": reserved, "available_quantity": quantity - reserved}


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
    assert s["currency"] == "EUR"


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


def test_a_product_is_out_of_stock_only_when_no_warehouse_has_any(table, inventory):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    inventory.status, inventory.body = 200, [
        line(101, 1, 0), line(101, 2, 3),
        line(102, 1, 5, reserved=5),
        line(103, 1, 4),
    ]

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert s["stockout_rate_pct"] == 33.3
    assert s["sources"]["stock"] == {"status": "ok", "read_at": NOW, "products": 3, "out_of_stock": 1,
                                     "low_stock_lines": 4}
    assert inventory.paths == ["/v1/inventory"]


def test_no_stock_line_gives_no_rate(table, inventory):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    inventory.status, inventory.body = 200, []

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert (s["stockout_rate_pct"], s["sources"]["stock"]["products"]) == (None, 0)


def test_stock_is_read_with_a_short_service_account_token(table, inventory):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    inventory.status, inventory.body = 200, [line(101, 1, 3)]

    summary.build(date(2026, 12, 2), now=NOW)

    scheme, _, token = inventory.tokens[0].partition(" ")
    claims = jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"], issuer=config.JWT_ISSUER,
                        audience=config.JWT_AUDIENCE, options={"require": ["iss", "aud", "sub", "iat", "exp"]})
    assert (scheme, claims["sub"], claims["roles"]) == ("Bearer", "dashboard", ["service_account"])
    # Ce que vérifient les services appelés : dates entières, jeton déjà émis et de 900 s au plus.
    assert type(claims["iat"]) is int and type(claims["exp"]) is int
    assert claims["iat"] <= time.time() and 0 < claims["exp"] - claims["iat"] <= 900


def test_each_stock_call_signs_its_own_token(table, inventory):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    inventory.status, inventory.body = 200, [line(101, 1, 3)]

    summary.build(date(2026, 12, 2), now=NOW)
    time.sleep(1.1)
    summary.build(date(2026, 12, 2), now=NOW)

    assert len(set(inventory.tokens)) == 2


@pytest.mark.parametrize("status, body", [(503, {"detail": "arrêté"}), (200, {"detail": "pas une liste"}),
                                          (200, [{"product_id": 101}])])
def test_stock_out_of_reach_leaves_the_rate_empty(table, inventory, status, body):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    inventory.status, inventory.body = status, body

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert (s["orders"], s["stockout_rate_pct"], s["low_stock"]) == (2, None, None)
    assert s["sources"]["stock"] == {"status": "indisponible", "read_at": None, "products": None, "out_of_stock": None,
                                     "low_stock_lines": None}


@pytest.mark.parametrize("status", [401, 403])
def test_a_refused_token_leaves_the_rate_empty_and_is_logged(table, inventory, caplog, status):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    inventory.status, inventory.body = status, {"status": status}

    with caplog.at_level(logging.WARNING, logger="dashboard.inventory"):
        s = summary.build(date(2026, 12, 2), now=NOW)

    assert (s["orders"], s["stockout_rate_pct"], s["sources"]["stock"]["status"]) == (2, None, "indisponible")
    assert f"stock refusé statut={status}" in caplog.text


def test_a_slow_stock_service_does_not_hold_the_summary(table, inventory):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    inventory.status, inventory.body, inventory.delay = 200, [line(101, 1, 0)], 5

    started = time.monotonic()
    s = summary.build(date(2026, 12, 2), now=NOW)

    assert time.monotonic() - started < 3
    assert (s["stockout_rate_pct"], s["sources"]["stock"]["status"]) == (None, "indisponible")


def test_a_stopped_stock_container_does_not_hold_the_summary(table, monkeypatch):
    # Inventory arrêté : son nom disparaît du DNS de Docker, et cette résolution échappe au délai de httpx.
    def slow_dns(*args, **kwargs):
        time.sleep(3)
        raise socket.gaierror("nom inconnu")

    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    monkeypatch.setattr(socket, "getaddrinfo", slow_dns)
    monkeypatch.setattr(config, "INVENTORY_URL", "http://inventory:8081")

    started = time.monotonic()
    s = summary.build(date(2026, 12, 2), now=NOW)

    assert time.monotonic() - started < 2.5
    assert (s["orders"], s["stockout_rate_pct"], s["sources"]["stock"]["status"]) == (2, None, "indisponible")

    started = time.monotonic()
    s = summary.build(date(2026, 12, 2), now=NOW)

    assert time.monotonic() - started < 0.5
    assert (s["orders"], s["stockout_rate_pct"], s["sources"]["stock"]["status"]) == (2, None, "indisponible")


def test_after_a_failure_stock_is_not_called_again_during_the_pause(table, inventory):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    summary.build(date(2026, 12, 2), now=NOW)
    inventory.status, inventory.body = 200, [line(101, 1, 0)]

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert inventory.paths == ["/v1/inventory"]
    assert (s["orders"], s["stockout_rate_pct"], s["low_stock"]) == (2, None, None)
    assert s["sources"]["stock"] == {"status": "indisponible", "read_at": None, "products": None, "out_of_stock": None,
                                     "low_stock_lines": None}


def test_stock_is_read_again_once_the_pause_is_over(table, inventory, monkeypatch):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    monkeypatch.setattr(config, "INVENTORY_PAUSE_SECONDS", 0.2)
    summary.build(date(2026, 12, 2), now=NOW)
    inventory.status, inventory.body = 200, [line(101, 1, 0)]
    time.sleep(0.3)

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert len(inventory.paths) == 2
    assert (s["stockout_rate_pct"], s["sources"]["stock"]["status"]) == (100.0, "ok")


def test_a_slow_stock_service_starts_the_pause(table, inventory):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    inventory.status, inventory.body, inventory.delay = 200, [line(101, 1, 0)], 3
    summary.build(date(2026, 12, 2), now=NOW)
    inventory.delay = 0

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert (len(inventory.paths), s["sources"]["stock"]["status"]) == (1, "indisponible")


def test_a_stock_that_answers_is_read_at_each_summary(table, inventory):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    inventory.status, inventory.body = 200, [line(101, 1, 3)]
    summary.build(date(2026, 12, 2), now=NOW)
    inventory.body = [line(101, 1, 0)]

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert (len(inventory.paths), s["stockout_rate_pct"]) == (2, 100.0)


def test_no_pause_when_it_is_set_to_zero(table, inventory, monkeypatch):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    monkeypatch.setattr(config, "INVENTORY_PAUSE_SECONDS", 0)
    summary.build(date(2026, 12, 2), now=NOW)
    inventory.status, inventory.body = 200, [line(101, 1, 0)]

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert (len(inventory.paths), s["sources"]["stock"]["status"]) == (2, "ok")


def test_stock_is_not_read_for_another_day(table, inventory):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    inventory.status, inventory.body = 200, [line(101, 1, 0)]

    s = summary.build(date(2026, 12, 1), now=NOW)

    assert (s["stockout_rate_pct"], s["sources"]["stock"]["status"], inventory.paths) == (None, "autre_jour", [])
    assert (s["low_stock"], s["sources"]["stock"]["low_stock_lines"]) == (None, None)


def test_low_stock_lists_the_lines_at_or_below_the_threshold(table, inventory):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    inventory.status, inventory.body = 200, [
        line(101, 1, 10), line(101, 2, 0),
        line(102, 1, 5), line(102, 2, 6),
        line(103, 1, 3, reserved=1),
    ]

    s = summary.build(date(2026, 12, 2), now=NOW)

    # La ligne vide de 101 est listée bien que le produit, présent ailleurs, ne soit pas en rupture.
    assert s["low_stock"] == [
        {"product_id": 101, "warehouse_id": 2, "available_quantity": 0},
        {"product_id": 103, "warehouse_id": 1, "available_quantity": 2},
        {"product_id": 102, "warehouse_id": 1, "available_quantity": 5},
    ]
    assert (s["stockout_rate_pct"], s["sources"]["stock"]["low_stock_lines"]) == (0.0, 3)


def test_low_stock_follows_the_configured_threshold(table, inventory, monkeypatch):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    monkeypatch.setattr(config, "LOW_STOCK_THRESHOLD", 2)
    inventory.status, inventory.body = 200, [line(101, 1, 0), line(102, 1, 2), line(103, 1, 3)]

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert [(l["product_id"], l["available_quantity"]) for l in s["low_stock"]] == [(101, 0), (102, 2)]


def test_low_stock_shows_twenty_lines_and_counts_them_all(table, inventory):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    inventory.status, inventory.body = 200, [line(200 - n, 1, 1) for n in range(25)] + [line(300, 1, 0)]

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert [l["product_id"] for l in s["low_stock"]] == [300] + list(range(176, 195))
    assert s["sources"]["stock"]["low_stock_lines"] == 26


def test_abandonment_rate_counts_the_sessions_closed_that_day(table, carts):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    # 16 sessions closes le 2, dont une commencée la veille ; une abandonnée : 6,25 % arrondi à 6,3.
    sessions = [("s0", at(0, 20), True)] + [(f"s{n}", at(9, n), False) for n in range(1, 16)]
    write_sessions(carts, sessions + [("hier", at(23, 50, day=1), True), ("demain", at(0, 10, day=3), True)])

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert (s["abandoned_carts"], s["cart_abandonment_rate_pct"]) == (1, 6.3)
    assert (s["sources"]["paniers"]["table"], s["sources"]["paniers"]["status"]) == (carts, "ok")
    assert summary.build(date(2026, 12, 1), now=NOW)["abandoned_carts"] == 1


def test_a_session_written_twice_counts_once(table, carts):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    write_sessions(carts, [("s1", at(9, 0), True), ("s2", at(9, 5), False), ("s3", at(9, 6), False)])
    write_sessions(carts, [("s1", at(9, 0), True)])

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert (s["abandoned_carts"], s["cart_abandonment_rate_pct"]) == (1, 33.3)


def test_no_closed_session_gives_no_rate(table, carts):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])
    write_sessions(carts, [("s1", at(9, 0, day=1), True)])

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert (s["abandoned_carts"], s["cart_abandonment_rate_pct"], s["sources"]["paniers"]["status"]) == (0, None, "ok")


def test_missing_cart_table_leaves_the_carts_empty(table):
    write(table, [(at(8, 0), 2, 9_980, at(8, 1))])

    s = summary.build(date(2026, 12, 2), now=NOW)

    assert (s["orders"], s["abandoned_carts"], s["cart_abandonment_rate_pct"]) == (2, None, None)
    assert (s["sources"]["paniers"]["status"], s["sources"]["paniers"]["version"]) == ("indisponible", None)
