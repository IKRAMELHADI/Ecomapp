"""PostgreSQL connection client configuration; SQL belongs in repositories."""
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from payments.config import Settings


def create_pool(settings: Settings) -> ConnectionPool:
    # Lazy connections allow controlled 503 responses while PostgreSQL is down.
    return ConnectionPool(open=False, min_size=0, max_size=5, timeout=3, max_waiting=20,
                          kwargs={"host": settings.host, "port": settings.port,
                                  "dbname": settings.database, "user": settings.user,
                                  "password": settings.password, "connect_timeout": 3,
                                  "options": "-c statement_timeout=3000 -c lock_timeout=3000",
                                  "row_factory": dict_row})
