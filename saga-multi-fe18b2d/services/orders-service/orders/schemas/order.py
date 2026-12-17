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


class CartLine(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    product_id: PositiveInt
    quantity: PositiveInt
    unit_price_cents: PositiveInt


class CartRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    customer_id: PositiveInt | None = None
    currency: Literal["EUR"]
    items: list[CartLine] = Field(min_length=1,max_length=50)

    @model_validator(mode="after")
    def check_lines(self):
        if len({x.product_id for x in self.items}) != len(self.items):
            raise ValueError("Duplicate reference")
        if sum(x.quantity*x.unit_price_cents for x in self.items)>2147483647:
            raise ValueError("Order total exceeds int32")
        return self


class PublicLine(CartLine):
    product_name: str
    line_total_cents: int
    reservation_status: str


class Delivery(BaseModel):
    method: str
    status: str
    earliest: str | None
    latest: str | None
    updated_at: datetime


class CommercialStock(BaseModel):
    product_id: PositiveInt
    availability: Literal["in_stock","low_stock","out_of_stock"]
    remaining_units: int | None = None


class AdminLine(PublicLine):
    reservation_id: UUID | None = None
    allocation_strategy: str | None = None


class SagaEvent(BaseModel):
    event_id: UUID
    event_type: str
    event_time: datetime
    service: str
    product_id: str | None
    status: str | None
    published: bool
    published_at: datetime | None
    attempts: int


class Timeline(BaseModel):
    correlation_id: UUID
    items: list[AdminLine]
    events: list[SagaEvent]
    stage: str
    status: str
    total_cents: int
    payment_status: str
    interrupted_product_id: int | None = None


class PaymentChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: Literal["demo_card_accepted", "demo_card_declined", "resume"]
    method: Literal["demo_card"]


class Summary(BaseModel):
    items: list[PublicLine] = Field(default_factory=list)
    delivery: Delivery | None = None
    subtotal_cents: int | None = None
    shipping_cents: int = 0
    payment_status: Literal["pending","succeeded","failed","refunded","not_started"] = "pending"
    payment_method: str | None = None


class OrderResponse(Summary):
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
    status: Literal["preparing", "shipped", "out_for_delivery", "delivered"]


class OrderListParams(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    cursor: Optional[PositiveInt] = Field(default=None, description="Order ID cursor for pagination (exclusive)")
    limit: int = Field(default=20, ge=1, le=100, description="Maximum number of orders to return")
    status: Optional[Literal["pending","awaiting_payment","cancellation_requested","paid","preparing","shipped","out_for_delivery","cancellation_in_progress","delivered","payment_failed","cancelled"]] = Field(default=None, description="Filter by order status")
    customer_id: Optional[PositiveInt] = Field(default=None, description="Filter by customer ID")


class OrderListItem(Summary):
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
