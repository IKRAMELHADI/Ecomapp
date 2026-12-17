import hashlib
import json

from load_catalog import SOURCE_FILE, describe


def test_describe_counts_products_and_fingerprints_the_file(tmp_path):
    body = json.dumps({"source": "demo_v1", "products": [{"product_id": 1, "name": "a"},
                                                         {"product_id": 2, "name": "b", "status": "active"}]})
    path = tmp_path / "catalog.json"
    path.write_text(body, encoding="utf-8")

    described = describe(path)

    assert (described["fichier"], described["version"], described["enregistrements"]) == ("catalog.json", "demo_v1", 2)
    assert described["colonnes"] == ["name", "product_id", "status"]
    assert described["taille_octets"] == len(body.encode())
    assert described["sha256"] == hashlib.sha256(body.encode()).hexdigest()


def test_the_seed_file_ships_with_the_job():
    described = describe(SOURCE_FILE)

    assert described["enregistrements"] > 0
    assert {"product_id", "category", "price_cents", "status"} <= set(described["colonnes"])
