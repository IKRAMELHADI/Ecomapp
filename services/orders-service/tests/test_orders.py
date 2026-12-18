from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import threading
import psycopg
import pytest

from orders.clients.runtime import get_runtime,close_runtime
from orders.clients.http import CircuitBreaker
from orders.repositories.order import OrderRepository
from orders.services.errors import DependencyUnavailable


BODY={"customer_id":1,"product_id":101,"warehouse_id":1,"quantity":2,"unit_price_cents":750,"currency":"EUR"}


def order(client,key="checkout-1",**changes):
    return client.post("/v1/orders",data=json.dumps({**BODY,**changes}),content_type="application/json",HTTP_IDEMPOTENCY_KEY=key)


def counts(inspect):
    return inspect("""SELECT (SELECT count(*) FROM orders.orders),(SELECT count(*) FROM orders.order_items),
                             (SELECT count(*) FROM inventory.stock_reservations),(SELECT count(*) FROM payments.payments)""")[0]


def stock(inspect):
    return inspect("SELECT quantity,reserved_quantity FROM inventory.stock WHERE product_id=101 AND warehouse_id=1")[0]


def test_full_accepted_checkout_and_read(client,inspect):
    response=order(client)
    assert response.status_code==201,response.content
    result=response.json()
    assert result["status"]=="paid" and result["stage"]=="confirmed" and not result["retryable"]
    assert inspect("SELECT payload #>> '{items,0,warehouse_id}' FROM orders.outbox WHERE event_type='order_created'")==[("1",)]
    assert result["total_cents"]==1500 and result["payment_id"] and result["reservation_id"]
    assert client.get(f"/v1/orders/{result['order_id']}").json()==result
    assert counts(inspect)==(1,1,1,1) and stock(inspect)==(18,0)
    assert inspect("SELECT status,currency FROM payments.payments")==[("succeeded","EUR")]
    assert inspect("SELECT status FROM inventory.stock_reservations")==[("confirmed",)]
    assert inspect("""SELECT count(*) FROM orders.order_items i JOIN orders.orders o
                      ON (i.order_id,i.order_created_at)=(o.id,o.created_at)""")==[(1,)]


def test_payment_declined_releases_stock(client,inspect,platform):
    # Set stock to 30 to allow quantity=27 (total=20250 > 20000 payment limit)
    with platform["connect"]() as connection:
        connection.execute("UPDATE inventory.stock SET quantity=30 WHERE product_id=101 AND warehouse_id=1")
    response=order(client,quantity=27)
    assert response.status_code==201,response.content
    assert response.json()["status"]=="payment_failed" and response.json()["stage"]=="released"
    assert order(client,quantity=27).json()==response.json()
    assert stock(inspect)==(30,0) and counts(inspect)==(1,1,1,1)
    assert inspect("SELECT status FROM payments.payments")==[("failed",)]
    assert inspect("SELECT status FROM inventory.stock_reservations")==[("released",)]


@pytest.mark.parametrize("price,expected_status,expected_stage",[(750,201,"confirmed"),(15000,409,"price_mismatch")])
def test_terminal_replay_and_runtime_restart_have_no_new_effect(client,inspect,price,expected_status,expected_stage):
    first=order(client,unit_price_cents=price)
    assert first.status_code==expected_status
    if expected_status == 201:
        assert first.json()["stage"] == expected_stage
        close_runtime()  # All progress comes from PostgreSQL, not the process cache.
        second=order(client,unit_price_cents=price)
        assert second.status_code==200 and second.json()==first.json()
        assert counts(inspect)==(1,1,1,1)
        assert stock(inspect)==((18,0) if price==750 else (20,0))
    else:
        assert first.json()["stage"] == expected_stage
        assert counts(inspect)==(0,0,0,0)


@pytest.mark.parametrize("change",[{"customer_id":2},{"product_id":102},{"warehouse_id":2},
                                   {"quantity":3},{"unit_price_cents":751}])
def test_same_key_with_changed_body_is_conflict(client,inspect,change):
    assert order(client).status_code==201
    assert order(client,**change).status_code==409
    assert counts(inspect)==(1,1,1,1) and stock(inspect)==(18,0)


