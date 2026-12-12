"""Durable Saga. No network call is enclosed in a database transaction."""
import time
import uuid
from orders.repositories.order import OrderRepository
from orders.schemas.order import OrderResponse
from orders.services.errors import DependencyUnavailable, OrderError, StockRejected


def response(checkout):
    return OrderResponse(order_id=checkout.order_id,created_at=checkout.order_created_at,status=checkout.status,
                         stage=checkout.stage,total_cents=checkout.total_cents,currency=checkout.request["currency"],
                         reservation_id=checkout.reservation_id,payment_id=checkout.payment_id,
                         retryable=checkout.stage not in ("confirmed","released","stock_rejected"))


class CheckoutService:
    def __init__(self, runtime):
        self.runtime = runtime

    def get(self, order_id):
        with self.runtime.pool.connection() as connection:
            with connection.transaction():
                connection.execute("SET TRANSACTION READ ONLY")
                checkout = OrderRepository(connection).by_id(order_id)
                if checkout is None:
                    raise OrderError(404, "Commande introuvable.")
                return response(checkout)

    def create(self, body, key):
        with self.runtime.pool.connection() as connection:
            # Session lock survives local commits; each key has a single orchestrator.
            # It is automatically released by PostgreSQL if the process/connection dies.
            deadline = time.monotonic()+1
            while not connection.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,731)) AS acquired",(key,)).fetchone()["acquired"]:
                if time.monotonic() >= deadline:
                    raise OrderError(503, "Cette demande est déjà en cours ; rejouer la même clé.", retryable=True)
                time.sleep(0.02)
            try:
                repository = OrderRepository(connection)
                checkout = repository.load(key)
                created = checkout is None
                if checkout and checkout.request != body:
                    raise OrderError(409, "Cette clé d'idempotence correspond à une autre demande.")
                checkout = checkout or repository.create(key,body)

                # Generate correlation_id for the entire saga (only on first creation)
                correlation_id = uuid.uuid4()
                if created:
                    # Write order_created event
                    repository.write_outbox("order_created", checkout.order_id, correlation_id, {
                        "order_id": checkout.order_id,
                        "customer_id": checkout.request["customer_id"],
                        "currency": checkout.request["currency"],
                        "items": [{
                            "product_id": checkout.request["product_id"],
                            "quantity": checkout.request["quantity"],
                            "unit_price_cents": checkout.request["unit_price_cents"]
                        }],
                        "total_cents": checkout.total_cents,
                    })

                try:
                    if checkout.stage == "created":
                        try:
                            reservation = self.runtime.inventory.reserve(checkout, correlation_id)
                        except StockRejected:
                            checkout = repository.advance(checkout,"stock_rejected",status="cancelled")
                            # Write order_failed event
                            repository.write_outbox("order_failed", checkout.order_id, correlation_id, {
                                "order_id": checkout.order_id,
                                "status": "cancelled",
                                "total_cents": checkout.total_cents,
                                "currency": checkout.request["currency"],
                                "reason": "stock_rejected"
                            })
                        else:
                            checkout = repository.advance(checkout,"reserved",reservation_id=reservation.id)
                    if checkout.stage == "reserved":
                        payment = self.runtime.payments.pay(checkout, correlation_id)
                        checkout = repository.advance(checkout,"payment_succeeded" if payment.status=="succeeded" else "payment_failed",payment_id=payment.id)
                    if checkout.stage in ("payment_succeeded","payment_failed"):
                        confirm = checkout.stage == "payment_succeeded"
                        self.runtime.inventory.finish(checkout,confirm, correlation_id)
                        if confirm:
                            checkout = repository.advance(checkout,"confirmed",status="paid")
                            # Write order_confirmed event (only on successful payment)
                            repository.write_outbox("order_confirmed", checkout.order_id, correlation_id, {
                                "order_id": checkout.order_id,
                                "status": "paid",
                                "total_cents": checkout.total_cents,
                                "currency": checkout.request["currency"],
                            })
                        else:
                            checkout = repository.advance(checkout,"released",status="payment_failed")
                            # Write order_failed event
                            repository.write_outbox("order_failed", checkout.order_id, correlation_id, {
                                "order_id": checkout.order_id,
                                "status": "payment_failed",
                                "total_cents": checkout.total_cents,
                                "currency": checkout.request["currency"],
                                "reason": "payment_failed"
                            })
                except DependencyUnavailable:
                    # Preserve the last committed checkpoint. Never release stock while
                    # the payment result is unknown: a retry resolves it with the same key.
                    raise OrderError(503,"Parcours interrompu ; rejouer la même demande avec la même clé.",
                                     order_id=checkout.order_id,stage=checkout.stage,retryable=True) from None
                if checkout.stage == "stock_rejected":
                    raise OrderError(409,"Stock indisponible ; commande annulée.",order_id=checkout.order_id,stage=checkout.stage,retryable=False)
                return response(checkout),created
            finally:
                connection.execute("SELECT pg_advisory_unlock(hashtextextended(%s,731))",(key,))
