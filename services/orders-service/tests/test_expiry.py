from orders.clients.runtime import get_runtime
from orders.expiry import sweep
from orders.services.errors import DependencyUnavailable
from test_cart import call, catalog, pay, stock, user
from test_checkout_saga import request


def age(platform, minutes):
    with platform["connect"]() as db:
        db.execute("UPDATE orders.checkout_requests SET updated_at=now()-make_interval(mins => %s)", (minutes,))


def test_unpaid_cart_expires(client, catalog, inspect, platform):
    before = stock(inspect)
    assert call(client).json()["stage"] == "awaiting_payment"
    age(platform, 10)
    assert sweep(get_runtime(), minutes=15) == 0
    age(platform, 20)
    assert sweep(get_runtime(), minutes=15) == 1
    assert stock(inspect) == before
    order = client.get("/v1/orders/1", **user()).json()
    assert (order["stage"], order["status"], order["payment_status"]) == ("expired", "cancelled", "not_started")
    assert all(line["reservation_status"] == "released" for line in order["items"])
    refused = pay(client)
    assert refused.status_code == 409 and "Délai" in refused.json()["detail"]
    assert sweep(get_runtime(), minutes=15) == 0
    assert inspect("SELECT payload->>'reason',jsonb_array_length(payload->'items') FROM orders.outbox "
                   "WHERE event_type='order_failed'") == [("payment_timeout", 3)]
    assert inspect("SELECT count(*) FROM payments.payments") == [(0,)]


def test_paid_order_is_kept(client, catalog, inspect, platform):
    call(client)
    assert pay(client).json()["status"] == "paid"
    age(platform, 60)
    assert sweep(get_runtime(), minutes=15) == 0
    assert client.get("/v1/orders/1", **user()).json()["status"] == "paid"


def test_single_product_expires(client, inspect, platform):
    before = inspect("SELECT quantity-reserved_quantity FROM inventory.stock")
    assert request(client).json()["stage"] == "awaiting_payment"
    age(platform, 20)
    assert sweep(get_runtime(), minutes=15) == 1
    assert inspect("SELECT quantity-reserved_quantity FROM inventory.stock") == before
    assert inspect("SELECT status FROM inventory.stock_reservations") == [("released",)]
    assert request(client, "/1/pay", "accepted").status_code == 409


def test_interrupted_release_blocks_payment(client, catalog, inspect, platform, monkeypatch):
    before = stock(inspect)
    call(client)
    age(platform, 20)
    service = get_runtime().inventory
    finish = service.finish
    def interrupt(line, confirm, correlation_id=None):
        if line.request["product_id"] == 102:
            raise DependencyUnavailable()
        finish(line, confirm, correlation_id)
    with monkeypatch.context() as patch:
        patch.setattr(service, "finish", interrupt)
        assert sweep(get_runtime(), minutes=15) == 0
    assert client.get("/v1/orders/1", **user()).json()["stage"] == "awaiting_payment"
    assert pay(client).status_code == 409
    assert sweep(get_runtime(), minutes=15) == 1
    assert stock(inspect) == before