def test_missing_customer_writes_nothing(client,inspect):
    assert order(client,customer_id=999).status_code==404
    assert counts(inspect)==(0,0,0,0)


@pytest.mark.parametrize("change,expected_status,expected_stage,has_order_id",[
    ({"quantity":21}, 409, "stock_rejected", True),
    ({"product_id":999}, 404, "product_not_found", False),
    ({"warehouse_id":999}, 409, "stock_rejected", True),
])
def test_stock_rejection_never_calls_payment_and_replay_stays_cancelled(client,inspect,change,expected_status,expected_stage,has_order_id):
    first=order(client,**change)
    assert first.status_code==expected_status and first.json()["stage"]==expected_stage
    second=order(client,**change)
    assert second.status_code==expected_status and second.json()["stage"]==expected_stage
    if has_order_id:
        assert second.json()["order_id"]==first.json()["order_id"]
    if expected_stage == "stock_rejected":
        assert counts(inspect)==(1,1,0,0) and stock(inspect)==(20,0)
        assert inspect("SELECT status FROM orders.orders")==[("cancelled",)]
    else:
        assert counts(inspect)==(0,0,0,0)


@pytest.mark.parametrize("body",[{},None,[],{"customer_id":1},
    {**BODY,"quantity":0},{**BODY,"quantity":-1},{**BODY,"quantity":"2"},{**BODY,"quantity":2.0},
    {**BODY,"customer_id":True},{**BODY,"unit_price_cents":0},{**BODY,"unit_price_cents":2147483647},
    {**BODY,"currency":"BRL"},{**BODY,"status":"paid"}])
def test_invalid_input_is_422_without_writes(client,inspect,body):
    response=client.post("/v1/orders",data=json.dumps(body),content_type="application/json",HTTP_IDEMPOTENCY_KEY="invalid")
    assert response.status_code==422 and counts(inspect)==(0,0,0,0)
    assert response["Content-Type"].startswith("application/problem+json")


@pytest.mark.parametrize("key",[None,"","two words","x"*201])
def test_invalid_key_is_422(client,inspect,key):
    headers={} if key is None else {"HTTP_IDEMPOTENCY_KEY":key}
    assert client.post("/v1/orders",data=json.dumps(BODY),content_type="application/json",**headers).status_code==422
    assert counts(inspect)==(0,0,0,0)


def test_invalid_json_and_methods_are_controlled(client):
    assert client.post("/v1/orders",data="{",content_type="application/json",HTTP_IDEMPOTENCY_KEY="invalid").status_code==422
    assert client.post("/v1/orders",data="{}",content_type="text/plain",HTTP_IDEMPOTENCY_KEY="invalid").status_code==415
    assert client.get("/v1/orders").status_code==200
    assert client.put("/v1/orders").status_code==405
    assert client.put("/v1/orders")["Allow"]=="GET, POST"
    assert client.get("/v1/orders/999").status_code==404
    assert client.get("/v1/orders/abc").status_code==422
    assert client.get("/v1/orders/"+"9"*5000).status_code==422
    assert client.post("/v1/orders",data=" "*17000,content_type="application/json",HTTP_IDEMPOTENCY_KEY="large").status_code==413
    assert client.get("/unknown").status_code==404



def test_list_orders_paginates_and_filters_confirmed_orders(client):
    assert client.get("/v1/orders").json() == {"items": [], "next_cursor": None, "has_more": False}
    older = order(client, key="cursor-first").json()["order_id"]
    newer = order(client, key="cursor-second").json()["order_id"]
    page = client.get("/v1/orders", {"limit": 1, "status": "paid", "customer_id": BODY["customer_id"]})
    assert page.status_code == 200
    assert page.json()["has_more"] is True
    assert page.json()["next_cursor"] == newer
    assert [row["order_id"] for row in page.json()["items"]] == [newer]

    page = client.get("/v1/orders", {"limit": 1, "cursor": newer, "status": "paid"})
    assert page.status_code == 200
    assert page.json()["has_more"] is False
    assert page.json()["next_cursor"] is None
    assert [row["order_id"] for row in page.json()["items"]] == [older]
    assert client.get("/v1/orders", {"cursor": "invalid"}).status_code == 422

