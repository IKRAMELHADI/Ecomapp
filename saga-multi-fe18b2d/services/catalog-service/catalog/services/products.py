from pymongo.errors import DuplicateKeyError

from catalog.clients.events import product_payload
from catalog.repositories import products as repository
from catalog.schemas.product import error, validate_text


def publish(events, event_type, product_id, payload):
    if events is not None:
        events.publish(event_type, product_id, payload)


def list_products(products, category=None, active=None, search=None):
    filters = {}
    if category is not None:
        filters["category"] = validate_text(category, "category", 100)
    if active is not None:
        filters["$or"] = [
            {"active": active},
            {"active": {"$exists": False}, "status": "active" if active else "inactive"},
        ]
    if search is not None:
        filters["$text"] = {"$search": validate_text(search, "search", 200)}
    return repository.find(products, filters)


def get_product(products, product_id):
    return repository.get(products, product_id)


def create(products, events, document):
    try:
        repository.insert(products, document)
    except DuplicateKeyError:
        raise error("product_id already exists", "CONFLICT") from None
    publish(events, "product_created", document["product_id"], product_payload(document))
    return document


def update(products, events, product_id, fields):
    document = repository.update(products, product_id, fields)
    if document is None:
        raise error("Product not found", "NOT_FOUND")
    publish(events, "product_updated", product_id, product_payload(document))
    return document


def archive(products, events, product_id):
    document = repository.update(products, product_id, {"active": False, "status": "inactive"})
    if document is None:
        raise error("Product not found", "NOT_FOUND")
    publish(events, "product_archived", product_id, {"product_id": product_id})
    return document


def delete(products, events, product_id):
    # Un produit déjà commandé reste lisible dans l'historique des commandes : il est archivé, pas supprimé.
    if repository.delete_unordered(products, product_id):
        publish(events, "product_deleted", product_id, {"product_id": product_id})
        return "deleted"
    archive(products, events, product_id)
    return "archived"
