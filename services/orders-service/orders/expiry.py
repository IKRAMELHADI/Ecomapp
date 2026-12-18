import logging
import os
import signal
import threading

import psycopg
from psycopg_pool import PoolTimeout

from orders.clients.runtime import get_runtime
from orders.repositories.order import OrderRepository
from orders.services.checkout import CheckoutService
from orders.services.errors import DependencyUnavailable

# Au-delà de ce délai sans paiement, le stock réservé revient à la vente.
TIMEOUT_MINUTES = max(1, int(os.environ.get("ORDERS_PAYMENT_TIMEOUT_MINUTES", "15")))
INTERVAL = float(os.environ.get("ORDERS_EXPIRY_INTERVAL_SECONDS", "60"))
log = logging.getLogger("orders.expiry")


def sweep(runtime, minutes=TIMEOUT_MINUTES):
    with runtime.pool.connection() as connection:
        due = OrderRepository(connection).overdue(minutes)
    service = CheckoutService(runtime)
    expired = 0
    for order_id in due:
        try:
            expired += service.expire(order_id)
        except DependencyUnavailable:
            log.warning("commande %s : Stock indisponible, nouvel essai au prochain passage", order_id)
    return expired


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    runtime = get_runtime()
    log.info("expiration après %s min sans paiement, passage toutes les %s s", TIMEOUT_MINUTES, INTERVAL)
    while not stop.is_set():
        try:
            expired = sweep(runtime)
            if expired:
                log.info("%s commande(s) expirée(s), réservations libérées", expired)
        except (psycopg.Error, PoolTimeout):
            log.warning("PostgreSQL indisponible, nouvel essai au prochain passage")
        stop.wait(INTERVAL)


if __name__ == "__main__":
    main()
