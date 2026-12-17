"""Explicit database settings; .env is never read implicitly."""
from dataclasses import dataclass, field
import os


@dataclass(frozen=True)
class Settings:
    password: str = field(repr=False)
    host: str = "127.0.0.1"
    port: int = 5433
    database: str = "aquasave"
    user: str = "payments_service"

    def __post_init__(self):
        if not self.password:
            raise ValueError("PAYMENTS_DB_PASSWORD is required")
        if self.user != "payments_service":
            raise ValueError("Payments must use the payments_service role")
        if not 1 <= self.port <= 65535:
            raise ValueError("PAYMENTS_DB_PORT must be between 1 and 65535")

    @classmethod
    def from_env(cls):
        return cls(password=os.environ.get("PAYMENTS_DB_PASSWORD", ""),
                   host=os.environ.get("PAYMENTS_DB_HOST", "127.0.0.1"),
                   port=int(os.environ.get("PAYMENTS_DB_PORT", "5433")),
                   database=os.environ.get("PAYMENTS_DB_NAME", "aquasave"),
                   user=os.environ.get("PAYMENTS_DB_USER", "payments_service"))
