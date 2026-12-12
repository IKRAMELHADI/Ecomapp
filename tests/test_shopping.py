import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx

from services.gateway.app import create_app
from services.gateway.shopping import ModelPlan, budget_from_question


def catalog_product(identifier, name, category, price, *, active=True, description=None, attributes=None):
    return {
        "product_id": identifier, "name": name, "category": category, "price_cents": price,
        "active": active, "description": description, "attributes": attributes,
    }


class ShoppingTests(unittest.TestCase):
    def setUp(self):
        self.provider_answer = {"intent": "compare", "terms": ["mousseur", "robinet"]}
        self.provider_status = 200
        self.provider_timeout = False
        self.finish_reason = "stop"
        self.refusal = None
        self.raw_provider_content = None
        self.catalog_status = 200
        self.catalog_calls = []
        self.provider_calls = []
        self.products = [
            catalog_product("9223372036854775807", "Mousseur économe", "Robinetterie", 890,
                            description="Mousseur pour robinet", attributes={"filetage": "M24"}),
            catalog_product("2", "Adaptateur pour robinet", "Robinetterie", 1500),
            catalog_product("3", "Mousseur archivé", "Robinetterie", 600, active=False),
            catalog_product("4", "Mousseur haut de gamme", "Robinetterie", 3200),
            catalog_product("5", "Robinet du jardin", "Irrigation", 1200),
        ]
        self.enterContext(patch.dict(os.environ, {
            "CATALOG_API_URL": "http://catalog.test",
            "SHOPPING_MODEL_BASE_URL": "",
            "SHOPPING_MODEL_NAME": "",
            "SHOPPING_MODEL_API_KEY": "",
            "GATEWAY_ASSISTANT_LIMIT": "5",
            "GATEWAY_WINDOW_SECONDS": "60",
        }))
        self.client = self.enterContext(TestClient(create_app(httpx.MockTransport(self.upstream))))

    def upstream(self, request):
        body = json.loads(request.content)
        if request.url == "http://catalog.test/graphql":
            self.assertNotIn("authorization", request.headers)
            self.assertIn("products(active: true", body["query"])
            self.catalog_calls.append(body["variables"])
            return httpx.Response(self.catalog_status, json={"data": {"products": self.products}})
        if request.url == "https://model.test/v1/chat/completions":
            self.assertEqual(request.headers["authorization"], "Bearer key-for-test")
            self.provider_calls.append(body)
            if self.provider_timeout:
                raise httpx.ReadTimeout("Temporary provider timeout", request=request)
            content = self.raw_provider_content
            if content is None:
                content = json.dumps(self.provider_answer)
            return httpx.Response(self.provider_status, json={
                "choices": [{
                    "finish_reason": self.finish_reason,
                    "message": {"content": content, "refusal": self.refusal},
                }],
            })
        raise AssertionError(f"Unexpected upstream target: {request.url.host}")

    def activate_model(self):
        self.enterContext(patch.dict(os.environ, {
            "SHOPPING_MODEL_BASE_URL": "https://model.test/v1",
            "SHOPPING_MODEL_NAME": "test-instruct",
            "SHOPPING_MODEL_API_KEY": "key-for-test",
        }))

    def submit(self, question, **options):
        return self.client.post("/assistant/shopping", json={"question": question, **options})

    def test_classic_results_use_real_fields_and_enforce_user_filters(self):
        response = self.submit("Je cherche un mousseur à moins de 20 euros",
                               category="Robinetterie", max_price_cents=1450)
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual((result["mode"], result["fallback"]), ("classic", "not_configured"))
        self.assertEqual(result["filters"]["max_price_cents"], 1450)
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["product"], self.products[0])
        self.assertIn("mousseur", result["items"][0]["matched_terms"])
        self.assertEqual(self.provider_calls, [])
        self.assertEqual(self.catalog_calls[0]["category"], "Robinetterie")

    def test_provider_can_reformulate_and_select_comparison_without_supply_of_facts(self):
        self.activate_model()
        question = "Comment limiter le débit du robinet pour 20 € ?"
        response = self.submit(question, category="Robinetterie")
        result = response.json()
        self.assertEqual((result["mode"], result["intent"]), ("model", "compare"))
        self.assertEqual([item["product"]["product_id"] for item in result["items"]],
                         ["9223372036854775807", "2"])
        provider = self.provider_calls[0]
        self.assertEqual(provider["model"], "test-instruct")
        self.assertEqual(provider["messages"][1], {"role": "user", "content": question})
        response_format = provider["response_format"]
        self.assertEqual(response_format["type"], "json_schema")
        schema = response_format["json_schema"]
        self.assertIs(schema["strict"], True)
        self.assertEqual(schema["name"], "shopping_plan")
        self.assertEqual(schema["schema"], ModelPlan.model_json_schema())
        self.assertIs(schema["schema"]["additionalProperties"], False)
        self.assertEqual(set(schema["schema"]["required"]), {"intent", "terms"})
        self.assertEqual(schema["schema"]["properties"]["terms"]["maxItems"], 6)
        self.assertIn("mousseur", self.catalog_calls[0]["search"])
        self.assertNotIn("key-for-test", response.text)
        self.assertNotIn("test-instruct", response.text)

    def test_model_errors_and_invalid_output_fall_back(self):
        self.activate_model()
        self.provider_status = 503
        response = self.submit("Comparer les mousseurs")
        self.assertEqual(response.json()["mode"], "classic")
        self.assertEqual(response.json()["fallback"], "model_unavailable")
        self.provider_status = 200
        self.provider_answer = {"intent": "search", "terms": ["mousseur"], "stock": 100}
        response = self.submit("Comparer les mousseurs")
        self.assertEqual(response.json()["mode"], "classic")
        self.assertEqual(response.json()["intent"], "compare")
        self.assertNotIn("stock", response.text)

    def test_incomplete_or_wrongly_typed_plans_use_classic_search(self):
        self.activate_model()
        cases = (
            '{"intent": "search", "terms": "robinet"}',
            '{"intent": "search", "terms": [30]}',
            '{"intent": "search", "terms": ["   "]}',
            '{"intent": "search", "terms": ["a","b","c","d","e","f","g"]}',
            '{"intent": "compare", "terms": ["robinet"',
        )
        for content in cases:
            with self.subTest(content=content):
                self.raw_provider_content = content
                response = self.submit("Un robinet à moins de 10 euros", category="Robinetterie")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["mode"], "classic")
                self.assertEqual([item["product"]["product_id"] for item in response.json()["items"]],
                                 ["9223372036854775807"])

    def test_provider_rejection_truncation_and_refusal_use_classic_search(self):
        self.activate_model()
        self.provider_status = 400
        self.assertEqual(self.submit("Un mousseur").json()["mode"], "classic")
        self.provider_status = 200
        self.finish_reason = "length"
        self.assertEqual(self.submit("Un mousseur").json()["mode"], "classic")
        self.finish_reason = "stop"
        self.refusal = "Internal provider message"
        response = self.submit("Un mousseur")
        self.assertEqual(response.json()["mode"], "classic")
        self.assertNotIn(self.refusal, response.text)
        self.refusal = None
        self.provider_timeout = True
        timed_out = self.submit("Un mousseur").json()
        self.assertEqual((timed_out["mode"], timed_out["fallback"]), ("classic", "model_unavailable"))

    def test_empty_results_and_catalog_failure(self):
        self.products = []
        response = self.submit("un mousseur")
        self.assertEqual(response.json()["items"], [])
        self.catalog_status = 502
        response = self.submit("un mousseur")
        self.assertEqual(response.status_code, 503)

    def test_blank_question_and_quota(self):
        self.assertEqual(self.submit("   ").status_code, 422)
        for _ in range(4):
            self.assertEqual(self.submit("Bonjour !").json()["needs_detail"], True)
        limited = self.submit("un mousseur")
        self.assertEqual(limited.status_code, 429)
        self.assertIn("Retry-After", limited.headers)
        self.assertEqual(self.catalog_calls, [])
        self.assertEqual(self.client.get("/health").status_code, 200)

    def test_french_budget_parsing(self):
        cases = {
            "moins de 20 €": (None, 1999),
            "pas plus de 20 €": (None, 2000),
            "entre 10,50 et 31,20 euros": (1050, 3120),
            "budget de 40": (None, 4000),
            "au moins 50 €": (5000, None),
            "plus de 50 €": (5001, None),
            "un mousseur 2 en 1": (None, None),
        }
        for question, expected in cases.items():
            with self.subTest(question=question):
                self.assertEqual(budget_from_question(question), expected)
