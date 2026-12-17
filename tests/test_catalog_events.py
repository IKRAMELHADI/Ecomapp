import json
import unittest
from types import SimpleNamespace

from services.catalog.events import envelope
from services.catalog.orders_listener import mark
from services.catalog.schema import schema


class Products:
    def __init__(self, *documents):
        self.rows = {document["product_id"]: dict(document) for document in documents}

    def insert_one(self, document):
        self.rows[document["product_id"]] = dict(document)

    def delete_one(self, query):
        row = self.rows.get(query["product_id"])
        if row is None or row.get("ordered") is True:
            return SimpleNamespace(deleted_count=0)
        del self.rows[query["product_id"]]
        return SimpleNamespace(deleted_count=1)

    def find_one_and_update(self, query, update, return_document=None):
        row = self.rows.get(query["product_id"])
        if row is not None:
            row.update(update["$set"])
        return row

    def update_many(self, query, update):
        changed = [i for i in query["product_id"]["$in"] if i in self.rows and not self.rows[i].get("ordered")]
        for product_id in changed:
            self.rows[product_id].update(update["$set"])
        return SimpleNamespace(modified_count=len(changed))


class Events:
    def __init__(self):
        self.sent = []

    def publish(self, event_type, product_id, payload):
        self.sent.append((event_type, product_id, payload))


def product(product_id, **other):
    return {"product_id": product_id, "name": f"Produit {product_id}", "category": "Douche", "price_cents": 1990,
            "active": True, "status": "active", "attributes": None, "description": None, **other}


DELETE = "mutation($id: ID!) { deleteProduct(product_id: $id) { product_id outcome } }"


class CatalogEventsTests(unittest.TestCase):
    def run_query(self, query, products, variables=None):
        events = Events()
        result = schema.execute_sync(query, variable_values=variables,
                                     context_value={"products": products, "events": events})
        return result, events.sent

    def test_never_ordered_product_is_deleted(self):
        products = Products(product(2001))
        result, sent = self.run_query(DELETE, products, {"id": "2001"})
        self.assertIsNone(result.errors)
        self.assertEqual(result.data["deleteProduct"], {"product_id": "2001", "outcome": "deleted"})
        self.assertNotIn(2001, products.rows)
        self.assertEqual(sent, [("product_deleted", 2001, {"product_id": 2001})])

    def test_ordered_product_is_archived_instead(self):
        products = Products(product(2002, ordered=True))
        result, sent = self.run_query(DELETE, products, {"id": "2002"})
        self.assertEqual(result.data["deleteProduct"]["outcome"], "archived")
        self.assertFalse(products.rows[2002]["active"])
        self.assertEqual(sent, [("product_archived", 2002, {"product_id": 2002})])

    def test_unknown_product(self):
        result, sent = self.run_query(DELETE, Products(), {"id": "2003"})
        self.assertEqual(result.errors[0].extensions["code"], "NOT_FOUND")
        self.assertEqual(sent, [])

    def test_creation_publishes_the_product(self):
        products = Products()
        query = ("mutation($input: ProductInput!) { createProduct(input: $input) { product_id ordered } }")
        result, sent = self.run_query(query, products, {"input": {
            "product_id": "2004", "name": "Mousseur", "category": "Robinet", "price_cents": 790, "active": True}})
        self.assertEqual(result.data["createProduct"], {"product_id": "2004", "ordered": False})
        self.assertEqual(sent, [("product_created", 2004, {"product_id": 2004, "name": "Mousseur",
                                                           "category": "Robinet", "price_cents": 790,
                                                           "active": True})])

    def test_order_events_mark_products_as_ordered(self):
        products = Products(product(1001), product(1002), product(1003))
        order = {"event_type": "order_created", "payload": {"items": [
            {"product_id": 1001, "quantity": 2}, {"product_id": 1003, "quantity": 1}]}}
        payment = {"event_type": "order_confirmed", "payload": {"order_id": 4}}
        messages = [SimpleNamespace(value=lambda raw=json.dumps(event): raw.encode())
                    for event in (order, payment)] + [SimpleNamespace(value=lambda: b"pas du json")]

        self.assertEqual(mark(products, messages), 2)
        self.assertEqual([products.rows[i].get("ordered", False) for i in (1001, 1002, 1003)], [True, False, True])
        # Relu après une reprise : rien de plus à marquer.
        self.assertEqual(mark(products, messages), 0)

    def test_envelope_follows_the_common_format(self):
        event = envelope("product_created", 2004, {"product_id": 2004})
        self.assertEqual(set(event), {"event_id", "event_type", "schema_version", "event_time", "aggregate_id",
                                      "correlation_id", "payload"})
        self.assertEqual(event["aggregate_id"], "2004")
        self.assertTrue(event["event_time"].endswith("Z"))
