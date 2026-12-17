"""Opt-in probes for an isolated Inventory instance with the shared test key."""

import os
import time
import unittest

import httpx
import jwt

from catalog.security.auth import AUDIENCE, ISSUER, Principal, issue_token


@unittest.skipUnless(os.getenv("AQUASAVE_TEST_INVENTORY_URL"), "requires isolated Inventory URL")
class InventoryJWTContractTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(httpx.Client(
            base_url=os.environ["AQUASAVE_TEST_INVENTORY_URL"], timeout=5, trust_env=False,
        ))

    @staticmethod
    def headers(subject, role, **overrides):
        now = int(time.time())
        claims = {
            "sub": subject, "roles": [role], "iss": ISSUER, "aud": AUDIENCE,
            "iat": now, "exp": now + (60 if subject == "dashboard" else 900),
        }
        token = jwt.encode(claims | overrides, os.environ["AQUASAVE_JWT_SECRET"], algorithm="HS256")
        return {"Authorization": f"Bearer {token}"}

    def test_orders_can_read_stock_with_canonical_claims_only(self):
        response = self.client.get("/v1/inventory", headers=self.headers("orders", "service_account"))
        self.assertEqual(response.status_code, 200)

    def test_dashboard_can_read_stock_with_gateway_token(self):
        token = issue_token(Principal("dashboard", "service_account"))
        response = self.client.get("/v1/inventory", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 200)

    def test_dashboard_cannot_manage_stock_or_reserve(self):
        headers = self.headers("dashboard", "service_account")
        # A payload lacking all required fields cannot mutate stock if a service regresses.
        for method, route in (("PUT", "/v1/inventory/1"), ("POST", "/v1/reservations")):
            with self.subTest(method=method, route=route):
                response = self.client.request(method, route, json={}, headers=headers)
                self.assertEqual(response.status_code, 403)

    def test_analyst_can_read_and_customer_is_denied(self):
        for role, expected in (("analyst", 200), ("customer", 403)):
            with self.subTest(role=role):
                response = self.client.get("/v1/inventory", headers=self.headers("test-user", role))
                self.assertEqual(response.status_code, expected)

    def test_expired_or_wrong_audience_is_unauthorized(self):
        now = int(time.time())
        for overrides in ({"iat": now - 61, "exp": now - 1}, {"aud": "wrong-audience"}):
            with self.subTest(overrides=overrides):
                response = self.client.get("/v1/inventory", headers=self.headers("dashboard", "service_account", **overrides))
                self.assertEqual(response.status_code, 401)
