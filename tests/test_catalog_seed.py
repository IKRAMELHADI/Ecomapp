"""Catalog data and rerun checks. No external service required."""
import copy
from collections import Counter
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("seed_catalog", ROOT / "scripts/seed/seed_catalog.py")
seed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seed)


class CatalogTests(unittest.TestCase):
    def test_inventory_token_required_and_not_forwarded_on_redirect(self):
        with patch.dict(seed.os.environ, {}, clear=True), patch.object(seed.urllib.request, "urlopen") as send:
            with self.assertRaises(ValueError):
                seed.api("http://inventory", "/v1/warehouses")
            send.assert_not_called()
            seed.os.environ["AQUASAVE_INVENTORY_TOKEN"] = "test"
            send.return_value.__enter__.return_value.read.return_value = b"[]"
            self.assertEqual(seed.api("http://inventory", "/v1/warehouses"), [])
            request = send.call_args.args[0]
            self.assertEqual(request.get_header("Authorization"), "Bearer test")
            self.assertNotIn("Authorization", request.headers)

    def setUp(self):
        self.data = json.loads(seed.DATA.read_text(encoding="utf-8"))

    def test_complete_scoped_catalog_and_stock_links(self):
        seed.validate(self.data)
        self.assertEqual(len(self.data["products"]), 24)
        self.assertEqual(sum(s["quantity"] for s in self.data["inventory"]), 309)
        self.assertTrue(all(p["images"] == [] for p in self.data["products"]))
        self.assertEqual(Counter(p["category"] for p in self.data["products"]),
                         {"robinetterie": 4, "douche": 4, "mesure": 4, "jardin": 4,
                          "recuperation_eau": 4, "suivi_fuites": 4})

    def test_invalid_ids_prices_duplicates_and_missing_links_are_rejected(self):
        variants = []
        variants.extend([[], {}, None])
        for field, value in (("product_id", True), ("price_cents", 0), ("currency", "BRL")):
            data = copy.deepcopy(self.data)
            data["products"][0][field] = value
            variants.append(data)
        data = copy.deepcopy(self.data)
        data["products"][1]["product_id"] = data["products"][0]["product_id"]
        variants.append(data)
        data = copy.deepcopy(self.data)
        data["inventory"].pop()
        variants.append(data)
        data = copy.deepcopy(self.data)
        data["inventory"][0]["quantity"] = -1
        variants.append(data)
        for data in variants:
            with self.subTest(data=data), self.assertRaises(ValueError):
                seed.validate(data)

    def test_photo_requires_real_url_alt_credit_and_license(self):
        product = self.data["products"][0]
        product["images"] = [{"url": "", "alt": "Mousseur", "credit": "AquaSave", "license": "Photo personnelle"}]
        with self.assertRaises(ValueError):
            seed.validate(self.data)
        product["images"][0]["url"] = "/images/products/aqs-mou-001.jpg"
        seed.validate(self.data)

    def test_replay_never_resets_existing_stock_or_reserved_quantity(self):
        def api(base, path, body=None):
            self.assertIsNone(body, "No POST should occur for existing stocks")
            if path == "/v1/warehouses":
                return [{"id": 7, **self.data["warehouse"]}]
            return [{"warehouse_id": 7, "quantity": 3, "reserved_quantity": 1}]
        with patch.object(seed, "api", side_effect=api):
            result = seed.initialize_inventory(self.data, "http://unused")
        self.assertEqual(result, {"warehouse_id": 7, "stocks_created": 0})

    def test_new_stocks_start_with_expected_ids_and_quantities(self):
        posts = []
        def api(base, path, body=None):
            if path == "/v1/warehouses":
                return [{"id": 7, **self.data["warehouse"]}]
            if body is None:
                return []
            posts.append(body)
            return {**body, "reserved_quantity": 0}
        with patch.object(seed, "api", side_effect=api):
            result = seed.initialize_inventory(self.data, "http://unused")
        self.assertEqual(result["stocks_created"], len(self.data["inventory"]))
        self.assertEqual(posts, [{**s, "warehouse_id": 7} for s in self.data["inventory"]])

    def test_mongo_insert_keeps_existing_products_and_refuses_foreign_ids(self):
        class Products:
            def __init__(self, docs):
                self.docs = {d["product_id"]: d for d in docs}
            def find_one(self, query):
                return self.docs.get(query["product_id"])
            def update_one(self, query, update, upsert):
                new = query["product_id"] not in self.docs
                self.docs.setdefault(query["product_id"], update["$setOnInsert"])
                return type("Result", (), {"upserted_id": query["product_id"] if new else None})()
            def count_documents(self, query):
                return sum(d.get("source") == query["source"] for d in self.docs.values())
        first = self.data["products"][0]
        kept = {**first, "source": seed.SOURCE, "price_cents": 1}
        products = Products([kept])
        result = seed.insert_mongo(self.data, products)
        self.assertEqual(result, {"products_created": 23, "products_present": 24})
        self.assertEqual(products.docs[first["product_id"]]["price_cents"], 1)
        with self.assertRaises(ValueError):
            seed.insert_mongo(self.data, Products([{**first, "source": "autre"}]))

if __name__ == "__main__":
    unittest.main()