def test_parallel_same_key_has_one_order(client,inspect):
    with ThreadPoolExecutor(max_workers=8) as executor:
        responses=list(executor.map(lambda _:order(client),range(8)))
    assert all(r.status_code in (200,201,503) for r in responses)
    assert sum(r.status_code==201 for r in responses)==1
    assert order(client).status_code==200
    assert counts(inspect)==(1,1,1,1) and stock(inspect)==(18,0)


def test_parallel_orders_cannot_oversell(client,inspect):
    with ThreadPoolExecutor(max_workers=10) as executor:
        responses=list(executor.map(lambda i:order(client,key=f"parallel-{i}",quantity=3),range(10)))
    assert sum(r.status_code==201 for r in responses)==6,[(r.status_code,r.content) for r in responses]
    assert sum(r.status_code==409 for r in responses)==4
    assert counts(inspect)==(10,10,6,6) and stock(inspect)==(2,0)


@pytest.mark.parametrize("stage,quantity",[("reserved",2),("payment_succeeded",2),("confirmed",2),("payment_failed",27),("released",27)])
def test_lost_checkpoint_after_remote_effect_is_resumed_once(client,inspect,monkeypatch,stage,quantity):
    if quantity==27:
        inspect("UPDATE inventory.stock SET quantity=30 RETURNING quantity")
    original=OrderRepository.advance
    def fail(self,checkout,target,*args,**kwargs):
        if target==stage:
            raise psycopg.OperationalError("private checkpoint failure")
        return original(self,checkout,target,*args,**kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(OrderRepository,"advance",fail)
        first=order(client,quantity=quantity)
    assert first.status_code==503 and b"private checkpoint failure" not in first.content
    if stage in ("payment_succeeded", "payment_failed"):
        assert stock(inspect)==((20,2) if quantity==2 else (30,27))  # Unknown payment outcome must not release stock.
    second=order(client,quantity=quantity)
    assert second.status_code==200,second.content
    assert second.json()["status"]==("paid" if quantity==2 else "payment_failed")
    assert counts(inspect)==(1,1,1,1) and stock(inspect)==((18,0) if quantity==2 else (30,0))


def test_lost_payment_response_never_releases_before_reconciliation(client,inspect,monkeypatch):
    runtime=get_runtime()
    original=runtime.payments.pay
    def lose_response(checkout, correlation_id=None):
        original(checkout, correlation_id)
        raise DependencyUnavailable()
    with monkeypatch.context() as patch:
        patch.setattr(runtime.payments,"pay",lose_response)
        response=order(client)
    assert response.status_code==503 and response.json()["stage"]=="reserved"
    assert counts(inspect)==(1,1,1,1) and stock(inspect)==(20,2)
    assert order(client).json()["status"]=="paid"
    assert counts(inspect)==(1,1,1,1) and stock(inspect)==(18,0)


def test_initial_commit_failure_keeps_order_and_item_atomic(client,platform,inspect):
    with platform["connect"]() as connection:
        connection.execute("""
            CREATE FUNCTION orders.fail_checkout_commit() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'private checkout failure' USING ERRCODE='23514'; END $$;
            CREATE CONSTRAINT TRIGGER test_fail_checkout_commit AFTER INSERT ON orders.checkout_requests
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION orders.fail_checkout_commit();
        """)
        try:
            response=order(client)
            assert response.status_code==500 and b"private checkout failure" not in response.content
            assert counts(inspect)==(0,0,0,0) and stock(inspect)==(20,0)
        finally:
            connection.execute("DROP TRIGGER test_fail_checkout_commit ON orders.checkout_requests; DROP FUNCTION orders.fail_checkout_commit()")
    assert order(client).status_code==201


def test_inventory_restart_after_payment_confirms_without_repaying(client,inspect,platform,monkeypatch):
    runtime=get_runtime()
    original=runtime.inventory.finish
    def stop_before_confirm(checkout,confirm,correlation_id=None):
        platform["stop"]("inventory")
        return original(checkout,confirm,correlation_id)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(runtime.inventory,"finish",stop_before_confirm)
            response=order(client)
        assert response.status_code==503 and response.json()["stage"]=="payment_succeeded"
        assert counts(inspect)==(1,1,1,1) and stock(inspect)==(20,2)
        persisted=client.get(f"/v1/orders/{response.json()['order_id']}").json()
        assert persisted["status"]=="pending" and persisted["retryable"]
    finally:
        platform["start"]("inventory")
    assert order(client).json()["status"]=="paid"
    assert counts(inspect)==(1,1,1,1) and stock(inspect)==(18,0)


def test_payments_stopped_and_restarted_resumes_same_order(client,inspect,platform):
    platform["stop"]("payments")
    try:
        failed=order(client)
        assert failed.status_code==503 and failed.json()["stage"]=="reserved"
        assert counts(inspect)==(1,1,1,0) and stock(inspect)==(20,2)
    finally:
        platform["start"]("payments")
    close_runtime()
    assert order(client).json()["status"]=="paid"
    ids=inspect("""SELECT correlation_id FROM orders.outbox UNION ALL
                   SELECT correlation_id FROM inventory.outbox UNION ALL
                   SELECT correlation_id FROM payments.outbox""")
    assert len(ids)>=6 and len(set(ids))==1
    assert counts(inspect)==(1,1,1,1) and stock(inspect)==(18,0)


def circuit_metric(client,dependency):
    line=f'aquasave_circuit_breaker_open{{dependency="{dependency}"}}'
    return next(float(row.split()[-1]) for row in client.get("/metrics").content.decode().splitlines()
                if row.startswith(line))


def test_inventory_stopped_circuit_opens_and_recovers(client,inspect,platform,caplog):
    runtime=get_runtime()
    assert circuit_metric(client,"inventory")==0
    platform["stop"]("inventory")
    try:
        for _ in range(3):
            assert order(client).status_code==503
        assert runtime.inventory.breaker.failures==3
        assert order(client).status_code==503
        assert counts(inspect)==(1,1,0,0)
        assert circuit_metric(client,"inventory")==1 and circuit_metric(client,"payments")==0
        assert "circuit ouvert vers inventory" in caplog.text
    finally:
        platform["start"]("inventory")
    # Advance only the breaker clock; avoid a wall-clock sleep in the test.
    runtime.inventory.breaker.clock=lambda:runtime.inventory.breaker.open_until+1
    assert order(client).json()["status"]=="paid"
    assert runtime.inventory.breaker.failures==0 and stock(inspect)==(18,0)
    assert circuit_metric(client,"inventory")==0
    assert "circuit referme vers inventory" in caplog.text


def test_circuit_half_open_allows_one_probe():
    clock=[0]
    breaker=CircuitBreaker(clock=lambda:clock[0])
    calls=[]
    def fail():
        calls.append(1)
        raise DependencyUnavailable()
    for _ in range(3):
        with pytest.raises(DependencyUnavailable): breaker.run(fail)
    with pytest.raises(DependencyUnavailable): breaker.run(fail)
    assert len(calls)==3
    clock[0]=6
    started,finish=threading.Event(),threading.Event()
    def probe():
        started.set()
        assert finish.wait(2)
        return "ok"
    with ThreadPoolExecutor(max_workers=1) as executor:
        future=executor.submit(breaker.run,probe)
        assert started.wait(2)
        try:
            with pytest.raises(DependencyUnavailable): breaker.run(fail)
        finally:
            finish.set()
        assert future.result()=="ok"
    assert breaker.failures==0


def test_role_isolation_and_bounded_pool_errors(client,inspect):
    runtime=get_runtime()
    with runtime.pool.connection() as connection:
        assert connection.execute("SELECT current_user").fetchone()["current_user"]=="orders_service"
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("SELECT * FROM payments.payments")
    with ExitStack() as stack:
        for _ in range(5): stack.enter_context(runtime.pool.connection())
        assert order(client).status_code==503
    assert counts(inspect)==(0,0,0,0)


def test_internal_errors_never_expose_sql_or_keys(client,monkeypatch,inspect):
    def fail(*args): raise RuntimeError("private SQL diagnostic")
    monkeypatch.setattr(OrderRepository,"load",fail)
    response=order(client)
    assert response.status_code==500 and b"private SQL diagnostic" not in response.content
    assert counts(inspect)==(0,0,0,0)


def test_openapi_contract(client):
    spec=client.get("/openapi.json").json()
    assert spec["security"] == [{"gatewayJWT": []}]
    assert spec["paths"]["/ready"]["get"]["security"] == []
    assert spec["info"]["title"]=="AquaSave Orders"
    assert spec["paths"]["/v1/orders"]["post"]["parameters"][0]["required"]


def test_paginated_orders(client):
    assert client.get("/v1/orders").json()=={"items":[],"next_cursor":None,"has_more":False}
    ids=[order(client,str(i)).json()["order_id"] for i in range(3)]
    page=client.get("/v1/orders?limit=2&status=paid&customer_id=1").json()
    assert [r["order_id"] for r in page["items"]]==ids[:0:-1]
    assert page["has_more"] and page["next_cursor"]==ids[1]
    tail=client.get("/v1/orders",{"cursor":ids[1],"limit":100}).json()
    assert [r["order_id"] for r in tail["items"]]==ids[:1]
    assert not tail["has_more"] and tail["next_cursor"] is None
    for query in ("status=pending","customer_id=2"):
        assert client.get("/v1/orders?"+query).json()["items"]==[]
    for query in ("cursor=0","limit=101","limit=0","customer_id=-1","cursor=x","status=bad"):
        assert client.get("/v1/orders?"+query).status_code==422


def test_auto_checkout_keeps_decision_across_payment_outage(client, inspect, platform):
    body = {k:v for k,v in BODY.items() if k != "warehouse_id"}
    def send():
        return client.post("/v1/orders", data=json.dumps(body), content_type="application/json",
                           HTTP_IDEMPOTENCY_KEY="auto")
    platform["stop"]("payments")
    try:
        assert send().status_code == 503
    finally:
        platform["start"]("payments")
    close_runtime()
    response = send()
    assert response.status_code == 200 and response.json()["allocation_strategy"] == "SMARTSTOCK"
    assert response.json()["stage"] == "confirmed" and send().json() == response.json()
    assert order(client,"auto").status_code == 409
    assert counts(inspect) == (1,1,1,1)
    assert inspect("SELECT payload->>'allocation_strategy' FROM orders.outbox WHERE event_type='order_confirmed'") == [("SMARTSTOCK",)]
    assert inspect("SELECT count(distinct correlation_id) FROM (SELECT correlation_id FROM orders.outbox UNION ALL SELECT correlation_id FROM payments.outbox UNION ALL SELECT correlation_id FROM inventory.outbox) e") == [(1,)]


def test_customer_ownership_and_idempotence(client, caplog):
    from aquasave_runtime import bearer

    def headers(customer_id):
        return {"HTTP_AUTHORIZATION": bearer(f"customer-{customer_id}", ["customer"], customer_id=customer_id)}

    def buy(customer_id, **changes):
        body = {**BODY, "customer_id": customer_id, "warehouse_id": None, **changes}
        return client.post("/v1/orders", data=json.dumps(body), content_type="application/json",
                           HTTP_IDEMPOTENCY_KEY="identical-client-key", **headers(customer_id))

    owned = buy(1)
    assert owned.status_code == 201, owned.content
    order_id = owned.json()["order_id"]
    assert buy(1).json()["order_id"] == order_id
    assert buy(1, warehouse_id=1).status_code == 403
    assert client.get(f"/v1/orders/{order_id}", **headers(1)).status_code == 200
    with caplog.at_level("WARNING", logger="aquasave.auth"):
        assert client.get(f"/v1/orders/{order_id}", **headers(2)).status_code == 403
    assert f"sub=customer-2 method=GET path=/v1/orders/{order_id} status=403" in caplog.text
    assert client.get("/v1/orders/999999", **headers(2)).status_code == 404
    assert client.get("/v1/orders?customer_id=1", **headers(2)).status_code == 403
    assert client.get("/v1/orders", **headers(2)).json()["items"] == []
    forged = client.post("/v1/orders", data=json.dumps(BODY), content_type="application/json",
                         HTTP_IDEMPOTENCY_KEY="forged-owner", **headers(2))
    assert forged.status_code == 403
    deduced = client.post("/v1/orders", data=json.dumps({k: v for k, v in BODY.items() if k != "customer_id"} | {"warehouse_id": None}),
                          content_type="application/json", HTTP_IDEMPOTENCY_KEY="deduced-owner", **headers(1))
    assert deduced.status_code == 201, deduced.content
    assert deduced.json()["order_id"] in {item["order_id"] for item in client.get("/v1/orders", **headers(1)).json()["items"]}
    staff = client.post("/v1/orders", data=json.dumps({k: v for k, v in BODY.items() if k != "customer_id"}),
                        content_type="application/json", HTTP_IDEMPOTENCY_KEY="staff-without-customer")
    assert staff.status_code == 422
    missing = {"HTTP_AUTHORIZATION": bearer("customer-without-id", ["customer"])}
    assert client.get("/v1/orders", **missing).status_code == 403


def test_admin_advances_a_paid_order_through_the_outbox(client, inspect):
    from aquasave_runtime import bearer

    def advance(order_id, status, role="admin"):
        return client.post(f"/v1/orders/{order_id}/status", data=json.dumps({"status": status}),
                           content_type="application/json", HTTP_AUTHORIZATION=bearer("tests", [role]))

    paid = order(client).json()
    failed = order(client, key="declined", quantity=27)
    assert advance(paid["order_id"], "shipped").status_code == 409
    for status in ("preparing", "shipped", "delivered"):
        response = advance(paid["order_id"], status)
        assert response.status_code == 200 and response.json()["status"] == status
    # Rejouée, la dernière demande ne publie rien de plus.
    assert advance(paid["order_id"], "delivered").status_code == 200
    assert inspect("""SELECT payload->>'previous_status', payload->>'status' FROM orders.outbox
                      WHERE event_type='order_status_changed' ORDER BY event_time""") == [
        ("paid", "preparing"), ("preparing", "shipped"), ("shipped", "delivered")]
    assert advance(paid["order_id"], "preparing", role="logistics").status_code == 403
    assert advance(paid["order_id"], "preparing", role="analyst").status_code == 403
    if failed.status_code == 201:
        assert advance(failed.json()["order_id"], "preparing").status_code == 409
    assert advance(999999, "preparing").status_code == 404
    assert advance(paid["order_id"], "cancelled").status_code == 422


def test_registration_creates_customer_then_account_and_checkout(client, inspect, monkeypatch):
    from aquasave_runtime import bearer
    from orders.clients.business import AccountExists

    accounts = {}

    def create_customer(username, password, customer_id):
        if username in accounts:
            raise AccountExists()
        accounts[username] = customer_id

    monkeypatch.setattr(get_runtime().auth, "create_customer", create_customer)

    def register(body):
        return client.post("/v1/customers", data=json.dumps(body), content_type="application/json")

    registration = {"username": "nouveau-client", "password": "un-mot-de-passe-de-test", "email": "new@example.invalid"}
    assert register(registration | {"role": "admin"}).status_code == 422
    created = register(registration)
    assert created.status_code == 201, created.content
    customer_id = created.json()["customer_id"]
    assert accounts == {"nouveau-client": customer_id}
    assert register(registration).status_code == 409
    # Auth refuse le compte : la fiche client écrite juste avant est annulée avec la transaction.
    before = inspect("SELECT count(*) FROM orders.customers")[0]
    assert register(registration | {"email": "other@example.invalid"}).status_code == 409
    assert inspect("SELECT count(*) FROM orders.customers")[0] == before

    authenticated = {"HTTP_AUTHORIZATION": bearer(registration["username"], ["customer"], customer_id=customer_id)}
    checkout = client.post("/v1/orders", data=json.dumps(BODY | {"customer_id": customer_id, "warehouse_id": None}),
                           content_type="application/json", HTTP_IDEMPOTENCY_KEY="signup-checkout", **authenticated)
    assert checkout.status_code == 201 and checkout.json()["status"] == "paid"
    assert client.get("/v1/orders", **authenticated).json()["items"][0]["order_id"] == checkout.json()["order_id"]
