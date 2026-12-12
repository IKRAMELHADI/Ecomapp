import json
import os
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
import jwt

from services.gateway.app import create_app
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
        }))
        transport = httpx.MockTransport(self.upstream)
        self.client = self.enterContext(TestClient(create_app(transport)))

    def upstream(self, request):
        self.upstream_requests.append(request)
        return httpx.Response(200, json={"accepted": True})

    @staticmethod
    def headers(role):
        return {"Authorization": f"Bearer {issue_token(Principal('account', role))}"}

    def test_login_signature_claims_and_quota(self):
        response = self.client.post("/auth/token", json={"username": "ikram", "password": "test-password-only"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        body = response.json()
        claims = jwt.decode(body["access_token"], TEST_KEY, algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE)
        self.assertEqual((claims["sub"], claims["role"], claims["exp"] - claims["iat"]), ("ikram", "catalog_manager", 900))
        failure = self.client.post("/auth/token", json={"username": "ikram", "password": "wrong"})
        self.assertEqual(failure.status_code, 401)
        self.assertEqual(failure.headers["www-authenticate"], "Bearer")
        limited = self.client.post("/auth/token", json={"username": "ikram", "password": "wrong"})
        self.assertEqual(limited.status_code, 429)
        self.assertGreater(int(limited.headers["retry-after"]), 0)
        self.assertEqual(self.client.get("/health").status_code, 200)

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
        claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "account", "role": "catalog_manager",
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
        self.assertEqual(self.client.get("/v1/payments/12345678-0000-0000-0000-123456789012",
                                         headers=self.headers("orders_service")).status_code, 403)
        self.assertEqual(self.client.get("/v1/internal").status_code, 404)
        self.assertEqual([str(request.url) for request in self.upstream_requests], [
            "http://orders.test/v1/orders/42", "http://inventory.test/v1/inventory/42",
            "http://payments.test/v1/payments",
        ])
        payment = self.upstream_requests[2]
        self.assertEqual(payment.headers["idempotency-key"], "order-42")
        self.assertNotIn("x-role", payment.headers)
        self.assertEqual(json.loads(payment.content), {"order_id": 42})

    def test_api_quota_limits_anonymous_reads(self):
        for _ in range(12):
            response = self.client.post("/graphql", json={"query": QUERY})
            self.assertEqual(response.status_code, 200)
        response = self.client.post("/graphql", json={"query": QUERY})
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response.headers["retry-after"]), 0)
        self.assertEqual(len(self.upstream_requests), 12)
