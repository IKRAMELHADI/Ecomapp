from pymongo.errors import DuplicateKeyError

from catalog.core.db import connect, ensure_indexes, products_collection


PRODUCTS = (
    {
        "product_id": 1,
        "name": "Détecteur de fuite connecté",
        "category": "Detection",
        "description": "Alerte en cas de fuite sous un évier ou un chauffe-eau.",
        "price_cents": 2990,
        "active": True,
        "attributes": {"connectivite": "Wi-Fi", "autonomie_mois": 24},
    },
    {
        "product_id": 2,
        "name": "Mousseur à débit réduit",
        "category": "Robinetterie",
        "description": "Réduit la consommation d’eau du robinet.",
        "price_cents": 890,
        "active": True,
        "attributes": {"debit_l_min": 4.5, "filetage": "M24"},
    },
    {
        "product_id": 3,
        "name": "Programmateur d’arrosage",
        "category": "Irrigation",
        "description": "Programme les cycles d’arrosage du jardin.",
        "price_cents": 5490,
        "active": False,
        "attributes": {"zones": 2, "capteur_pluie": True},
    },
)


def seed(products):
    inserted = 0
    for product in PRODUCTS:
        try:
            result = products.update_one(
                {"product_id": product["product_id"]}, {"$setOnInsert": product}, upsert=True
            )
        except DuplicateKeyError:
            if products.find_one({"product_id": product["product_id"]}) is None:
                raise
            continue
        inserted += int(result.upserted_id is not None)
    return inserted


if __name__ == "__main__":
    with connect() as client:
        collection = products_collection(client)
        ensure_indexes(collection)
        print(f"{seed(collection)} produit(s) de démonstration ajouté(s).")
