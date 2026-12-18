from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import socket
import time

from fastapi.testclient import TestClient
import psycopg
import pytest

from payments.config import Settings
from payments.main import create_app
from payments.repositories.payment import PaymentRepository
from conftest import script


def pay(client, amount=1500, order=900, key="payment-900", **fields):
    return client.post("/v1/payments", headers={"Idempotency-Key": key},
                       json={"order_id": order, "amount_cents": amount, "currency": "EUR", **fields})


@pytest.mark.parametrize("amount,status,reason", [
    (1, "succeeded", None), (19999, "succeeded", None), (20000, "succeeded", None),
    (20001, "failed", "amount_exceeds_limit"), (2147483647, "failed", "amount_exceeds_limit")])
def test_threshold_and_persisted_result(client, count, amount, status, reason):
    response = pay(client, amount=amount)
    assert response.status_code == 201
    payment = response.json()
    assert payment["status"] == status and payment["decline_reason"] == reason
    assert payment["amount_cents"] == amount and payment["currency"] == "EUR"
    assert "idempotency_key" not in payment
    read = client.get(f"/v1/payments/{payment['id']}")
    assert read.status_code == 200 and read.json() == payment
    assert count() == 1


@pytest.mark.parametrize("token,amount,status,reason", [
    ("demo_card_accepted", 20000, "succeeded", None), ("demo_card_accepted", 20001, "failed", "amount_exceeds_limit"),
    ("demo_card_declined", 1500, "failed", "demo_declined"), ("demo_card_declined", 20001, "failed", "amount_exceeds_limit")])
def test_demo_card_keeps_the_200_euro_limit(client, postgres, token, amount, status, reason):
    payment = pay(client, amount=amount, demo_token=token).json()
    assert payment["status"] == status
    with postgres["connect"]() as connection:
        # L'Outbox n'est pas vidée entre les tests : seule la dernière ligne concerne ce paiement.
        assert connection.execute("SELECT payload->>'reason' FROM payments.outbox ORDER BY event_time DESC LIMIT 1"
                                  ).fetchone() == (reason,)


@pytest.mark.parametrize("amount", [1500, 20001])
def test_replay_of_accepted_and_declined_payment(client, count, amount):
    first = pay(client, amount=amount)
    second = pay(client, amount=amount)
    assert first.status_code == 201 and second.status_code == 200
    assert first.json() == second.json() and count() == 1


@pytest.mark.parametrize("change", [{"amount_cents": 1501}, {"order_id": 901}])
def test_same_key_with_changed_request_is_409(client, count, change):
    initial = pay(client)
    body = {"order_id": 900, "amount_cents": 1500, "currency": "EUR", **change}
    response = client.post("/v1/payments", headers={"Idempotency-Key": "payment-900"}, json=body)
    assert response.status_code == 409 and count() == 1
    assert client.get(f"/v1/payments/{initial.json()['id']}").json() == initial.json()


def test_new_key_cannot_charge_same_order_twice(client, count):
    first = pay(client)
    assert first.status_code == 201
    assert pay(client, key="another-key").status_code == 409
    assert count() == 1


def test_decline_does_not_prevent_later_valid_attempt_with_new_key(client, count):
    assert pay(client, amount=20001).json()["status"] == "failed"
    assert pay(client, amount=20000, key="corrected-amount").json()["status"] == "succeeded"
    assert count() == 2


@pytest.mark.parametrize("body", [
    {}, None, [], {"order_id": 1},
    {"order_id": 0, "amount_cents": 100, "currency": "EUR"},
    {"order_id": -1, "amount_cents": 100, "currency": "EUR"},
    {"order_id": True, "amount_cents": 100, "currency": "EUR"},
    {"order_id": "1", "amount_cents": 100, "currency": "EUR"},
    {"order_id": 2147483648, "amount_cents": 100, "currency": "EUR"},
    {"order_id": 1, "amount_cents": 0, "currency": "EUR"},
    {"order_id": 1, "amount_cents": -1, "currency": "EUR"},
    {"order_id": 1, "amount_cents": 1.5, "currency": "EUR"},
    {"order_id": 1, "amount_cents": 1.0, "currency": "EUR"},
    {"order_id": 1, "amount_cents": "100", "currency": "EUR"},
    {"order_id": 1, "amount_cents": True, "currency": "EUR"},
    {"order_id": 1, "amount_cents": None, "currency": "EUR"},
    {"order_id": 1, "amount_cents": 2147483648, "currency": "EUR"},
    {"order_id": 1, "amount_cents": 100},
    {"order_id": 1, "amount_cents": 100, "currency": "BRL"},
    {"order_id": 1, "amount_cents": 100, "currency": "USD"},
    {"order_id": 1, "amount_cents": 100, "currency": "eur"},
    {"order_id": 1, "amount_cents": 100, "currency": "EUR", "status": "succeeded"}])
