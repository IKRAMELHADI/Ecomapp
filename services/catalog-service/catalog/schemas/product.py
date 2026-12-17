import re

import strawberry
from bson import BSON
from bson.errors import InvalidDocument
from graphql import GraphQLError
from strawberry.scalars import JSON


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


@strawberry.type
class Deletion:
    product_id: strawberry.ID
    outcome: str
