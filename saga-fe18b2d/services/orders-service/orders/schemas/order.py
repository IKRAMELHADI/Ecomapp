from datetime import datetime
from typing import Annotated, Literal, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

PositiveInt = Annotated[int, Field(gt=0, le=2147483647)]
NonNegativeInt = Annotated[int, Field(ge=0, le=2147483647)]


class CreateOrderRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    customer_id: PositiveInt | None = Field(default=None, description="Required for staff accounts; deduced from the token for a customer")
    product_id: PositiveInt
    warehouse_id: PositiveInt | None = Field(default=None, description="Omit for automatic fulfillment")
    quantity: PositiveInt
    unit_price_cents: PositiveInt
    currency: Literal["EUR"]

    @model_validator(mode="after")
    def total_fits_postgres(self):
        if self.quantity * self.unit_price_cents > 2147483647:
            raise ValueError("Order total exceeds int32")
        return self


class PaymentChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: Literal["demo_card_accepted", "demo_card_declined", "resume"]
    method: Literal["demo_card"]


class OrderResponse(BaseModel):
    # Optional on historical wire examples. Live checkouts always supply these fields.
    correlation_id: UUID | None = None
    product_name: str | None = None
    quantity: int | None = None
    order_id: int
    created_at: datetime
    status: str
    stage: str
    total_cents: int
    currency: Literal["EUR"]
    reservation_id: UUID | None
    payment_id: int | None
    retryable: bool
    allocation_strategy: Literal["SMARTSTOCK","FIRST_FIT","MAX_AVAILABLE"] | None = None


class OrderStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["preparing", "shipped", "delivered"]


class OrderListParams(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    cursor: Optional[PositiveInt] = Field(default=None, description="Order ID cursor for pagination (exclusive)")
    limit: int = Field(default=20, ge=1, le=100, description="Maximum number of orders to return")
    status: Optional[Literal["pending","awaiting_payment","cancellation_requested","paid","preparing","shipped","delivered","payment_failed","cancelled"]] = Field(default=None, description="Filter by order status")
    customer_id: Optional[PositiveInt] = Field(default=None, description="Filter by customer ID")


class OrderListItem(BaseModel):
    order_id: int
    customer_id: int
    created_at: datetime
    status: str
    stage: str
    total_cents: int
    currency: Literal["EUR"]


class OrderListResponse(BaseModel):
    items: list[OrderListItem]
    next_cursor: Optional[PositiveInt] = None
    has_more: bool


class CustomerRegistration(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    username: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{2,63}$")
    email: str = Field(max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=12, max_length=256)


class CustomerCreated(BaseModel):
    customer_id: int
    username: str
