"""Durable Saga. No network call is enclosed in a database transaction."""
from orders.services.cart import create_cart, finish_lines, summary, event_lines
import time
import uuid
from orders.repositories.order import OrderRepository
from orders.schemas.order import OrderResponse
from orders.services.errors import DependencyUnavailable, OrderError, StockRejected
from orders.clients.business import ProductNotFound, ProductArchived as BizProductArchived


def response(checkout):
    return OrderResponse(**summary(checkout.request,checkout.stage,checkout.status,checkout.order_created_at,checkout.updated_at),
                         correlation_id=checkout.correlation_id, product_name=checkout.request.get("catalog_product_name","Article"),
                         quantity=checkout.request.get("quantity"), order_id=checkout.order_id, created_at=checkout.order_created_at, status=checkout.status,
                         stage=checkout.stage, total_cents=checkout.total_cents, currency=checkout.request["currency"],
                         allocation_strategy=checkout.request.get("allocation_strategy"),
                         reservation_id=checkout.reservation_id, payment_id=checkout.payment_id,
                         retryable=checkout.stage not in ("confirmed", "cancelled", "expired", "released", "stock_rejected", "product_not_found", "product_archived", "price_mismatch"))


# Suite après le paiement : chaque statut n'est atteint que depuis le précédent.
PREVIOUS = {"preparing": "paid", "shipped": "preparing", "out_for_delivery":"shipped", "delivered": "out_for_delivery"}


