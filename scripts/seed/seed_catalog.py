"""Validate the AquaSave demo catalog; --apply inserts missing products and stocks.

Existing products/photos/prices and stock counters are never overwritten.
MongoDB writes and Inventory calls are resumable, not one distributed transaction.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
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


def insert_mongo(data, settings, container="aquasave-mongo"):
    env = os.environ.copy()
    env.update(MONGO_SEED_USER=settings["MONGO_ROOT_USER"], MONGO_SEED_PASSWORD=settings["MONGO_ROOT_PASSWORD"])
    documents = [{**product, "source": SOURCE, "is_demo": True} for product in data["products"]]
    program = "const products=" + json.dumps(documents, ensure_ascii=True) + ";\n" + r"""
const c = new Mongo('mongodb://' + encodeURIComponent(process.env.MONGO_SEED_USER) + ':' +
  encodeURIComponent(process.env.MONGO_SEED_PASSWORD) + '@127.0.0.1:27017/?authSource=admin');
const collection = c.getDB('aquasave').getCollection('products');
for (const p of products) {
  const existing = collection.findOne({product_id:p.product_id});
  if (existing && (existing.source !== p.source || existing.sku !== p.sku))
    throw new Error('Identifiant produit deja utilise par une autre source : ' + p.product_id);
}
const uniqueId = collection.getIndexes().some(i => i.unique && !i.sparse && !i.partialFilterExpression
  && Object.keys(i.key).length === 1 && i.key.product_id === 1);
if (!uniqueId) collection.createIndex({product_id:1},{unique:true,name:'uq_product_id'});
let created=0;
for (const p of products) {
  const r=collection.updateOne({product_id:p.product_id,source:p.source,sku:p.sku},{$setOnInsert:p},{upsert:true});
  created += r.upsertedCount;
}
print(JSON.stringify({products_created:created,products_present:collection.countDocuments({source:'aquasave_demo_v1'})}));
"""
    result = subprocess.run(["docker", "exec", "-i", "-e", "MONGO_SEED_USER", "-e", "MONGO_SEED_PASSWORD",
                             container, "mongosh", "--quiet", "--nodb", "--eval", program],
                            text=True, encoding="utf-8", capture_output=True, env=env, timeout=30)
    if result.returncode:
        raise RuntimeError("Import MongoDB échoué ; vérifier les identifiants, les doublons et les journaux locaux")
    # mongosh can include prompts; print only the machine-readable summary line.
    summaries = [line[line.find('{'):].strip() for line in result.stdout.splitlines() if '"products_created"' in line]
    if not summaries:
        raise RuntimeError("Résumé MongoDB absent : exécution non confirmée")
    return json.loads(summaries[-1])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Insérer dans MongoDB et initialiser les stocks via Inventory")
    parser.add_argument("--inventory-url", default="http://127.0.0.1:8081")
    parser.add_argument("--mongo-container", default="aquasave-mongo")
    parser.add_argument("--catalog-only", action="store_true", help="Charger uniquement les produits dans MongoDB")
    args = parser.parse_args(argv)
    try:
        data = validate(json.loads(DATA.read_text(encoding="utf-8")))
        print(f"Catalogue valide : {len(data['products'])} produits, "
              f"{sum(s['quantity'] for s in data['inventory'])} unités initiales.")
        if not args.apply:
            print("Aucune écriture. Utiliser --apply pour charger les données de démonstration.")
            return 0
        if not args.catalog_only:
            api(args.inventory_url, "/v1/warehouses")
        # Reuse the repository's tested literal .env reader without executing its validator.
        spec = importlib.util.spec_from_file_location("settings_reader", ROOT / "artifacts/validation/PG-T06/verify_development.py")
        reader = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reader)
        settings = reader.load_settings(ROOT / ".env")
        print("MongoDB :", insert_mongo(data, settings, args.mongo_container))
        if not args.catalog_only:
            print("Inventory :", initialize_inventory(data, args.inventory_url))
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, StopIteration, subprocess.TimeoutExpired) as error:
        # Never echo .env contents, passwords or raw database diagnostics.
        print("Chargement interrompu (" + type(error).__name__ + "). "
              "Corriger le prérequis puis relancer : les produits et stocks existants seront conservés.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
