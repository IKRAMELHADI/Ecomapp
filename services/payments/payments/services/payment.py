import uuid
from psycopg.errors import UniqueViolation
from psycopg_pool import ConnectionPool
from psycopg.types.json import Jsonb
import psycopg

from payments.schemas.payment import CreatePaymentRequest, PaymentResponse
from payments.models.payment import Payment
from payments.repositories.payment import PaymentRepository


class PaymentNotFound(Exception):
    pass


class PaymentConflict(Exception):
    pass


class PaymentService:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    @staticmethod
    def response(payment: Payment) -> PaymentResponse:
        return PaymentResponse(**{name: getattr(payment, name) for name in PaymentResponse.model_fields})

    def replay(self, payment: Payment, request: CreatePaymentRequest):
        if (payment.order_id, payment.amount_cents, payment.currency) != (
                request.order_id, request.amount_cents, request.currency):
            raise PaymentConflict("Cette clé d'idempotence correspond à une autre demande.")
        return self.response(payment), False

    def create(self, request: CreatePaymentRequest, key: str, correlation_id: str = None):
        try:
            # Commit (including deferred failures) occurs before returning to the controller.
            with self.pool.connection() as connection:
                repository = PaymentRepository(connection)
                existing = repository.by_key(key)
                if existing:
                    return self.replay(existing, request)
                status = "succeeded" if request.amount_cents <= 20000 else "failed"
                row = repository.insert(request.order_id, request.amount_cents, request.currency, status, key)
                if row is None:
                    # A concurrent request committed with this key during INSERT.
                    return self.replay(repository.by_key(key), request)
                
                # Write outbox event
                event_type = "payment_succeeded" if status == "succeeded" else "payment_failed"
                event_payload = {
                    "payment_id": row.id,
                    "order_id": row.order_id,
                    "amount_cents": row.amount_cents,
                    "currency": row.currency,
                    "status": row.status,
                }
                if status == "failed":
                    event_payload["reason"] = "amount_exceeds_limit"
                
                # Use provided correlation_id or generate one
                corr_id = correlation_id if correlation_id else str(uuid.uuid4())
                
                repository.write_outbox(event_type, row.id, corr_id, {
                    "payment_id": row.id,
                    "order_id": row.order_id,
                    "amount_cents": row.amount_cents,
                    "currency": row.currency,
                    "status": row.status,
                    "reason": "amount_exceeds_limit" if status == "failed" else None
                })
                
                return self.response(row), True
        except UniqueViolation as error:
            if error.diag.constraint_name == "uq_payments_success_eur_order":
                raise PaymentConflict("Un paiement accepté existe déjà pour cette commande.") from None
            raise

    def get(self, payment_id: int):
        with self.pool.connection() as connection:
            connection.execute("SET TRANSACTION READ ONLY")
            row = PaymentRepository(connection).by_id(payment_id)
            if row is None:
                raise PaymentNotFound()
            return self.response(row)
