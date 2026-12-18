from typing import Literal, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, field_validator

from orders.clients.http import HttpClient
from orders.services.errors import DependencyUnavailable, StockRejected


class ReservationResult(BaseModel):
    model_config = ConfigDict(strict=True)
    id: UUID
    order_id: int
    product_id: int
    warehouse_id: int = Field(gt=0)
    allocation_strategy: Literal["SMARTSTOCK","FIRST_FIT","MAX_AVAILABLE"] | None = None
    quantity: int
    status: Literal["reserved", "confirmed", "released"]


class StockLine(BaseModel):
    product_id: int
    warehouse_id: int
    available_quantity: int = Field(ge=0)


STOCK_LINES = TypeAdapter(list[StockLine])


class PaymentResult(BaseModel):
    model_config = ConfigDict(strict=True)
    id: int = Field(gt=0)
    order_id: int
    amount_cents: int
    currency: Literal["EUR"]
    status: Literal["succeeded", "failed"]


class Product(BaseModel):
    model_config = ConfigDict(strict=True)
    product_id: int
    name: str
    category: str
    price_cents: int
    active: bool
    attributes: Optional[dict] = None
    description: Optional[str] = None

    @field_validator("product_id", mode="before")
    @classmethod
    def parse_product_id(cls, v):
        if isinstance(v, str):
            return int(v)
        return v


class ProductValidationResult(BaseModel):
    model_config = ConfigDict(strict=True)
    product: Product
    validated_price_cents: int


def result(response, schema):
    if response.status_code not in (200, 201):
        raise DependencyUnavailable()
    try:
        return schema.model_validate_json(response.content)
    except ValidationError:
        raise DependencyUnavailable() from None


class InventoryClient(HttpClient):
    def reserve(self, checkout, correlation_id=None):
        body = {name: checkout.request[name] for name in ("product_id", "warehouse_id", "quantity")}
        body["order_id"] = checkout.order_id
        response = self.post("/v1/reservations", body, checkout.request.get("line_key", f"orders-reserve-{checkout.order_id}"), correlation_id)
        if response.status_code in (404, 409):
            raise StockRejected()
        reservation = result(response, ReservationResult)
        self.validate(reservation, checkout)
        if checkout.request["warehouse_id"] is None and not reservation.allocation_strategy:
            raise DependencyUnavailable()
        if reservation.status != "reserved":
            raise DependencyUnavailable()
        return reservation

    @staticmethod
    def validate(reservation, checkout):
        if reservation.order_id != checkout.order_id or any(
                getattr(reservation, name) != checkout.request[name] for name in ("product_id", "quantity")):
            raise DependencyUnavailable()

        expected = checkout.request.get("allocated_warehouse_id", checkout.request["warehouse_id"])
        if expected is not None and reservation.warehouse_id != expected:
            raise DependencyUnavailable()

    def finish(self, checkout, confirm, correlation_id=None):
        action = "confirm" if confirm else "release"
        reservation = result(self.post(f"/v1/reservations/{checkout.reservation_id}/{action}", correlation_id=correlation_id), ReservationResult)
        self.validate(reservation, checkout)
        if reservation.id != checkout.reservation_id or reservation.status != ("confirmed" if confirm else "released"):
            raise DependencyUnavailable()


    def available(self, product_id):
        response = self.get("/v1/inventory", {"product_id": product_id})
        if response.status_code != 200:
            raise DependencyUnavailable()
        try:
            rows = STOCK_LINES.validate_json(response.content)
        except ValidationError:
            raise DependencyUnavailable() from None
        return sum(row.available_quantity for row in rows)

    def restore(self, checkout, key):
        res = result(self.post(f"/v1/reservations/{checkout.reservation_id}/restore", key=key,
                               correlation_id=checkout.correlation_id), Restored)
        self.validate(res, checkout)
        if res.id != checkout.reservation_id:
            raise DependencyUnavailable()


class Restored(ReservationResult):
    status: Literal["restored"]


class Refunded(PaymentResult):
    status: Literal["refunded"]


class PaymentsClient(HttpClient):
    def refund(self, checkout, key):
        res = result(self.post(f"/v1/payments/{checkout.payment_id}/refund", key=key,
                               correlation_id=checkout.correlation_id), Refunded)
        if (res.id, res.order_id, res.amount_cents) != (checkout.payment_id, checkout.order_id, checkout.total_cents):
            raise DependencyUnavailable()

    def pay(self, checkout, correlation_id=None):
        body = {"order_id": checkout.order_id, "amount_cents": checkout.total_cents, "currency": "EUR"}
        if "demo_token" in checkout.request:
            body["demo_token"] = checkout.request["demo_token"]
        key = checkout.request.get("pay_key", f"orders-payment-{checkout.order_id}")
        payment = result(self.post("/v1/payments", body, key, correlation_id), PaymentResult)
        if payment.order_id != checkout.order_id or payment.amount_cents != checkout.total_cents:
            raise DependencyUnavailable()
        return payment


class CatalogClient(HttpClient):
    def validate_product(self, product_id: int, correlation_id=None):
        query = """
        query GetProduct($product_id: ID!) {
            product(product_id: $product_id) {
                product_id
                name
                category
                price_cents
                active
                attributes
                description
            }
        }
        """
        body = {"query": query, "variables": {"product_id": str(product_id)}}
        response = self.post("/graphql", body, f"orders-catalog-validate-{product_id}", correlation_id)
        if response.status_code not in (200, 201):
            raise DependencyUnavailable()
        try:
            data = response.json()
        except Exception:
            raise DependencyUnavailable()
        if "errors" in data:
            error = data["errors"][0]
            if error.get("extensions", {}).get("code") == "NOT_FOUND":
                raise ProductNotFound()
            if error.get("extensions", {}).get("code") == "STORAGE_ERROR":
                raise DependencyUnavailable()
            raise DependencyUnavailable()
        product_data = data.get("data", {}).get("product")
        if product_data is None:
            raise ProductNotFound()
        product = Product(**product_data)
        if not product.active:
            raise ProductArchived()
        return ProductValidationResult(product=product, validated_price_cents=product.price_cents)


class AccountExists(Exception):
    pass


class AuthClient(HttpClient):
    def create_customer(self, username, password, customer_id):
        body = {"username": username, "password": password, "customer_id": customer_id}
        response = self.post("/v1/internal/customers", body)
        if response.status_code == 409:
            raise AccountExists()
        if response.status_code != 201:
            raise DependencyUnavailable()


class ProductNotFound(Exception):
    pass


class ProductArchived(Exception):
    pass
