import re

import strawberry
from bson import BSON
from bson.errors import InvalidDocument
from graphql import GraphQLError
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError
from strawberry.scalars import JSON
from strawberry.schema.config import StrawberryConfig
from strawberry.types import Info

from services.telemetry import ObserveGraphQL

from .events import product_payload


def error(message, code="BAD_USER_INPUT"):
    return GraphQLError(message, extensions={"code": code})


def parse_id(value):
    if not re.fullmatch(r"[1-9][0-9]{0,18}", value) or int(value) > 2**63 - 1:
        raise error("product_id must be a positive signed 64-bit integer")
    return int(value)


def validate_text(value, field, limit):
    value = value.strip()
    if not value or len(value) > limit:
        raise error(f"{field} must have between 1 and {limit} characters")
    return value


@strawberry.type
class Product:
    product_id: strawberry.ID
    name: str
    category: str
    price_cents: int
    active: bool
    attributes: JSON | None
    description: str | None
    # Vrai dès qu'une commande le cite (orders.events) : il ne peut plus qu'être archivé.
    ordered: bool = False

    @strawberry.field
    def status(self) -> str:
        return "active" if self.active else "inactive"

    @classmethod
    def from_document(cls, document):
        return cls(
            product_id=strawberry.ID(str(document["product_id"])),
            name=document["name"],
            category=document["category"],
            price_cents=document["price_cents"],
            active=document.get("active", document.get("status") == "active"),
            attributes=document.get("attributes"),
            description=document.get("description"),
            ordered=document.get("ordered", False),
        )


@strawberry.input
class ProductInput:
    product_id: strawberry.ID
    name: str
    category: str
    price_cents: int
    active: bool
    attributes: JSON | None = None
    description: str | None = None

    def document(self):
        if self.price_cents < 0:
            raise error("price_cents must be non-negative")
        if self.attributes is not None and not isinstance(self.attributes, dict):
            raise error("attributes must be a JSON object")
        if self.attributes is not None:
            try:
                encoded = BSON.encode(self.attributes, check_keys=True)
            except (InvalidDocument, OverflowError, RecursionError, UnicodeError):
                raise error("attributes must be a MongoDB-compatible JSON object") from None
            if len(encoded) > 65536:
                raise error("attributes must fit in 64 KiB")
        description = self.description
        if description is not None:
            description = description.strip()
            if len(description) > 4000:
                raise error("description must have at most 4000 characters")
        return {
            "product_id": parse_id(self.product_id),
            "name": validate_text(self.name, "name", 160),
            "category": validate_text(self.category, "category", 100),
            "price_cents": self.price_cents,
            "active": self.active,
            "status": "active" if self.active else "inactive",
            "attributes": self.attributes,
            "description": description,
        }


def find_and_update(products, product_id, fields):
    document = products.find_one_and_update(
        {"product_id": product_id}, {"$set": fields}, return_document=ReturnDocument.AFTER
    )
    if document is None:
        raise error("Product not found", "NOT_FOUND")
    return document


def publish(info, event_type, product_id, payload):
    events = info.context.get("events")
    if events is not None:
        events.publish(event_type, product_id, payload)


def archive(info, identifier):
    document = find_and_update(info.context["products"], identifier, {"active": False, "status": "inactive"})
    publish(info, "product_archived", identifier, {"product_id": identifier})
    return document


@strawberry.type
class Deletion:
    product_id: strawberry.ID
    outcome: str


@strawberry.type
class Query:
    @strawberry.field
    def products(
        self, info: Info, category: str | None = None, active: bool | None = None,
        search: str | None = None,
    ) -> list[Product]:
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
        try:
            cursor = info.context["products"].find(filters).sort("product_id")
            return [Product.from_document(document) for document in cursor]
        except PyMongoError:
            raise error("Catalog storage unavailable", "STORAGE_ERROR") from None

    @strawberry.field
    def product(self, info: Info, product_id: strawberry.ID) -> Product | None:
        identifier = parse_id(product_id)
        try:
            document = info.context["products"].find_one({"product_id": identifier})
        except PyMongoError:
            raise error("Catalog storage unavailable", "STORAGE_ERROR") from None
        return Product.from_document(document) if document else None


@strawberry.type
class Mutation:
    @strawberry.mutation(name="createProduct")
    def create_product(self, info: Info, input: ProductInput) -> Product:
        document = input.document()
        try:
            info.context["products"].insert_one(document)
        except DuplicateKeyError:
            raise error("product_id already exists", "CONFLICT") from None
        except PyMongoError:
            raise error("Catalog storage unavailable", "STORAGE_ERROR") from None
        publish(info, "product_created", document["product_id"], product_payload(document))
        return Product.from_document(document)

    @strawberry.mutation(name="updateProduct")
    def update_product(self, info: Info, product_id: strawberry.ID, input: ProductInput) -> Product:
        identifier = parse_id(product_id)
        fields = input.document()
        if fields.pop("product_id") != identifier:
            raise error("product_id cannot be changed")
        try:
            document = find_and_update(info.context["products"], identifier, fields)
        except PyMongoError:
            raise error("Catalog storage unavailable", "STORAGE_ERROR") from None
        publish(info, "product_updated", identifier, product_payload(document))
        return Product.from_document(document)

    @strawberry.mutation(name="archiveProduct")
    def archive_product(self, info: Info, product_id: strawberry.ID) -> Product:
        identifier = parse_id(product_id)
        try:
            return Product.from_document(archive(info, identifier))
        except PyMongoError:
            raise error("Catalog storage unavailable", "STORAGE_ERROR") from None

    @strawberry.mutation(name="deleteProduct")
    def delete_product(self, info: Info, product_id: strawberry.ID) -> Deletion:
        identifier = parse_id(product_id)
        products = info.context["products"]
        try:
            # Condition dans la suppression même : une commande lue entre-temps empêche de supprimer.
            if products.delete_one({"product_id": identifier, "ordered": {"$ne": True}}).deleted_count:
                publish(info, "product_deleted", identifier, {"product_id": identifier})
                return Deletion(product_id=strawberry.ID(str(identifier)), outcome="deleted")
            archive(info, identifier)
        except PyMongoError:
            raise error("Catalog storage unavailable", "STORAGE_ERROR") from None
        return Deletion(product_id=strawberry.ID(str(identifier)), outcome="archived")


schema = strawberry.Schema(
    query=Query, mutation=Mutation, config=StrawberryConfig(auto_camel_case=False),
    extensions=[ObserveGraphQL],
)
