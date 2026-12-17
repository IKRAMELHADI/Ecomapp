from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class Checkout:
    idempotency_key: str = field(repr=False)
    order_id: int
    order_created_at: datetime
    request: dict
    stage: str
    reservation_id: UUID | None
    payment_id: int | None
    status: str
    total_cents: int
    correlation_id: UUID
    updated_at: datetime | None = None
