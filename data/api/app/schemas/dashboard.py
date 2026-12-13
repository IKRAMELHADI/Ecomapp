from datetime import date, datetime

from pydantic import BaseModel


class HourPoint(BaseModel):
    hour: datetime
    orders: int
    revenue_cents: int


class TableSource(BaseModel):
    table: str
    version: int
    last_update: datetime | None
    age_seconds: int | None
    status: str


class StockSource(BaseModel):
    status: str
    read_at: datetime | None
    products: int | None
    out_of_stock: int | None


class Sources(BaseModel):
    orders: TableSource
    stock: StockSource


class Summary(BaseModel):
    date: date
    orders: int
    revenue_cents: int
    average_basket_cents: int | None
    currency: str
    orders_by_hour: list[HourPoint]
    stockout_rate_pct: float | None
    sources: Sources


class Alert(BaseModel):
    alert_id: str
    type: str
    severity: str
    window_start: datetime
    window_end: datetime
    value: int
    threshold: int
    message: str
    detected_at: datetime
    updated_at: datetime


class AlertList(BaseModel):
    since: datetime
    alerts: list[Alert]
    source: TableSource
