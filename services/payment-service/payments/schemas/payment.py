"""Strict HTTP input/output schemas, independent of persistence models."""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

PositiveInt32 = Annotated[int, Field(gt=0, le=2147483647)]


class ProblemResponse(BaseModel):
    type: Literal["about:blank"]
    title: str
    status: int
    detail: str
    instance: str
    errors: list[dict[str, str]] | None = None


class CreatePaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    demo_token: Literal["demo_card_accepted","demo_card_declined"] | None = None
    order_id: PositiveInt32
    amount_cents: PositiveInt32
    currency: Literal["EUR"]


class PaymentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: int
    order_id: int
    amount_cents: int
    currency: Literal["EUR", "BRL"]
    status: Literal["pending", "succeeded", "failed", "refunded"]
    created_at: datetime

    @computed_field
    @property
    def decline_reason(self) -> str | None:
        if self.status == "failed" and self.currency == "EUR" and self.amount_cents > 20000:
            return "amount_exceeds_limit"
        return None
