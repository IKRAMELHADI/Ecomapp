from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

PositiveInt = Annotated[int, Field(gt=0, le=2147483647)]


class CreateOrderRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    customer_id: PositiveInt
    product_id: PositiveInt
    warehouse_id: PositiveInt
    quantity: PositiveInt
    unit_price_cents: PositiveInt
    currency: Literal["EUR"]

    @model_validator(mode="after")
    def total_fits_postgres(self):
        if self.quantity * self.unit_price_cents > 2147483647:
            raise ValueError("Order total exceeds int32")
        return self


class OrderResponse(BaseModel):
    order_id: int
    created_at: datetime
    status: str
    stage: str
    total_cents: int
    currency: Literal["EUR"]
    reservation_id: UUID | None
    payment_id: int | None
    retryable: bool
