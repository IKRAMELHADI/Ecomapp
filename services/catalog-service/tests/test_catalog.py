import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from unittest.mock import patch
from uuid import uuid4

from catalog.core.db import connect, ensure_indexes
from catalog.routers.graphql import schema
from catalog.security.auth import Principal, issue_token
from catalog.seed import PRODUCTS, seed

ROOT = Path(__file__).resolve().parents[3]


TEST_SECRET = "catalog-test-signing-key-only-for-tests-123"
FIELDS = "product_id name category description price_cents active attributes"
CREATE = f"mutation($input: ProductInput!) {{ createProduct(input: $input) {{ {FIELDS} }} }}"
UPDATE = (
    "mutation($id: ID!, $input: ProductInput!) "
    f"{{ updateProduct(product_id: $id, input: $input) {{ {FIELDS} }} }}"
)


class CatalogContractTests(unittest.TestCase):
    def test_schema_matches_contract(self):
        contract = (ROOT / "contracts/graphql/catalog.graphql").read_text(encoding="utf-8")
        self.assertEqual(contract.strip(), schema.as_str().strip())


@unittest.skipUnless(os.getenv("CATALOG_TEST_MONGO") == "1", "Requires MongoDB integration opt-in")
class CatalogIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        client = connect()
        cls.addClassCleanup(client.close)
        database_name = f"catalog_test_{uuid4().hex}"
        cls.addClassCleanup(client.drop_database, database_name)
        cls.products = client[database_name]["products"]
        cls.products.create_index("product_id", unique=True, name="uq_product_id")
        ensure_indexes(cls.products)
        with patch.dict(os.environ, {"AQUASAVE_JWT_SECRET": TEST_SECRET}):
            cls.manager_token = issue_token(Principal("catalog-tests", "catalog_manager"))
            cls.viewer_token = issue_token(Principal("viewer-tests", "customer"))
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            cls.url = f"http://127.0.0.1:{listener.getsockname()[1]}"
            process = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "catalog.main:app", "--fd", str(listener.fileno()),
                 "--log-level", "critical"],
                env={**os.environ, "CATALOG_MONGO_DB": database_name,
                     "AQUASAVE_JWT_SECRET": TEST_SECRET},
                pass_fds=(listener.fileno(),),
            )
            cls.addClassCleanup(cls.stop_server, process)
        for _ in range(100):
            try:
                with urlopen(f"{cls.url}/health", timeout=0.25) as response:
                    if json.load(response) == {"status": "ok"}:
                        return
            except (URLError, TimeoutError, ConnectionError):
                if process.poll() is not None:
                    break
                time.sleep(0.05)
        raise RuntimeError("Catalog failed to start against the temporary MongoDB database")

    def test_reads_status_documents_and_archives_in_both_formats(self):
        fixture = json.loads((ROOT / "data/seed/aquasave_catalog.json").read_text(encoding="utf-8"))
        product = fixture["products"][0]
        identifier = product["product_id"]
        product_ids = [row["product_id"] for row in fixture["products"]]
        self.products.insert_many(fixture["products"])
        self.addCleanup(self.products.delete_many, {"product_id": {"$in": product_ids}})
        response = self.graphql("{ products(active: true) { product_id } }", role=None)
        self.assertTrue(set(map(str, product_ids)) <= {
            row["product_id"] for row in response["data"]["products"]
        })

        query = """
            query($active: Boolean!, $category: String!) {
              products(active: $active, category: $category) { product_id active status }
            }
        """
        variables = {"active": True, "category": product["category"]}
        response = self.graphql(query, variables, role=None)
        self.assertIn({"product_id": str(identifier), "active": True, "status": "active"},
                      response["data"]["products"])

        response = self.graphql(f"mutation {{ archiveProduct(product_id: {identifier}) {{ active status }} }}")
        self.assertEqual(response["data"]["archiveProduct"], {"active": False, "status": "inactive"})
        archived = self.products.find_one({"product_id": identifier})
        self.assertEqual(archived["sku"], product["sku"])
        self.assertEqual(archived["status"], "inactive")
        variables["active"] = False
        response = self.graphql(query, variables, role=None)
        self.assertIn({"product_id": str(identifier), "active": False, "status": "inactive"},
                      response["data"]["products"])

    @staticmethod
    def stop_server(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def graphql(self, query, variables=None, *, role="manager"):
        headers = {"Content-Type": "application/json"}
        if role is not None:
            token = self.manager_token if role == "manager" else self.viewer_token
            headers["Authorization"] = f"Bearer {token}"
        request = Request(
            f"{self.url}/graphql",
            data=json.dumps({"query": query, "variables": variables}).encode(),
            headers=headers,
        )
        with urlopen(request, timeout=8) as response:
            return json.load(response)

    def data(self, query, variables=None):
        response = self.graphql(query, variables)
        self.assertNotIn("errors", response)
        return response["data"]

    def assert_error(self, code, query, variables=None):
        response = self.graphql(query, variables)
        self.assertEqual(response["errors"][0]["extensions"]["code"], code)

    def product_input(self, identifier):
        return {
            "product_id": str(identifier), "name": "Capteur Aqua", "category": "Test",
            "price_cents": 1200, "active": True, "description": "Surveillance hydraulique",
            "attributes": {"radio": {"standard": "LoRa"}, "capteurs": [1, 2]},
        }

    def test_direct_catalog_rejects_unauthorized_writes(self):
        for role, status in ((None, 401), ("viewer", 403)):
            payload = self.product_input(199)
            with self.assertRaises(HTTPError) as failure:
                self.graphql(CREATE, {"input": payload}, role=role)
            self.assertEqual(failure.exception.code, status)
            failure.exception.close()
        self.assertIsNone(self.products.find_one({"product_id": 199}))
        response = self.graphql("{ products { product_id } }", role=None)
        self.assertIn("data", response)

    def test_create_lookup_and_duplicate(self):
        item = self.product_input(101)
        self.assertEqual(self.data(CREATE, {"input": item})["createProduct"], item)
        self.assertEqual(self.products.find_one({"product_id": 101})["attributes"], item["attributes"])
        self.assertEqual(self.data(f'{{ product(product_id: 101) {{ {FIELDS} }} }}')["product"], item)
        self.assert_error("CONFLICT", CREATE, {"input": item})

    def test_update_and_archive(self):
        item = self.product_input(102)
        self.data(CREATE, {"input": item})
        item.update(name="Capteur Aqua Pro", price_cents=1400)
        self.assertEqual(self.data(UPDATE, {"input": item, "id": "102"})["updateProduct"], item)
        for _ in range(2):
            archived = self.data('mutation { archiveProduct(product_id: 102) { active } }')
            self.assertFalse(archived["archiveProduct"]["active"])
        self.assertEqual(self.products.find_one({"product_id": 102})["name"], item["name"])
        self.assertFalse(self.products.find_one({"product_id": 102})["active"])

    def test_listing_reads_mongo_and_filters_by_category_status_and_text(self):
        item = self.product_input(103)
        item["product_id"] = 103
        item["active"] = False
        self.products.insert_one(item)
        self.assertIn({"product_id": "103"}, self.data("{ products { product_id } }")["products"])
        result = self.data(
            '{ products(category: "Test", active: false, search: "hydraulique") { product_id } }'
        )
        self.assertEqual(result["products"], [{"product_id": "103"}])
        result = self.data('{ products(category: "Test", active: true, search: "hydraulique") { product_id } }')
        self.assertNotIn({"product_id": "103"}, result["products"])
        result = self.data('{ products(search: "Capteur", active: false) { product_id } }')
        self.assertIn({"product_id": "103"}, result["products"])

    def test_invalid_inputs_and_missing_products(self):
        for fields in ({"product_id": "001"}, {"product_id": str(2**63)}, {"price_cents": -1},
                       {"name": " "}, {"category": ""}, {"attributes": [1]},
                       {"attributes": {"number": 2**64}}, {"attributes": {"bad.key": 1}}):
            with self.subTest(fields=fields):
                self.assert_error("BAD_USER_INPUT", CREATE, {"input": self.product_input(104) | fields})
        self.assert_error("BAD_USER_INPUT", UPDATE, {"input": self.product_input(104), "id": "105"})
        self.assert_error("NOT_FOUND", UPDATE, {"input": self.product_input(104), "id": "104"})
        self.assert_error("NOT_FOUND", 'mutation { archiveProduct(product_id: 104) { active } }')
        self.assertIsNone(self.data('{ product(product_id: 104) { active } }')["product"])
        self.assert_error("BAD_USER_INPUT", '{ products(search: " ") { name } }')

    def test_seed_is_idempotent_and_preserves_changes(self):
        self.assertEqual(seed(self.products), len(PRODUCTS))
        self.products.update_one({"product_id": 1}, {"$set": {"price_cents": 3200}})
        self.assertEqual(seed(self.products), 0)
        result = self.data(
            '{ first: product(product_id: 1) { price_cents attributes } '
            'second: product(product_id: 2) { attributes } }'
        )
        self.assertEqual(result["first"]["price_cents"], 3200)
        self.assertIn("connectivite", result["first"]["attributes"])
        self.assertIn("debit_l_min", result["second"]["attributes"])
