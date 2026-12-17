import strawberry
from pymongo.errors import PyMongoError
from strawberry.schema.config import StrawberryConfig
from strawberry.types import Info

from catalog.core.telemetry import ObserveGraphQL
from catalog.schemas.product import Deletion, Product, ProductInput, error, parse_id
from catalog.services import products as catalog


def storage(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except PyMongoError:
        raise error("Catalog storage unavailable", "STORAGE_ERROR") from None


@strawberry.type
class Query:
    @strawberry.field
    def products(
        self, info: Info, category: str | None = None, active: bool | None = None,
        search: str | None = None,
    ) -> list[Product]:
        documents = storage(catalog.list_products, info.context["products"], category, active, search)
        return [Product.from_document(document) for document in documents]

    @strawberry.field
    def product(self, info: Info, product_id: strawberry.ID) -> Product | None:
        document = storage(catalog.get_product, info.context["products"], parse_id(product_id))
        return Product.from_document(document) if document else None


@strawberry.type
class Mutation:
    @strawberry.mutation(name="createProduct")
    def create_product(self, info: Info, input: ProductInput) -> Product:
        document = storage(catalog.create, info.context["products"], info.context.get("events"), input.document())
        return Product.from_document(document)

    @strawberry.mutation(name="updateProduct")
    def update_product(self, info: Info, product_id: strawberry.ID, input: ProductInput) -> Product:
        identifier = parse_id(product_id)
        fields = input.document()
        if fields.pop("product_id") != identifier:
            raise error("product_id cannot be changed")
        document = storage(catalog.update, info.context["products"], info.context.get("events"), identifier, fields)
        return Product.from_document(document)

    @strawberry.mutation(name="archiveProduct")
    def archive_product(self, info: Info, product_id: strawberry.ID) -> Product:
        document = storage(catalog.archive, info.context["products"], info.context.get("events"), parse_id(product_id))
        return Product.from_document(document)

    @strawberry.mutation(name="deleteProduct")
    def delete_product(self, info: Info, product_id: strawberry.ID) -> Deletion:
        identifier = parse_id(product_id)
        outcome = storage(catalog.delete, info.context["products"], info.context.get("events"), identifier)
        return Deletion(product_id=strawberry.ID(str(identifier)), outcome=outcome)


schema = strawberry.Schema(
    query=Query, mutation=Mutation, config=StrawberryConfig(auto_camel_case=False),
    extensions=[ObserveGraphQL],
)
