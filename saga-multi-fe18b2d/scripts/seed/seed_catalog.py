"""Validate the AquaSave demo catalog; --apply inserts missing products and stocks.

Existing products/photos/prices and stock counters are never overwritten.
MongoDB writes and Inventory calls are resumable, not one distributed transaction.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
# Paquet catalog : dans le dépôt sous services/catalog-service, dans l'image du Catalogue sous /app.
CATALOG_PATHS = [str(ROOT / "services/catalog-service"), str(ROOT)]
DATA = ROOT / "data/seed/aquasave_catalog.json"
SOURCE = "aquasave_demo_v1"


def positive_int(value, zero=False):
    return type(value) is int and (0 if zero else 1) <= value <= 2147483647


def validate(data):
    if not isinstance(data, dict) or set(data) != {"source", "warehouse", "products", "inventory"}:
        raise ValueError("Structure du jeu de données invalide")
    if data.get("source") != SOURCE:
        raise ValueError("Source de démonstration inattendue")
    warehouse = data["warehouse"]
    if (not isinstance(warehouse, dict) or set(warehouse) != {"name", "capacity_units"}
            or not isinstance(warehouse["name"], str) or not warehouse["name"].strip()
            or not positive_int(warehouse["capacity_units"])):
        raise ValueError("Entrepôt invalide")
    ids, skus = set(), set()
    required = {"product_id", "sku", "name", "description", "category", "price_cents", "currency", "status", "attributes", "images"}
    if not isinstance(data["products"], list) or not data["products"] or not isinstance(data["inventory"], list):
        raise ValueError("Catalogue vide")
    for product in data["products"]:
        if not isinstance(product, dict) or set(product) != required:
            raise ValueError("Champs produit incomplets ou inconnus")
        if not positive_int(product["product_id"]) or not positive_int(product["price_cents"]):
            raise ValueError("Identifiant ou prix invalide")
        for field in ("sku", "name", "description", "category"):
            if not isinstance(product[field], str) or not product[field].strip():
                raise ValueError("Texte produit manquant")
        if product["product_id"] in ids or product["sku"] in skus:
            raise ValueError("Identifiant ou SKU dupliqué")
        if product["currency"] != "EUR" or product["status"] not in ("active", "inactive"):
            raise ValueError("Devise ou statut invalide")
        if not isinstance(product["attributes"], dict) or not isinstance(product["images"], list):
            raise ValueError("Attributs ou images invalides")
        for photo in product["images"]:
            if not isinstance(photo, dict) or set(photo) != {"url", "alt", "credit", "license"} or not all(isinstance(v, str) and v.strip() for v in photo.values()):
                raise ValueError("Photo : url, alt, credit et license sont requis")
            if not (photo["url"].startswith("https://") or photo["url"].startswith("/images/products/")):
                raise ValueError("URL de photo invalide")
        ids.add(product["product_id"])
        skus.add(product["sku"])
    stock_ids = set()
    for stock in data["inventory"]:
        if (not isinstance(stock, dict) or set(stock) != {"product_id", "quantity"}
                or not positive_int(stock["product_id"]) or stock["product_id"] not in ids or stock["product_id"] in stock_ids):
            raise ValueError("Lien produit/stock invalide")
        if not positive_int(stock["quantity"], zero=True):
            raise ValueError("Quantité invalide")
        stock_ids.add(stock["product_id"])
    if stock_ids != ids or sum(s["quantity"] for s in data["inventory"]) > warehouse["capacity_units"]:
        raise ValueError("Stocks incomplets ou capacité dépassée")
    return data


def api(base, path, body=None):
    token = os.environ.get("AQUASAVE_INVENTORY_TOKEN", "").strip()
    if not token:
        raise ValueError("Jeton Inventory requis")
    request = urllib.request.Request(base.rstrip("/") + path,
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        headers={"Content-Type": "application/json"})
    request.add_unredirected_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


def initialize_inventory(data, base):
    warehouses = api(base, "/v1/warehouses")
    warehouse = next((w for w in warehouses if w["name"] == data["warehouse"]["name"]), None)
    if warehouse is None:
        try:
            warehouse = api(base, "/v1/warehouses", data["warehouse"])
        except urllib.error.HTTPError as error:
            if error.code != 409:
                raise
            warehouse = next(w for w in api(base, "/v1/warehouses") if w["name"] == data["warehouse"]["name"])
    if warehouse["capacity_units"] != data["warehouse"]["capacity_units"]:
        raise ValueError("Entrepôt existant incompatible ; aucune capacité modifiée")
    created = 0
    for stock in data["inventory"]:
        path = "/v1/inventory?product_id=" + str(stock["product_id"])
        if any(s["warehouse_id"] == warehouse["id"] for s in api(base, path)):
            continue
        try:
            api(base, "/v1/inventory", {**stock, "warehouse_id": warehouse["id"]})
            created += 1
        except urllib.error.HTTPError as error:
            if error.code != 409 or not any(s["warehouse_id"] == warehouse["id"] for s in api(base, path)):
                raise
    return {"warehouse_id": warehouse["id"], "stocks_created": created}


def insert_mongo(data, collection):
    documents = [{**product, "source": SOURCE, "is_demo": True} for product in data["products"]]
    for product in documents:
        existing = collection.find_one({"product_id": product["product_id"]})
        if existing and (existing.get("source") != SOURCE or existing.get("sku") != product["sku"]):
            raise ValueError("Identifiant produit déjà utilisé par une autre source")
    created = 0
    for product in documents:
        result = collection.update_one({"product_id": product["product_id"], "source": SOURCE, "sku": product["sku"]},
                                       {"$setOnInsert": product}, upsert=True)
        created += int(result.upserted_id is not None)
    return {"products_created": created, "products_present": collection.count_documents({"source": SOURCE})}


def service_token():
    """Jeton admin court signé avec la clé commune, pour le conteneur de chargement initial."""
    if os.environ.get("AQUASAVE_INVENTORY_TOKEN", "").strip() or not os.environ.get("AQUASAVE_JWT_SECRET"):
        return
    sys.path[:0] = CATALOG_PATHS
    from catalog.security.auth import Principal, issue_token
    os.environ["AQUASAVE_INVENTORY_TOKEN"] = issue_token(Principal("demo-seed", "admin"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Insérer dans MongoDB et initialiser les stocks via Inventory")
    parser.add_argument("--inventory-url", default=os.environ.get("INVENTORY_URL", "http://127.0.0.1:8081"))
    parser.add_argument("--catalog-only", action="store_true", help="Charger uniquement les produits dans MongoDB")
    args = parser.parse_args(argv)
    try:
        data = validate(json.loads(DATA.read_text(encoding="utf-8")))
        print(f"Catalogue valide : {len(data['products'])} produits, "
              f"{sum(s['quantity'] for s in data['inventory'])} unités initiales.")
        if not args.apply:
            print("Aucune écriture. Utiliser --apply pour charger les données de démonstration.")
            return 0
        sys.path[:0] = CATALOG_PATHS
        from catalog.core.db import connect, ensure_indexes, products_collection
        with connect() as client:
            products = products_collection(client)
            ensure_indexes(products)
            print("MongoDB :", insert_mongo(data, products))
        if not args.catalog_only:
            service_token()
            print("Inventory :", initialize_inventory(data, args.inventory_url))
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, StopIteration, urllib.error.URLError) as error:
        # Ne jamais afficher de mot de passe ni de diagnostic brut de la base.
        print("Chargement interrompu (" + type(error).__name__ + "). "
              "Corriger le prérequis puis relancer : les produits et stocks existants seront conservés.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
