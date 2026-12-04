from psycopg.errors import UniqueViolation
from psycopg_pool import ConnectionPool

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

    def create(self, request: CreatePaymentRequest, key: str):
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
