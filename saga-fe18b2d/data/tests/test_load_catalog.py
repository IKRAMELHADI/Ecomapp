import hashlib
import io
import json

import load_catalog
from load_catalog import SOURCE_FILE, describe, fetch_service, read_source


def test_describe_counts_products_and_fingerprints_the_file():
    body = json.dumps({"source": "demo_v1", "products": [{"product_id": 1, "name": "a"},
                                                         {"product_id": 2, "name": "b", "status": "active"}]}).encode()

    described = describe(body, "catalog.json")

    assert (described["fichier"], described["version"], described["enregistrements"]) == ("catalog.json", "demo_v1", 2)
    assert described["colonnes"] == ["name", "product_id", "status"]
    assert described["taille_octets"] == len(body)
    assert described["sha256"] == hashlib.sha256(body).hexdigest()


def test_the_seed_file_ships_with_the_job():
    described = describe(SOURCE_FILE.read_bytes(), SOURCE_FILE.name)

    assert described["enregistrements"] > 0
    assert {"product_id", "category", "price_cents", "status"} <= set(described["colonnes"])


def answer(monkeypatch, body):
    def urlopen(request, timeout):
        answer.query = json.loads(request.data)["query"]
        return io.BytesIO(json.dumps(body).encode())
    monkeypatch.setattr(load_catalog.urllib.request, "urlopen", urlopen)


PRODUCTS = [
    {"product_id": "1010", "name": "b", "category": "douche", "price_cents": 990, "status": "inactive",
     "description": None, "attributes": {"flow_rate_l_min": 6}},
    {"product_id": "1002", "name": "a", "category": "robinetterie", "price_cents": 790, "status": "active",
     "description": "x", "attributes": None},
]


def test_the_service_catalog_is_sorted_in_euros_and_stable(monkeypatch):
    answer(monkeypatch, {"data": {"products": PRODUCTS}})
    first = fetch_service("http://catalog/graphql")
    answer(monkeypatch, {"data": {"products": PRODUCTS[::-1]}})

    doc = json.loads(first)
    assert "products" in answer.query and "attributes" in answer.query
    assert [p["product_id"] for p in doc["products"]] == ["1002", "1010"]
    assert {p["currency"] for p in doc["products"]} == {"EUR"}
    assert doc["products"][1]["status"] == "inactive"
    assert fetch_service("http://catalog/graphql") == first


def test_the_service_is_preferred_to_the_file(monkeypatch):
    monkeypatch.setattr(load_catalog, "SERVICE_URL", "http://catalog/graphql")
    answer(monkeypatch, {"data": {"products": PRODUCTS}})

    raw, source = read_source(latest=None)

    assert source is load_catalog.SERVICE
    assert json.loads(raw)["source"] == "catalog-service"


def test_an_unreachable_or_empty_service_keeps_the_last_deposit_or_takes_the_file(monkeypatch):
    monkeypatch.setattr(load_catalog, "SERVICE_URL", "http://catalog/graphql")
    answer(monkeypatch, {"data": {"products": []}})
    assert read_source(latest=("catalog/ingestion_ts=20261217T000000Z", {})) == (None, None)
    assert read_source(latest=None)[1] is load_catalog.FILE

    def down(request, timeout):
        raise OSError("connection refused")
    monkeypatch.setattr(load_catalog.urllib.request, "urlopen", down)
    assert read_source(latest=("catalog/ingestion_ts=20261217T000000Z", {})) == (None, None)
    assert read_source(latest=None) == (SOURCE_FILE.read_bytes(), load_catalog.FILE)
