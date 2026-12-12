from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from orders.clients.http import HttpClient
from orders.services.errors import DependencyUnavailable, StockRejected


class ReservationResult(BaseModel):
    model_config = ConfigDict(strict=True)
    id: UUID
    order_id: int
    product_id: int
    warehouse_id: int
    quantity: int
    status: Literal["reserved", "confirmed", "released"]


class PaymentResult(BaseModel):
    model_config = ConfigDict(strict=True)
    id: int = Field(gt=0)
    order_id: int
    amount_cents: int
    currency: Literal["EUR"]
    status: Literal["succeeded", "failed"]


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
        response = self.post("/v1/reservations", body, f"orders-reserve-{checkout.order_id}", correlation_id)
        if response.status_code in (404, 409):
            raise StockRejected()
        reservation = result(response, ReservationResult)
        self.validate(reservation, checkout)
        if reservation.status != "reserved":
            raise DependencyUnavailable()
        return reservation

    @staticmethod
    def validate(reservation, checkout):
        if reservation.order_id != checkout.order_id or any(
                getattr(reservation, name) != checkout.request[name] for name in ("product_id", "warehouse_id", "quantity")):
            raise DependencyUnavailable()

    def finish(self, checkout, confirm, correlation_id=None):
        action = "confirm" if confirm else "release"
        reservation = result(self.post(f"/v1/reservations/{checkout.reservation_id}/{action}", correlation_id=correlation_id), ReservationResult)
        self.validate(reservation, checkout)
        if reservation.id != checkout.reservation_id or reservation.status != ("confirmed" if confirm else "released"):
            raise DependencyUnavailable()


class PaymentsClient(HttpClient):
    def pay(self, checkout, correlation_id=None):
        body = {"order_id": checkout.order_id, "amount_cents": checkout.total_cents, "currency": "EUR"}
        payment = result(self.post("/v1/payments", body, f"orders-payment-{checkout.order_id}", correlation_id), PaymentResult)
        if payment.order_id != checkout.order_id or payment.amount_cents != checkout.total_cents:
            raise DependencyUnavailable()
        return payment
