"""SQL only: the caller owns the connection and transaction."""
import uuid
from psycopg import Connection
from psycopg.types.json import Jsonb
from payments.models.payment import Payment


def payment_from_row(row) -> Payment | None:
    return Payment(**row) if row is not None else None


class PaymentRepository:
    COLUMNS = "id, order_id, amount_cents, currency, status, created_at, idempotency_key"

    def __init__(self, connection: Connection):
        self.connection = connection

    def by_key(self, key: str) -> Payment | None:
        return payment_from_row(self.connection.execute(
            f"SELECT {self.COLUMNS} FROM payments.payments WHERE idempotency_key = %s", (key,)).fetchone())

    def by_id(self, payment_id: int) -> Payment | None:
        return payment_from_row(self.connection.execute(
            f"SELECT {self.COLUMNS} FROM payments.payments WHERE id = %s", (payment_id,)).fetchone())

    def insert(self, order_id: int, amount_cents: int, currency: str, status: str, key: str) -> Payment | None:
        return payment_from_row(self.connection.execute(
            f"""INSERT INTO payments.payments(order_id, amount_cents, currency, status, idempotency_key)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (idempotency_key) DO NOTHING RETURNING {self.COLUMNS}""",
            (order_id, amount_cents, currency, status, key)).fetchone())

    def write_outbox(self, event_type: str, aggregate_id: int, correlation_id: str, payload: dict):
        event_id = uuid.uuid4()
        self.connection.execute("""
            INSERT INTO payments.outbox (event_id, event_type, event_time, aggregate_id, correlation_id, payload)
            VALUES (%s, %s, NOW(), %s, %s, %s)
        """, (str(uuid.uuid4()), event_type, str(aggregate_id), str(correlation_id), Jsonb(payload)))
