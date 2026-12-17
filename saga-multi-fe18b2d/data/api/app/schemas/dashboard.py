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
    paniers: TableSource


class Summary(BaseModel):
    date: date
    orders: int
    revenue_cents: int
    average_basket_cents: int | None
    currency: str
    orders_by_hour: list[HourPoint]
    stockout_rate_pct: float | None
    low_stock: list[LowStockLine] | None
    abandoned_carts: int | None
    cart_abandonment_rate_pct: float | None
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
    threshold: int | None
    message: str
    detected_at: datetime
    updated_at: datetime


class AlertSources(BaseModel):
    pics: TableSource
    stock: TableSource
    entrepots: TableSource
    paiements: TableSource
    pics_paiement: TableSource
    paniers: TableSource


class AlertList(BaseModel):
    since: datetime
    alerts: list[Alert]
    sources: AlertSources


class WarehouseFill(BaseModel):
    warehouse_id: int
    stock_quantity: int
    capacity_units: int
    fill_rate_pct: float
    status: str
    last_event_at: datetime


class WarehouseList(BaseModel):
    threshold_pct: int
    warehouses: list[WarehouseFill]
    source: TableSource


class ServiceHealth(BaseModel):
    id: str
    name: str
    status: str
    requests_5m: float | None
    error_ratio_5m: float | None
    p95_seconds_5m: float | None
    alert_firing: bool


class ServiceList(BaseModel):
    observed_at: datetime
    services: list[ServiceHealth]