def test_invalid_bodies_are_422_without_writes(client, count, body):
    response = client.post("/v1/payments", headers={"Idempotency-Key": "invalid"}, json=body)
    assert response.status_code == 422 and count() == 0
    assert response.headers["content-type"].startswith("application/problem+json")


@pytest.mark.parametrize("key", [None, "", "two words", "x" * 201])
def test_invalid_key_is_422_without_echoing_it(client, count, key):
    headers = {} if key is None else {"Idempotency-Key": key}
    response = client.post("/v1/payments", headers=headers,
                           json={"order_id": 1, "amount_cents": 100, "currency": "EUR"})
    assert response.status_code == 422 and count() == 0
    if key:
        assert key not in response.text


@pytest.mark.parametrize("body", [b"", b"{", b'{"private":"not-for-error-responses"}'])
def test_malformed_or_wrong_body_does_not_leak_input(client, count, body):
    response = client.post("/v1/payments", content=body,
                           headers={"Content-Type": "application/json", "Idempotency-Key": "invalid"})
    assert response.status_code == 422 and count() == 0
    assert "not-for-error-responses" not in response.text


@pytest.mark.parametrize("payment_id", ["0", "-1", "abc", "1.5", "2147483648"])
def test_invalid_payment_id_is_422(client, payment_id):
    assert client.get(f"/v1/payments/{payment_id}").status_code == 422


def test_missing_payment_is_404(client):
    assert client.get("/v1/payments/999").status_code == 404


def test_unknown_route_and_wrong_method_keep_http_semantics(client):
    assert client.get("/unknown").status_code == 404
    response = client.get("/v1/payments")
    assert response.status_code == 405 and "POST" in response.headers["allow"]


def test_parallel_same_key_has_one_payment(client, count):
    with ThreadPoolExecutor(max_workers=12) as executor:
        responses = list(executor.map(lambda _: pay(client), range(12)))
    assert sum(r.status_code == 201 for r in responses) == 1
    assert sum(r.status_code == 200 for r in responses) == 11
    assert len({r.json()["id"] for r in responses}) == count() == 1


def test_parallel_different_keys_cannot_charge_one_order_twice(client, count):
    with ThreadPoolExecutor(max_workers=12) as executor:
        responses = list(executor.map(lambda i: pay(client, key=f"parallel-{i}"), range(12)))
    assert sum(r.status_code == 201 for r in responses) == 1
    assert sum(r.status_code == 409 for r in responses) == 11
    assert count() == 1


def test_parallel_same_key_different_orders_has_one_winner(client, count):
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda order: pay(client, order=order), [900, 901]))
    assert sorted(r.status_code for r in responses) == [201, 409] and count() == 1


def test_parallel_different_orders_all_succeed(client, count):
    with ThreadPoolExecutor(max_workers=12) as executor:
        responses = list(executor.map(lambda i: pay(client, order=i + 1, key=f"order-{i}"), range(12)))
    assert all(r.status_code == 201 for r in responses) and count() == 12


def test_declined_payments_are_idempotent_under_concurrency(client, count):
    with ThreadPoolExecutor(max_workers=8) as executor:
        responses = list(executor.map(lambda _: pay(client, amount=20001), range(8)))
    assert sum(r.status_code == 201 for r in responses) == 1
    assert sum(r.status_code == 200 for r in responses) == 7
    assert all(r.json()["status"] == "failed" for r in responses) and count() == 1