class CheckoutService:
    def __init__(self, runtime):
        self.runtime = runtime

    def get(self, order_id, customer_id=None):
        with self.runtime.pool.connection() as connection:
            with connection.transaction():
                connection.execute("SET TRANSACTION READ ONLY")
                checkout = OrderRepository(connection).by_id(order_id)
                if checkout is None:
                    raise OrderError(404, "Commande introuvable.")
                if customer_id is not None and checkout.request["customer_id"] != customer_id:
                    raise OrderError(403, "Cette commande appartient à un autre client.")
                return response(checkout)

    def advance_status(self, order_id, status):
        with self.runtime.pool.connection() as connection:
            repository = OrderRepository(connection)
            with connection.transaction():
                checkout = repository.by_id(order_id)
                if checkout is None:
                    raise OrderError(404, "Commande introuvable.")
                # Demande rejouée : la commande y est déjà, rien à publier de plus.
                if checkout.status == status:
                    return response(checkout)
                previous = PREVIOUS[status]
                if status=="delivered" and checkout.status=="shipped" and "items" not in checkout.request:
                    previous="shipped"
                if not repository.set_status(order_id, previous, status):
                    raise OrderError(409, f"Une commande au statut {checkout.status} ne peut pas passer à {status}.")
                connection.execute("UPDATE orders.checkout_requests SET updated_at=now() WHERE order_id=%s",(order_id,))
                repository.write_outbox("order_status_changed", order_id, checkout.correlation_id, {
                    "order_id": order_id, "status": status, "previous_status": previous})
            return response(repository.by_id(order_id))

    def create(self, body, key, deferred=False):
        with self.runtime.pool.connection() as connection:
            # Session lock survives local commits; each key has a single orchestrator.
            # It is automatically released by PostgreSQL if the process/connection dies.
            deadline = time.monotonic() + 1
            while not connection.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,731)) AS acquired", (key,)).fetchone()["acquired"]:
                if time.monotonic() >= deadline:
                    raise OrderError(503, "Cette demande est déjà en cours ; rejouer la même clé.", retryable=True)
                time.sleep(0.02)
            try:
                repository = OrderRepository(connection)
                checkout = repository.load(key)
                if "items" in body:
                    try:
                        order, fresh = create_cart(self.runtime, repository, body, key,
                                                  checkout.correlation_id if checkout else uuid.uuid4(), checkout)
                        return response(order), fresh
                    except DependencyUnavailable:
                        raise OrderError(503,"Réservation interrompue. Reprenez le même panier.",retryable=True) from None
                created = checkout is None
                if checkout:
                    # Compare only the original request fields (exclude validated fields added by Catalog)
                    original_fields = {"customer_id", "product_id", "warehouse_id", "quantity", "unit_price_cents", "currency"}
                    stored_original = {k: v for k, v in checkout.request.items() if k in original_fields}
                    if stored_original != body:
                        raise OrderError(409, "Cette clé d'idempotence correspond à une autre demande.")

                # Generate correlation_id for the entire saga
                correlation_id = checkout.correlation_id if checkout else uuid.uuid4()

                # Validate product with Catalog and get canonical price (before creating order)
                if created:
                    # Validate customer exists
                    if not repository.validate_customer(body["customer_id"]):
                        raise OrderError(404, "Client introuvable.")

                    # Validate product with Catalog and get canonical price
                    try:
                        validation = self.runtime.catalog.validate_product(body["product_id"], correlation_id)
                    except ProductNotFound:
                        raise OrderError(404, "Produit introuvable.", stage="product_not_found", retryable=False)
                    except BizProductArchived:
                        raise OrderError(409, "Produit archivé ; commande annulée.", stage="product_archived", retryable=False)
                    except DependencyUnavailable:
                        raise OrderError(503, "Service Catalogue temporairement indisponible ; réessayez plus tard.", retryable=True)

                    # Check price matches catalog
                    catalog_price = validation.validated_price_cents
                    client_price = body["unit_price_cents"]
                    if catalog_price != client_price:
                        raise OrderError(409, f"Prix invalide. Prix catalogue: {catalog_price} centimes, prix fourni: {client_price} centimes.", stage="price_mismatch", retryable=False)

                    # Create checkout with validated request
                    validated_request = dict(body)
                    if deferred:
                        validated_request["deferred"] = True
                    validated_request["unit_price_cents"] = catalog_price
                    validated_request["validated_price_cents"] = catalog_price
                    validated_request["catalog_product_name"] = validation.product.name
                    with connection.transaction():
                        checkout = repository.create(key, validated_request, correlation_id)

                        # Write order_created event with validated price
                        repository.write_outbox("order_created", checkout.order_id, correlation_id, {
                            "order_id": checkout.order_id,
                            "customer_id": checkout.request["customer_id"],
                            "currency": checkout.request["currency"],
                            "items": [{
                                "product_id": checkout.request["product_id"],
                                "warehouse_id": checkout.request["warehouse_id"],
                                "quantity": checkout.request["quantity"],
                                "unit_price_cents": catalog_price
                            }],
                            "total_cents": checkout.total_cents,
                        })
                else:
                    # For retries, check terminal stages first
                    terminal_stages = {
                        "stock_rejected": (409, "Stock indisponible ; commande annulée."),
                        "product_not_found": (404, "Produit introuvable."),
                        "product_archived": (409, "Produit archivé ; commande annulée."),
                        "price_mismatch": (409, "Prix invalide."),
                        "confirmed": (200, None),
                        "released": (200, "Paiement échoué ; stock libéré."),
                    }
                    if checkout.stage in terminal_stages:
                        status, detail = terminal_stages[checkout.stage]
                        if status == 200:
                            return response(checkout), False
                        raise OrderError(status, detail, stage=checkout.stage, order_id=checkout.order_id, retryable=False)

                try:
                    if checkout.stage == "created":
                        try:
                            reservation = self.runtime.inventory.reserve(checkout, correlation_id)
                        except StockRejected:
                            with connection.transaction():
                                checkout = repository.advance(checkout, "stock_rejected", status="cancelled")
                                repository.write_outbox("order_failed", checkout.order_id, correlation_id, {
                                    "order_id": checkout.order_id,
                                    "status": "cancelled",
                                    "total_cents": checkout.total_cents,
                                    "currency": checkout.request["currency"],
                                    "reason": "stock_rejected"
                                })
                            raise OrderError(409, "Stock indisponible ; commande annulée.", stage="stock_rejected", order_id=checkout.order_id, retryable=False)
                        else:
                            with connection.transaction():
                                if checkout.request["warehouse_id"] is None:
                                    repository.update_request(key, {
                                        **checkout.request, "allocated_warehouse_id": reservation.warehouse_id,
                                        "allocation_strategy": reservation.allocation_strategy,
                                    })
                                if checkout.request.get("deferred"):
                                    checkout = repository.advance(checkout, "awaiting_payment", reservation_id=reservation.id,
                                                                  status="awaiting_payment")
                                else:
                                    checkout = repository.advance(checkout, "reserved", reservation_id=reservation.id)
                    if checkout.request.get("deferred"):
                        return response(checkout), created
                    checkout = self.settle(connection, repository, checkout)
                except DependencyUnavailable:
                    raise OrderError(503, "Parcours interrompu ; rejouer la même demande avec la même clé.",
                                     order_id=checkout.order_id, stage=repository.load(key).stage, retryable=True) from None
                return response(checkout), created
            finally:
                connection.execute("SELECT pg_advisory_unlock(hashtextextended(%s,731))", (key,))

    def settle(self, connection, repository, checkout):
        correlation_id = checkout.correlation_id
        if checkout.stage == "reserved":
            payment = self.runtime.payments.pay(checkout, correlation_id)
            checkout = repository.advance(checkout, "payment_succeeded" if payment.status == "succeeded" else "payment_failed", payment_id=payment.id)
        if checkout.stage in ("payment_succeeded", "payment_failed"):
            confirm = checkout.stage == "payment_succeeded"
            multi = "items" in checkout.request
            if multi:
                finish_lines(self.runtime.inventory,repository,checkout,"confirmed" if confirm else "released")
            else:
                self.runtime.inventory.finish(checkout, confirm, correlation_id)
            if confirm:
                with connection.transaction():
                    checkout = repository.advance(checkout, "confirmed", status="paid")
                    repository.write_outbox("order_confirmed", checkout.order_id, correlation_id, {
                        **({"items":event_lines(checkout)} if multi else {}),
                        "order_id": checkout.order_id,
                        "status": "paid",
                        **{k: checkout.request[k] for k in ("allocated_warehouse_id", "allocation_strategy")
                           if k in checkout.request},
                        "total_cents": checkout.total_cents,
                        "currency": checkout.request["currency"],
                    })
            else:
                with connection.transaction():
                    checkout = repository.advance(checkout, "released", status="payment_failed")
                    repository.write_outbox("order_failed", checkout.order_id, correlation_id, {
                        **({"items":event_lines(checkout)} if multi else {}),
                        "order_id": checkout.order_id,
                        "status": "payment_failed",
                        "total_cents": checkout.total_cents,
                        "currency": checkout.request["currency"],
                        "reason": "payment_failed"
                    })
        return checkout

    def action(self, order_id, customer_id, key, choice=None, step=False):
        with self.runtime.pool.connection() as connection:
            repo = OrderRepository(connection)
            row = repo.by_id(order_id)
            if row is None:
                raise OrderError(404, "Commande introuvable.")
            if customer_id is not None and row.request["customer_id"] != customer_id:
                raise OrderError(403, "Accès refusé.")
            lock = (row.idempotency_key,)
            if not connection.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,731)) AS acquired", lock).fetchone()["acquired"]:
                raise OrderError(503, "Opération en cours.", retryable=True)
            try:
                row = repo.by_id(order_id)
                if choice is not None:
                    if choice == "resume":
                        choice = row.request.get("demo_token")
                        if not choice:
                            raise OrderError(409, "Choisissez une carte fictive.")
                    if row.stage == "expired" or row.request.get("expiring"):
                        raise OrderError(409, "Délai de paiement dépassé. Réservation libérée.")
                    if row.request.get("demo_token", choice) != choice:
                        raise OrderError(409, "Un autre choix de paiement est déjà enregistré.")
                    if row.stage in ("confirmed", "released") and row.request.get("demo_token"):
                        return response(row)
                    if row.stage == "awaiting_payment":
                        with connection.transaction():
                            repo.update_request(row.idempotency_key, {**row.request, "demo_token": choice, "pay_key": key})
                            row = repo.advance(row, "reserved")
                    if row.stage not in ("reserved","payment_succeeded","payment_failed") or not row.request.get("demo_token"):
                        raise OrderError(409, "Cette commande ne peut pas être payée.")
                    return response(self.settle(connection, repo, row))
                if row.stage == "cancelled":
                    return response(row)
                payload = dict(order_id=order_id, total_cents=row.total_cents, currency="EUR")
                if "items" in row.request:
                    payload["items"]=event_lines(row)
                if row.stage == "confirmed":
                    with connection.transaction():
                        if not repo.set_status(order_id, "paid", "cancellation_requested"):
                            raise OrderError(409, "Annulation impossible à cette étape.")
                        repo.update_request(row.idempotency_key, {**row.request, "cancel_key": key})
                        row = repo.advance(row, "refund_processing")
                        repo.write_outbox("order_cancellation_requested", order_id, row.correlation_id,
                                          dict(payload, status=row.status))
                    if step:
                        return response(row)
                if row.stage == "refund_processing":
                    self.runtime.payments.refund(row, row.request["cancel_key"])
                    row = repo.advance(row, "stock_restoration_processing",
                                       status="cancellation_in_progress" if "items" in row.request else None)
                    if step:
                        return response(row)
                if row.stage != "stock_restoration_processing":
                    raise OrderError(409, "Seule une commande payée peut être annulée.")
                if "items" in row.request:
                    finish_lines(self.runtime.inventory,repo,row,"restored")
                else:
                    self.runtime.inventory.restore(row, row.request["cancel_key"])
                with connection.transaction():
                    row = repo.advance(row, "cancelled", status="cancelled")
                    repo.write_outbox("order_cancelled", order_id, row.correlation_id, dict(payload, status=row.status))
                return response(row)
            except DependencyUnavailable:
                raise OrderError(503, "Opération interrompue. Reprenez cette étape.", stage=row.stage, retryable=True) from None
            finally:
                connection.execute("SELECT pg_advisory_unlock(hashtextextended(%s,731))", lock)

    def expire(self, order_id):
        with self.runtime.pool.connection() as connection:
            repo = OrderRepository(connection)
            row = repo.by_id(order_id)
            if row is None or row.stage != "awaiting_payment":
                return False
            lock = (row.idempotency_key,)
            # Un paiement en cours garde le verrou : la commande sera revue au passage suivant.
            if not connection.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,731)) AS acquired", lock).fetchone()["acquired"]:
                return False
            try:
                row = repo.by_id(order_id)
                if row.stage != "awaiting_payment":
                    return False
                if not row.request.get("expiring"):
                    # Posé avant toute libération : une reprise après coupure ne peut plus mener au paiement.
                    repo.update_request(row.idempotency_key, {**row.request, "expiring": True})
                    row = repo.by_id(order_id)
                if "items" in row.request:
                    finish_lines(self.runtime.inventory, repo, row, "released")
                else:
                    self.runtime.inventory.finish(row, False, row.correlation_id)
                with connection.transaction():
                    row = repo.advance(row, "expired", status="cancelled")
                    payload = dict(order_id=order_id, currency="EUR", total_cents=row.total_cents,
                                   status="cancelled", reason="payment_timeout")
                    if "items" in row.request:
                        payload["items"] = event_lines(row)
                    repo.write_outbox("order_failed", order_id, row.correlation_id, payload)
                return True
            finally:
                connection.execute("SELECT pg_advisory_unlock(hashtextextended(%s,731))", lock)
