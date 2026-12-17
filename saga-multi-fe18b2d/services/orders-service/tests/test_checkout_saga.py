import json
from concurrent.futures import ThreadPoolExecutor
from aquasave_runtime import bearer
from orders.clients.runtime import close_runtime
from django.test import Client
import pytest


def request(client, path="", token=None, key="demo", user=1, **extra):
    body = {"product_id":101,"unit_price_cents":750,"currency":"EUR","quantity":2} if not path else (
        {"method":"demo_card","token":token if token=="resume" else "demo_card_"+token} if token else {})
    return client.post("/v1/orders"+path, data=json.dumps({**body,**extra}), content_type="application/json",
                       HTTP_X_CHECKOUT_MODE="deferred",HTTP_IDEMPOTENCY_KEY=key,
                       HTTP_AUTHORIZATION=bearer("demo",["customer"],customer_id=user))


def stock(inspect):
    return inspect("SELECT quantity,reserved_quantity,quantity-reserved_quantity FROM inventory.stock")[0]


def verify_events(inspect, correlation, expected):
    rows = inspect(" UNION ALL ".join(f"SELECT event_type, correlation_id::text FROM {s}.outbox"
                                      for s in ("inventory","payments","orders")))
    assert {row[1] for row in rows} == {correlation}
    assert sorted(x[0] for x in rows) == sorted(expected.split())


def test_sale_and_refund(client,inspect):
    assert stock(inspect)==(20,0,20)
    order=request(client).json()
    assert order["status"]==order["stage"]=="awaiting_payment"
    assert stock(inspect)==(20,2,18)
    assert inspect("SELECT count(*) FROM payments.payments")==[(0,)]
    assert request(client,"/1/cancel").status_code==409
    assert request(client,"/1/pay","accepted",user=2).status_code==403
    assert request(client,"/1/pay","accepted",cvv="000").status_code==422
    for _ in range(2):
        assert request(client,"/1/pay","accepted").json()["status"]=="paid"
    assert stock(inspect)==(18,0,18)
    assert request(client,"/1/cancel",user=2).status_code==403
    for _ in range(2):
        assert request(client,"/1/cancel").json()["status"]=="cancelled"
    assert stock(inspect)==(20,0,20)
    assert inspect("SELECT amount_cents,status FROM payments.payments")==[(1500,"refunded")]
    verify_events(inspect,order["correlation_id"],"order_created stock_reserved payment_succeeded stock_confirmed warehouse_stock_updated order_confirmed order_cancellation_requested payment_refunded stock_adjusted warehouse_stock_updated order_cancelled")


def test_decline(client,inspect):
    order=request(client).json()
    assert request(client,"/1/pay","declined").json()["stage"]=="released"
    assert request(client,"/1/cancel").status_code==409
    assert stock(inspect)==(20,0,20)
    verify_events(inspect,order["correlation_id"],"order_created stock_reserved payment_failed stock_released order_failed")


@pytest.mark.parametrize("dependency",["payments","inventory"])
def test_resume_cancellation(client,inspect,platform,dependency):
    request(client)
    assert request(client,"/1/pay","accepted").json()["stage"]=="confirmed"
    platform["stop"](dependency)
    try:
        assert request(client,"/1/cancel").status_code==503
        assert inspect("SELECT status FROM orders.orders")==[("cancellation_requested",)]
        assert stock(inspect)==(18,0,18)
    finally:
        platform["start"](dependency)
    close_runtime()
    assert request(client,"/1/cancel").json()["status"]=="cancelled"
    assert stock(inspect)==(20,0,20)
    assert inspect("SELECT count(*) FROM payments.outbox WHERE event_type='payment_refunded'")==[(1,)]


def test_parallel_actions(client,inspect):
    request(client)
    with ThreadPoolExecutor(2) as pool:
        for path,token in [("/1/pay","accepted"),("/1/cancel",None)]:
            responses=list(pool.map(lambda key: request(Client(),path,token,key).status_code, ("one","two")))
            assert 200 in responses and set(responses)<={200,503}
    assert stock(inspect)==(20,0,20)
    assert inspect("SELECT count(*) FROM payments.payments")==[(1,)]
    assert inspect("SELECT count(*) FROM inventory.outbox WHERE event_type='stock_adjusted'")==[(1,)]


def test_capacity_then_retry(client,inspect,platform):
    request(client)
    request(client,"/1/pay","accepted")
    with platform["connect"]() as db:
        db.execute("UPDATE inventory.warehouses SET capacity_units=18 WHERE id=1")
    assert request(client,"/1/cancel").status_code==503
    assert stock(inspect)==(18,0,18)
    assert inspect("SELECT status FROM payments.payments")==[("refunded",)]
    assert inspect("SELECT stage FROM orders.checkout_requests")==[("stock_restoration_processing",)]
    with platform["connect"]() as db:
        db.execute("UPDATE inventory.warehouses SET capacity_units=20 WHERE id=1")
    assert request(client,"/1/cancel").json()["status"]=="cancelled"
    assert stock(inspect)==(20,0,20)


def test_lost_replies(client,inspect,monkeypatch):
    from orders.clients.runtime import get_runtime
    from orders.services.errors import DependencyUnavailable
    request(client)
    runtime=get_runtime()
    def lose_reply(fn):
        def interrupted(*args,**kwargs):
            fn(*args,**kwargs)
            raise DependencyUnavailable()
        return interrupted
    with monkeypatch.context() as patch:
        patch.setattr(runtime.payments,"pay",lose_reply(runtime.payments.pay))
        assert request(client,"/1/pay","accepted").status_code==503
    assert request(client,"/1/pay","declined").status_code==409
    assert request(client,"/1/pay","resume").json()["status"]=="paid"
    for service,action in [(runtime.payments,"refund"),(runtime.inventory,"restore")]:
        with monkeypatch.context() as patch:
            patch.setattr(service,action,lose_reply(getattr(service,action)))
            assert request(client,"/1/cancel").status_code==503
            assert inspect("SELECT status FROM orders.orders")==[("cancellation_requested",)]
    assert request(client,"/1/cancel").json()["status"]=="cancelled"
    assert stock(inspect)==(20,0,20)
    assert inspect("SELECT count(*) FROM payments.payments")==[(1,)]
    assert inspect("SELECT count(*) FROM payments.outbox WHERE event_type='payment_refunded'")==[(1,)]
    assert inspect("SELECT count(*) FROM inventory.outbox WHERE event_type='stock_adjusted'")==[(1,)]
