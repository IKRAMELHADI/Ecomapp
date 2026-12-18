import json
from datetime import datetime, timezone
import pytest
from aquasave_runtime import bearer
from orders.services.cart import workday
from orders.clients.runtime import get_runtime, close_runtime
from orders.services.errors import DependencyUnavailable

ITEMS=[dict(product_id=i,quantity=q,unit_price_cents=p) for i,q,p in [(101,2,750),(102,1,590),(103,1,2490)]]
TOTAL=4580
def user():
    return {"HTTP_AUTHORIZATION":bearer("shop",["customer"],customer_id=1)}

@pytest.fixture
def catalog(platform):
    for line in ITEMS[1:]:
        pid=line["product_id"]
        platform["products"].update_one({"product_id":pid},{"$set":dict(product_id=pid,name=f"Test {pid}",category="test",
            price_cents=line["unit_price_cents"],active=True,attributes={})},upsert=True)
    with platform["connect"]() as db:
        db.execute("INSERT INTO inventory.stock VALUES (102,1,5,0),(103,1,7,0)")


def call(client,path="",body=None,key="basket"):
    return client.post("/v1/orders"+path, data=json.dumps(body if body is not None else {"items":ITEMS,"currency":"EUR"}),
                       content_type="application/json",HTTP_IDEMPOTENCY_KEY=key,**user())


def pay(client,choice="accepted"):
    return call(client,"/1/pay",{"token":"demo_card_"+choice,"method":"demo_card"})


def stock(inspect):
    return inspect("SELECT quantity,reserved_quantity,quantity-reserved_quantity FROM inventory.stock ORDER BY product_id")


def test_complete_cart(client,catalog,inspect,platform):
    initial=stock(inspect)
    response=call(client)
    assert response.status_code==201,response.content
    cart=response.json()
    assert cart["total_cents"]==cart["subtotal_cents"]==TOTAL
    assert [l["line_total_cents"] for l in cart["items"]]==[1500,590,2490]
    assert cart["stage"]=="awaiting_payment"
    assert call(client).status_code==200
    assert stock(inspect)==[(20,2,18),(5,1,4),(7,1,6)]
    assert inspect("SELECT count(*),sum(line_total_cents),count(distinct reservation_id) FROM orders.order_items")==[(3,TOTAL,3)]
    platform["products"].update_one({"product_id":102},{"$set":{"name":"Modifié","price_cents":999}})
    for path in ["/v1/orders/1","/v1/orders"]:
        doc=client.get(path,**user()).json()
        assert "warehouse" not in json.dumps(doc)
        assert (doc if path.endswith("1") else next(iter(doc["items"])))["items"]==cart["items"]
    assert client.get("/v1/orders/1/timeline",**user()).status_code==403
    assert client.get("/v1/orders/1",HTTP_AUTHORIZATION=bearer("other",["customer"],customer_id=2)).status_code==403
    for _ in range(2):
        assert pay(client).json()["status"]=="paid"
    assert stock(inspect)==[(18,0,18),(4,0,4),(6,0,6)]
    assert inspect("SELECT amount_cents,status FROM payments.payments")==[(TOTAL,"succeeded")]
    for _ in range(2):
        assert call(client,"/1/cancel",{}).json()["status"]=="cancelled"
    assert stock(inspect)==initial
    assert inspect("SELECT amount_cents,status FROM payments.payments")==[(TOTAL,"refunded")]
    timeline=client.get("/v1/orders/1/timeline").json()
    assert len(timeline["items"])==3 and all(i["reservation_status"]=="restored" for i in timeline["items"])
    types=[e["event_type"] for e in timeline["events"]]
    assert types==["order_created","order_confirmed","order_cancellation_requested","order_cancelled"]
    assert {e["service"] for e in timeline["events"]}=={"Orders"}
    assert timeline["payment_status"]=="refunded"
    assert inspect("""SELECT count(distinct correlation_id) FROM (SELECT correlation_id FROM orders.outbox
                      UNION ALL SELECT correlation_id FROM inventory.outbox
                      UNION ALL SELECT correlation_id FROM payments.outbox) saga""")==[(1,)]
    assert inspect("SELECT jsonb_array_length(payload->'items') FROM orders.outbox WHERE event_type='order_created'")==[(3,)]


