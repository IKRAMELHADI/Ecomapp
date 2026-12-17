import json
import os
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
import jwt

from services.gateway.app import UPSTREAMS, create_app
from services.security import AUDIENCE, ISSUER, Principal, issue_token, password_verifier


TEST_KEY = "gateway-test-signing-key-only-for-tests-123"
MUTATION = "mutation Write { alias: archiveProduct(product_id: 1) { active } }"
QUERY = "query Read { products { product_id } }"


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.upstream_requests = []
        self.enterContext(patch.dict(os.environ, {
            "AQUASAVE_JWT_SECRET": TEST_KEY,
            "AQUASAVE_ACCOUNTS": json.dumps({"ikram": {
                "role": "catalog_manager", "password": password_verifier("test-password-only"),
            }}),
            "GATEWAY_WINDOW_SECONDS": "60",
            "GATEWAY_API_LIMIT": "12",
            "GATEWAY_LOGIN_LIMIT": "2",
            "CATALOG_API_URL": "http://catalog.test",
            "ORDERS_API_URL": "http://orders.test",
            "INVENTORY_API_URL": "http://inventory.test",
            "PAYMENTS_API_URL": "http://payments.test",
            "DASHBOARD_API_URL": "http://dashboard.test",
        }))
        transport = httpx.MockTransport(self.upstream)
        self.client = self.enterContext(TestClient(create_app(transport)))

    def upstream(self, request):
        self.upstream_requests.append(request)
        if request.url.path.startswith("/internal/customer/"):
            return httpx.Response(201 if request.url.path.endswith("/register") else 200, json={"customer_id": 42})
        if request.url.path == "/v1/dashboard/alerts":
            return httpx.Response(200, json=self.alerts_payload)
        return httpx.Response(200, json={"accepted": True})

    @staticmethod
    def headers(role, subject="account"):
        if role in {"viewer", "order_operator", "payment_operator", "logistics_operator", "orders_service"}:
            now = int(time.time())
            claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "orders" if role == "orders_service" else subject,
                      "role": role, "roles": ["logistics" if role == "logistics_operator" else role],
                      "iat": now, "exp": now + 900}
            token = jwt.encode(claims, TEST_KEY, algorithm="HS256")
        else:
            token = issue_token(Principal(subject, role, 42 if role == "customer" else None))
        return {"Authorization": f"Bearer {token}"}

    def test_login_signature_claims_and_quota(self):
        response = self.client.post("/auth/token", json={"username": "ikram", "password": "test-password-only"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        body = response.json()
        claims = jwt.decode(body["access_token"], TEST_KEY, algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE)
        self.assertEqual((claims["sub"], claims["roles"], claims["exp"] - claims["iat"]), ("ikram", ["catalog_manager"], 900))
        self.assertNotIn("role", claims)
        failure = self.client.post("/auth/token", json={"username": "ikram", "password": "wrong"})
        self.assertEqual(failure.status_code, 401)
        self.assertEqual(failure.headers["www-authenticate"], "Bearer")
        limited = self.client.post("/auth/token", json={"username": "ikram", "password": "wrong"})
        self.assertEqual(limited.status_code, 429)
        self.assertGreater(int(limited.headers["retry-after"]), 0)
        self.assertEqual(self.client.get("/health").status_code, 200)

    def test_recommendations_accept_anonymous_visitors(self):
        path = "/v1/recommendations?limit=4"
        self.assertEqual(self.client.get(path).status_code, 200)
        upstream = self.upstream_requests[-1]
        self.assertEqual((upstream.url.host, upstream.url.params["limit"]), ("dashboard.test", "4"))
        self.assertNotIn("authorization", upstream.headers)
        self.assertEqual(self.client.get(path, headers={"Authorization": "Bearer invalid"}).status_code, 401)
        self.assertEqual(len(self.upstream_requests), 1)

    def test_dashboard_alerts_preserves_both_sources_and_query(self):
        data = {"alerts": [], "sources": {"pics": {"status": "ok"}, "stock": {"status": "indisponible"}}}
        headers = self.headers("catalog_manager")
        with patch.object(self, "alerts_payload", data, create=True):
            response = self.client.get("/v1/dashboard/alerts", params={"limit": 4}, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), data)
        upstream = self.upstream_requests[-1]
        self.assertEqual((upstream.url.host, upstream.url.params["limit"]), ("dashboard.test", "4"))
        self.assertEqual(upstream.headers["authorization"], headers["Authorization"])

    def test_orders_pagination_and_filters_are_forwarded(self):
        params = {"cursor": "42", "limit": "10", "status": "paid", "customer_id": "1"}
        response = self.client.get("/v1/orders", params=params, headers=self.headers("order_operator"))
        self.assertEqual(response.status_code, 200)
        upstream = self.upstream_requests[-1].url
        self.assertEqual((upstream.host, upstream.path), ("orders.test", "/v1/orders"))
        self.assertEqual(dict(upstream.params), params)

    def test_versioned_graphql_alias_enforces_the_same_policy(self):
        read = self.client.post("/v1/graphql", json={"query": QUERY})
        self.assertEqual(read.status_code, 200)
        self.assertEqual(self.upstream_requests[-1].url.path, "/graphql")
        write = self.client.post("/v1/graphql", json={"query": MUTATION})
        self.assertEqual(write.status_code, 401)
        self.assertEqual(len(self.upstream_requests), 1)

    def test_mutation_requires_scope_at_gateway(self):
        for role, expected in ((None, 401), ("viewer", 403), ("orders_service", 403)):
            headers = self.headers(role) if role else {}
            response = self.client.post("/graphql", json={"query": MUTATION}, headers=headers)
            self.assertEqual(response.status_code, expected)
        self.assertEqual(len(self.upstream_requests), 0)
        headers = self.headers("catalog_manager")
        response = self.client.post("/graphql", json={"query": MUTATION}, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.upstream_requests[0].url, "http://catalog.test/graphql")
        self.assertEqual(self.upstream_requests[0].headers["authorization"], headers["Authorization"])

    def test_invalid_signature_expiry_audience_and_algorithm(self):
        now = int(time.time())
        claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "account", "roles": ["catalog_manager"],
                  "iat": now, "exp": now + 60}
        tokens = [
            jwt.encode(claims, "incorrect-test-secret-with-many-characters", algorithm="HS256"),
            jwt.encode(claims | {"iat": now - 61, "exp": now - 1}, TEST_KEY, algorithm="HS256"),
            jwt.encode(claims | {"aud": "another-api"}, TEST_KEY, algorithm="HS256"),
            jwt.encode(claims | {"exp": now + 901}, TEST_KEY, algorithm="HS256"),
            jwt.encode(claims, TEST_KEY, algorithm="HS512"),
        ]
        for token in tokens:
            response = self.client.post("/graphql", json={"query": MUTATION},
                                        headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(response.status_code, 401)
        self.assertEqual(self.upstream_requests, [])

    def test_graphql_public_reads_and_operation_selection(self):
        query = QUERY + "\n" + MUTATION
        self.assertEqual(self.client.get("/graphql", params={"query": QUERY}).status_code, 200)
        self.assertEqual(self.client.post("/graphql", json={"query": query, "operationName": "Read"}).status_code, 200)
        self.assertEqual(self.client.post("/graphql", json={"query": query, "operationName": "Write"}).status_code, 401)
        self.assertEqual(self.client.post("/graphql", json={"query": query}).status_code, 400)
        self.assertEqual(self.client.post("/graphql", json=[{"query": MUTATION}]).status_code, 400)
        self.assertEqual(self.client.get("/graphql", params={"query": MUTATION}).status_code, 405)
        self.assertEqual(len(self.upstream_requests), 2)

    def test_rest_routes_scopes_and_forwarding(self):
        denied = self.client.get("/v1/orders")
        self.assertEqual(denied.status_code, 401)
        denied = self.client.get("/v1/orders", headers=self.headers("orders_service"))
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.client.get("/v1/orders/42", headers=self.headers("order_operator")).status_code, 200)
        self.assertEqual(self.client.get("/v1/inventory/42", headers=self.headers("orders_service")).status_code, 200)
        self.assertEqual(self.client.post("/v1/payments", headers={
            **self.headers("orders_service"), "Idempotency-Key": "order-42", "X-Role": "admin",
        }, json={"order_id": 42}).status_code, 200)
        self.assertEqual(self.client.get("/v1/payments/42",
                                         headers=self.headers("orders_service")).status_code, 403)
        self.assertEqual(self.client.get("/v1/internal").status_code, 404)
        self.assertEqual([str(request.url) for request in self.upstream_requests], [
            "http://orders.test/v1/orders/42", "http://inventory.test/v1/inventory?product_id=42",
            "http://payments.test/v1/payments",
        ])
        payment = self.upstream_requests[2]
        self.assertEqual(payment.headers["idempotency-key"], "order-42")
        self.assertNotIn("x-role", payment.headers)
        self.assertEqual(json.loads(payment.content), {"order_id": 42})

    def test_confirmed_ameni_routes_ports_and_payment_bounds(self):
        for service, port in (("orders", 8083), ("inventory", 8081), ("payments", 8082)):
            self.assertEqual(UPSTREAMS[service][1], f"http://127.0.0.1:{port}")

        payments = self.headers("payment_operator")
        for identifier in ("0", "2147483648", "12345678901234567890"):
            self.assertEqual(self.client.get(f"/v1/payments/{identifier}", headers=payments).status_code, 422)
        self.assertEqual(self.client.get("/v1/payments/2147483647", headers=payments).status_code, 200)
        stock = self.client.get("/v1/inventory", params={"product_id": "1022"},
                                headers=self.headers("order_operator"))
        self.assertEqual(stock.status_code, 200)
        body = {"warehouse_id": 1, "quantity": 8, "expected_quantity": 6}
        self.assertEqual(self.client.put("/v1/inventory/1022", json=body,
                                        headers=self.headers("orders_service")).status_code, 403)
        update = self.client.put("/v1/inventory/1022", json=body, headers=self.headers("logistics_operator"))
        self.assertEqual(update.status_code, 200)
        path = "/v1/reservations/2f176bca-47dc-4bfc-a479-ded942bfadbd/confirm"
        self.assertEqual(self.client.post(path, headers=self.headers("orders_service")).status_code, 200)
        self.assertEqual([str(request.url) for request in self.upstream_requests], [
            "http://payments.test/v1/payments/2147483647",
            "http://inventory.test/v1/inventory?product_id=1022",
            "http://inventory.test/v1/inventory/1022",
            "http://inventory.test" + path,
        ])
        self.assertEqual(json.loads(self.upstream_requests[2].content), body)

    def test_inventory_permissions_separate_stock_management_and_reservations(self):
        self.client.app.state.api_limit.limit = 100
        reservation = "/v1/reservations/2f176bca-47dc-4bfc-a479-ded942bfadbd"
        requests = [
            ("GET", "/v1/inventory"),
            ("PUT", "/v1/inventory/42"),
            ("POST", "/v1/reservations"),
            ("POST", reservation + "/confirm"),
            ("POST", reservation + "/release"),
        ]
        expected = {
            "admin": (200, 200, 200, 200, 200),
            "logistics_operator": (200, 200, 403, 403, 403),
            "order_operator": (200, 403, 403, 403, 403),
            "analyst": (200, 403, 403, 403, 403),
            "orders_service": (200, 403, 200, 200, 200),
            "viewer": (403, 403, 403, 403, 403),
            "customer": (403, 403, 403, 403, 403),
        }
        for role, statuses in expected.items():
            for (method, path), status in zip(requests, statuses, strict=True):
                with self.subTest(role=role, method=method, path=path):
                    response = self.client.request(method, path, headers=self.headers(role))
                    self.assertEqual(response.status_code, status)

    def test_service_identities_are_bound_to_subject_and_routes(self):
        self.client.app.state.api_limit.limit = 20
        dashboard = self.headers("service_account", "dashboard")
        orders = self.headers("service_account", "orders")
        claims = jwt.decode(dashboard["Authorization"].split()[1], TEST_KEY,
                            algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE)
        self.assertEqual(claims["roles"], ["service_account"])
        self.assertNotIn("role", claims)
        self.assertEqual(claims["exp"] - claims["iat"], 60)
        self.assertEqual(self.client.get("/v1/inventory", headers=dashboard).status_code, 200)
        for method, path in (("PUT", "/v1/inventory/42"), ("GET", "/v1/warehouses"),
                             ("POST", "/v1/reservations"), ("GET", "/v1/inventory/42")):
            self.assertEqual(self.client.request(method, path, headers=dashboard).status_code, 403)
        self.assertEqual(self.client.post("/v1/reservations", headers=orders).status_code, 200)
        self.assertEqual(self.client.post("/v1/payments", headers=orders).status_code, 200)
        self.assertEqual(self.client.post("/v1/orders", headers=orders).status_code, 403)
        self.assertEqual(self.client.get("/v1/warehouses", headers=orders).status_code, 403)
        self.assertEqual(self.client.put("/v1/inventory/42", headers=orders).status_code, 403)
        for override in ({"sub": "unknown"}, {"exp": claims["iat"] + 61}, {"roles": ["service_account", "admin"]},
                         {"role": "orders_service"}):
            token = jwt.encode(claims | override, TEST_KEY, algorithm="HS256")
            response = self.client.get("/v1/inventory", headers={"Authorization": "Bearer " + token})
            self.assertEqual(response.status_code, 401)

    def test_dashboard_date_and_warehouse_routes(self):
        analyst = self.headers("analyst")
        self.assertEqual(self.client.post("/v1/orders", headers=analyst).status_code, 403)
        self.assertEqual(self.client.get("/v1/dashboard/summary?date=2026-12-13", headers=analyst).status_code, 200)
        self.assertEqual(self.upstream_requests[-1].url.params["date"], "2026-12-13")
        self.assertEqual(self.client.get("/v1/dashboard/warehouses", headers=analyst).status_code, 200)
        self.assertEqual(self.upstream_requests[-1].url.host, "dashboard.test")
        self.assertEqual(self.client.get("/v1/warehouses", headers=analyst).status_code, 200)
        self.assertEqual(self.upstream_requests[-1].url.host, "inventory.test")

    def test_legacy_user_accounts_do_not_gain_privileges(self):
        verifier = password_verifier("test-password-only")
        accounts = {role: {"role": role, "password": verifier}
                    for role in ("order_operator", "payment_operator", "logistics_operator")}
        self.client.app.state.login_limit.limit = 4
        with patch.dict(os.environ, {"AQUASAVE_ACCOUNTS": json.dumps(accounts)}):
            for role in ("order_operator", "payment_operator"):
                response = self.client.post("/v1/auth/login", json={"username": role, "password": "test-password-only"})
                self.assertEqual(response.status_code, 403)
            response = self.client.post("/v1/auth/login", json={
                "username": "logistics_operator", "password": "test-password-only",
            })
        response.raise_for_status()
        body = response.json()
        self.assertEqual(body["roles"], ["logistics"])
        headers = {"Authorization": "Bearer " + body["access_token"]}
        self.assertEqual(self.client.get("/v1/inventory", headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/v1/orders", headers=headers).status_code, 403)

    def test_customer_profile_and_orders_route(self):
        headers = self.headers("customer", "client-recette")
        self.assertEqual(self.client.get("/auth/me").status_code, 401)
        self.assertEqual(self.client.get("/auth/me", headers=headers).json(), {
            "username": "client-recette", "role": "customer", "customer_id": 42,
        })
        self.assertEqual(self.client.get("/v1/orders", headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/v1/inventory", headers=headers).status_code, 403)

    def test_public_registration_provisions_only_customer(self):
        self.client.app.state.login_limit.limit = 10
        registration = {"username": "client-demo", "email": "client@example.invalid", "password": "un-secret-de-test"}
        rejected = self.client.post("/auth/register", json=registration | {"role": "admin"})
        self.assertEqual(rejected.status_code, 422)
        self.assertEqual(len(self.upstream_requests), 0)
        created = self.client.post("/auth/register", json=registration)
        self.assertEqual((created.status_code, created.json()["role"]), (201, "customer"))
        upstream = self.upstream_requests[-1]
        token = upstream.headers["Authorization"].split()[1]
        claims = jwt.decode(token, TEST_KEY, algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE)
        self.assertEqual((claims["sub"], claims["roles"]), ("gateway-customer-auth", ["service_account"]))
        self.assertEqual(claims["exp"] - claims["iat"], 30)
        login = self.client.post("/auth/token", json={"username": registration["username"], "password": registration["password"]})
        self.assertEqual(login.status_code, 200)
        customer = jwt.decode(login.json()["access_token"], TEST_KEY, algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE)
        self.assertEqual((customer["roles"], customer["customer_id"]), (["customer"], 42))

    def test_api_quota_limits_anonymous_reads(self):
        for _ in range(12):
            response = self.client.post("/graphql", json={"query": QUERY})
            self.assertEqual(response.status_code, 200)
        response = self.client.post("/graphql", json={"query": QUERY})
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response.headers["retry-after"]), 0)
        self.assertEqual(len(self.upstream_requests), 12)
