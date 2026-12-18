import atexit
import threading
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from orders.config import Settings
from orders.clients.business import AuthClient, InventoryClient, PaymentsClient, CatalogClient


class Runtime:
    def __init__(self, settings):
        self.pool = ConnectionPool(open=True, min_size=0, max_size=5, max_waiting=20, timeout=3,
            kwargs={"host": settings.host, "port": settings.port, "dbname": settings.database,
                    "user": settings.user, "password": settings.password, "autocommit": True,
                    "connect_timeout": 3, "options": "-c statement_timeout=3000 -c lock_timeout=3000",
                    "row_factory": dict_row})
        self.inventory = InventoryClient(settings.inventory_url, "inventory")
        self.payments = PaymentsClient(settings.payments_url, "payments")
        self.catalog = CatalogClient(settings.catalog_url, "catalog")
        self.auth = AuthClient(settings.auth_url, "auth")

    def close(self):
        self.pool.close()
        self.inventory.close()
        self.payments.close()
        self.catalog.close()
        self.auth.close()


_runtime = None
_lock = threading.Lock()


def get_runtime():
    global _runtime
    with _lock:
        if _runtime is None:
            _runtime = Runtime(Settings.from_env())
        return _runtime


def close_runtime():
    global _runtime
    with _lock:
        if _runtime is not None:
            _runtime.close()
            _runtime = None


atexit.register(close_runtime)
