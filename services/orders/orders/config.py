from dataclasses import dataclass, field
import os
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Settings:
    password: str = field(repr=False)
    host: str = "127.0.0.1"
    port: int = 5433
    database: str = "aquasave"
    user: str = "orders_service"
    inventory_url: str = "http://127.0.0.1:8081"
    payments_url: str = "http://127.0.0.1:8082"
    catalog_url: str = "http://127.0.0.1:8080"
    auth_url: str = "http://127.0.0.1:8084"

    def __post_init__(self):
        if not self.password or self.user != "orders_service" or not 1 <= self.port <= 65535:
            raise ValueError("Orders requires the orders_service account and valid database settings")
        for value in (self.inventory_url, self.payments_url, self.catalog_url, self.auth_url):
            url = urlsplit(value)
            if url.scheme not in ("http", "https") or not url.netloc or url.username or url.password or url.query or url.fragment:
                raise ValueError("Invalid interservice URL")

    @classmethod
    def from_env(cls):
        return cls(password=os.environ.get("ORDERS_DB_PASSWORD", ""),
                   host=os.environ.get("ORDERS_DB_HOST", "127.0.0.1"),
                   port=int(os.environ.get("ORDERS_DB_PORT", "5433")),
                   database=os.environ.get("ORDERS_DB_NAME", "aquasave"),
                   user=os.environ.get("ORDERS_DB_USER", "orders_service"),
                   inventory_url=os.environ.get("INVENTORY_URL", "http://127.0.0.1:8081"),
                   payments_url=os.environ.get("PAYMENTS_URL", "http://127.0.0.1:8082"),
                   catalog_url=os.environ.get("CATALOG_URL", "http://127.0.0.1:8080"),
                   auth_url=os.environ.get("AUTH_URL", "http://127.0.0.1:8084"))
