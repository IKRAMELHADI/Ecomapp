from datetime import date

from pydantic import BaseModel

from app.schemas.dashboard import TableSource


class Recommendation(BaseModel):
    rank: int
    product_id: int
    reason: str
    category: str
    avg_price_cents: int
    currency: str
    orders_in_window: int


class RecommendationList(BaseModel):
    product_id: int | None
    fallback: bool
    model: str
    window_days: int
    as_of: date
    recommendations: list[Recommendation]
    source: TableSource
