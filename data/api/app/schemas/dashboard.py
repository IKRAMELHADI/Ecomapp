from datetime import date, datetime

from pydantic import BaseModel


class HourPoint(BaseModel):
    hour: datetime
    orders: int
    revenue_cents: int


class TableSource(BaseModel):
    table: str
    version: int | None
    last_update: datetime | None
    age_seconds: int | None
    status: str


class StockSource(BaseModel):
    status: str
    read_at: datetime | None
    products: int | None
    out_of_stock: int | None
    low_stock_lines: int | None


class LowStockLine(BaseModel):
    product_id: int
    warehouse_id: int
    available_quantity: int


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
    low_stock: list[LowStockLine] | None
    sources: Sources


class Alert(BaseModel):
    alert_id: str
    type: str
    severity: str
    product_id: int | None
    warehouse_id: int | None
    window_start: datetime
    window_end: datetime
    value: int
    threshold: int
    message: str
    detected_at: datetime
    updated_at: datetime


class AlertSources(BaseModel):
    pics: TableSource
    stock: TableSource


class AlertList(BaseModel):
    since: datetime
    alerts: list[Alert]
    sources: AlertSources