def test_reject_third(client,catalog,inspect,platform):
    with platform["connect"]() as db:
        db.execute("UPDATE inventory.stock SET quantity=0 WHERE product_id=103")
    before=stock(inspect)
    for _ in range(2):
        err=call(client)
        assert err.status_code==409 and err.json()["product_id"]==103
    assert stock(inspect)==before
    assert inspect("SELECT count(*) FROM payments.payments")==[(0,)]
    assert inspect("SELECT count(*) FROM inventory.stock_reservations WHERE status='released'")==[(2,)]


def test_decline_cart(client,catalog,inspect):
    before=stock(inspect)
    call(client)
    assert pay(client,"declined").json()["status"]=="payment_failed"
    assert stock(inspect)==before
    assert inspect("SELECT count(*) FROM inventory.stock_reservations WHERE status='released'")==[(3,)]


def test_partial_restore(client,catalog,inspect,monkeypatch):
    before=stock(inspect)
    call(client)
    pay(client)
    service=get_runtime().inventory
    restore=service.restore
    def interrupt(line,key):
        if line.request["product_id"]==102:
            raise DependencyUnavailable()
        restore(line,key)
    with monkeypatch.context() as patch:
        patch.setattr(service,"restore",interrupt)
        assert call(client,"/1/cancel",{}).status_code==503
    result=client.get("/v1/orders/1/timeline").json()
    assert result["status"]=="cancellation_in_progress" and result["interrupted_product_id"]==102
    assert [item["reservation_status"] for item in result["items"]]==["restored","confirmed","confirmed"]
    close_runtime()
    assert call(client,"/1/cancel",{}).json()["status"]=="cancelled"
    assert stock(inspect)==before
    assert inspect("SELECT count(*) FROM payments.outbox WHERE event_type='payment_refunded'")==[(1,)]


def test_commercial(client,catalog,platform,monkeypatch):
    def get():
        return client.get("/v1/availability/102",HTTP_AUTHORIZATION="").json()
    assert get()=={"product_id":102,"availability":"low_stock","remaining_units":5}
    monkeypatch.setenv("SHOP_LOW_STOCK_THRESHOLD","4")
    assert get()=={"product_id":102,"availability":"in_stock"}
    with platform["connect"]() as db:
        db.execute("UPDATE inventory.stock SET reserved_quantity=5 WHERE product_id=102")
    assert get()=={"product_id":102,"availability":"out_of_stock"}
    assert call(client).status_code==409
    def down(product_id):
        raise DependencyUnavailable()
    monkeypatch.setattr(get_runtime().inventory,"available",down)
    response=client.get("/v1/availability/102",HTTP_AUTHORIZATION="")
    assert response.status_code==503 and response.json()["retryable"] is True


def test_delivery(client,catalog):
    friday=datetime(2026,12,18,tzinfo=timezone.utc)
    assert (workday(friday,3),workday(friday,5))==("2026-12-23","2026-12-25")
    order=call(client).json()
    assert order["delivery"]["earliest"]<order["delivery"]["latest"]
    pay(client)
    for status in ("preparing","shipped","out_for_delivery","delivered"):
        result=client.post("/v1/orders/1/status",data=json.dumps({"status":status}),content_type="application/json")
        assert result.json()["status"]==status
    assert client.get("/v1/orders/1",**user()).json()["delivery"]["status"]=="Livrée"


def test_invalid_cart(client,catalog,inspect):
    for items in [[],ITEMS*2,[dict(ITEMS[0],quantity=-1)]]:
        assert call(client,body=dict(items=items,currency="EUR")).status_code==422
    assert call(client,body=dict(items=[dict(ITEMS[0],unit_price_cents=1)],currency="EUR")).status_code==409
    assert inspect("SELECT count(*) FROM orders.orders")==[(0,)]
