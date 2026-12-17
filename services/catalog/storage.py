import os

from pymongo import MongoClient


def connect():
    uri = os.getenv("CATALOG_MONGO_URI")
    options = {"serverSelectionTimeoutMS": 2000, "timeoutMS": 5000}
    if not uri:
        uri = "mongodb://127.0.0.1:27022"
        username = os.environ.get("MONGO_ROOT_USER")
        password = os.environ.get("MONGO_ROOT_PASSWORD")
        if username is not None or password is not None:
            if not username or not password:
                raise RuntimeError("Both MongoDB credentials are required")
            options.update(username=username, password=password, authSource="admin")
    return MongoClient(uri, **options)


def products_collection(client):
    return client[os.getenv("CATALOG_MONGO_DB", "catalog")]["products"]


def ensure_indexes(products):
    has_unique_id = any(
        index["key"] == [("product_id", 1)]
        and index.get("unique")
        and not index.get("sparse")
        and "partialFilterExpression" not in index
        for index in products.index_information().values()
    )
    if not has_unique_id:
        products.create_index("product_id", unique=True)
    products.create_index([("category", 1), ("active", 1), ("product_id", 1)])
    products.create_index([("active", 1), ("product_id", 1)])
    products.create_index(
        [("name", "text"), ("description", "text")], default_language="french"
    )
