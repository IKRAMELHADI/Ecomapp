"""Payment persisted in PostgreSQL; no HTTP or database connection concerns."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


@dataclass(frozen=True)
class Payment:
    id: int
    order_id: int
    amount_cents: int
    currency: Literal["EUR", "BRL"]
    status: Literal["pending", "succeeded", "failed", "refunded"]
    created_at: datetime
    idempotency_key: str | None = field(repr=False)