def test_service_role_is_isolated(client, app):
    with app.state.pool.connection() as connection:
        assert connection.execute("SELECT current_user").fetchone()["current_user"] == "payments_service"
    for table in ("inventory.stock", "orders.orders", "auth.users"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with app.state.pool.connection() as connection:
                connection.execute(f"SELECT * FROM {table}")


def test_get_uses_read_only_transaction(client, monkeypatch):
    payment = pay(client).json()
    original = PaymentRepository.by_id

    def read_only(self, payment_id):
        assert self.connection.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"] == "on"
        return original(self, payment_id)

    monkeypatch.setattr(PaymentRepository, "by_id", read_only)
    assert client.get(f"/v1/payments/{payment['id']}").status_code == 200


def test_database_failure_after_insert_rolls_back_and_retry_works(client, count, monkeypatch):
    original = PaymentRepository.insert

    def fail_after_insert(self, *args):
        original(self, *args)
        self.connection.execute("SELECT 1 / 0")

    with monkeypatch.context() as patch:
        patch.setattr(PaymentRepository, "insert", fail_after_insert)
        response = pay(client)
    assert response.status_code == 500 and count() == 0
    assert "SELECT" not in response.text and "division" not in response.text
    assert pay(client).status_code == 201 and count() == 1


def test_commit_failure_is_not_reported_as_success(client, postgres, count):
    with postgres["connect"]() as connection:
        connection.execute("""
            CREATE FUNCTION payments.fail_commit() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'private commit failure' USING ERRCODE='23514'; END $$;
            CREATE CONSTRAINT TRIGGER test_fail_commit AFTER INSERT ON payments.payments
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION payments.fail_commit();
        """)
        try:
            response = pay(client)
            assert response.status_code == 500 and count() == 0
            assert "private commit failure" not in response.text
        finally:
            connection.execute("DROP TRIGGER test_fail_commit ON payments.payments; DROP FUNCTION payments.fail_commit()")
    assert pay(client).status_code == 201 and count() == 1


def test_permission_error_is_503_and_recovers(client, postgres, count):
    payment_id = pay(client).json()["id"]
    with postgres["connect"]() as connection:
        connection.execute("REVOKE SELECT ON payments.payments FROM payments_service")
        try:
            response = client.get(f"/v1/payments/{payment_id}")
            assert response.status_code == 503
            assert "SELECT" not in response.text and "payments.payments" not in response.text
        finally:
            connection.execute("GRANT SELECT ON payments.payments TO payments_service")
    assert client.get(f"/v1/payments/{payment_id}").status_code == 200 and count() == 1


def test_pool_timeout_is_bounded_and_recovers(client, app):
    with ExitStack() as stack:
        for _ in range(5):
            stack.enter_context(app.state.pool.connection())
        started = time.monotonic()
        assert client.get("/v1/payments/999").status_code == 503
        assert time.monotonic() - started < 6
    assert client.get("/v1/payments/999").status_code == 404


def test_unavailable_database_is_503_without_credentials():
    # Reserve an unlistened local port for a deterministic refused connection.
    with socket.socket() as blocked:
        blocked.bind(("127.0.0.1", 0))
        settings = Settings(password="private-test-password", port=blocked.getsockname()[1])
        with TestClient(create_app(settings), raise_server_exceptions=False) as local:
            from aquasave_runtime import bearer
            response = local.get("/v1/payments/1", headers={"Authorization":bearer("tests",["admin"])})
    assert response.status_code == 503 and "private-test-password" not in response.text


def test_unexpected_error_is_generic_500(client, monkeypatch):
    def fail(*args):
        raise RuntimeError("private-internal-diagnostic")
    monkeypatch.setattr(PaymentRepository, "by_key", fail)
    response = pay(client)
    assert response.status_code == 500 and "private-internal-diagnostic" not in response.text


def test_configuration_never_uses_owner_or_prints_password():
    with pytest.raises(ValueError):
        Settings(password="secret", user="aquasave")
    with pytest.raises(ValueError):
        Settings(password="")
    assert "secret" not in repr(Settings(password="secret"))


def test_brl_history_keeps_multiple_payments_per_order(client, postgres, count):
    with postgres["connect"]() as connection:
        for key in ("olist-1", "olist-2"):
            connection.execute("""INSERT INTO payments.payments(order_id,amount_cents,currency,status,idempotency_key)
                                  VALUES (900,100,'BRL','succeeded',%s)""", (key,))
    assert count() == 2
    assert client.get("/v1/payments/1").json()["currency"] == "BRL"
    assert pay(client).status_code == 201


def test_currency_migration_is_repeatable_and_blocks_unqualified_history(postgres):
    name = "aquasave_currency_migration_test"
    with postgres["connect"]() as connection:
        connection.execute(f"CREATE DATABASE {name}")
    try:
        with postgres["connect"](name) as connection:
            connection.execute(script("00_schema_snapshot.sql"))
            connection.execute("INSERT INTO payments.payments(order_id,amount_cents,status) VALUES (900,100,'succeeded')")
            with pytest.raises(psycopg.errors.RaiseException, match="qualify historical currencies"):
                connection.execute(script("06_payments_currency.sql"))
            connection.execute("ROLLBACK")
            assert connection.execute("""SELECT count(*) FROM information_schema.columns
                WHERE table_schema='payments' AND table_name='payments' AND column_name='currency'""").fetchone()[0] == 0
            connection.execute("ALTER TABLE payments.payments ADD COLUMN currency TEXT; UPDATE payments.payments SET currency='BRL'")
            connection.execute(script("06_payments_currency.sql"))
            connection.execute(script("06_payments_currency.sql"))
            assert connection.execute("SELECT currency,amount_cents FROM payments.payments").fetchone() == ("BRL", 100)
    finally:
        with postgres["connect"]() as connection:
            connection.execute(f"DROP DATABASE {name} WITH (FORCE)")


def test_openapi_documents_threshold_currency_and_idempotency(client):
    spec = client.get("/openapi.json").json()
    assert spec["security"] == [{"gatewayJWT": []}]
    assert spec["paths"]["/ready"]["get"]["security"] == []
    route = spec["paths"]["/v1/payments"]["post"]
    assert "20000" in route["description"]
    assert any(p["name"] == "Idempotency-Key" and p["required"] for p in route["parameters"])
    assert {"200", "201", "409", "422", "500", "503"} <= route["responses"].keys()
    assert "application/problem+json" in route["responses"]["422"]["content"]
    request = spec["components"]["schemas"]["CreatePaymentRequest"]
    assert request["additionalProperties"] is False
    assert request["properties"]["currency"]["const"] == "EUR"
