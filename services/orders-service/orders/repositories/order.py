import uuid
from psycopg.types.json import Jsonb
from orders.models.checkout import Checkout
from orders.services.errors import OrderError


class OrderRepository:
    SELECT = """SELECT c.idempotency_key,c.order_id,c.order_created_at,c.request,c.stage,
                       c.reservation_id,c.payment_id,c.correlation_id,o.status,o.total_cents
                FROM orders.checkout_requests c JOIN orders.orders o
                ON (o.id,o.created_at)=(c.order_id,c.order_created_at)"""

    LIST_SELECT = """SELECT o.id,o.customer_id,o.created_at,o.status,c.stage,o.total_cents
                     FROM orders.orders o JOIN orders.checkout_requests c
                     ON (o.id,o.created_at)=(c.order_id,c.order_created_at)"""

    def __init__(self, connection):
        self.connection = connection

    def load(self, key):
        row = self.connection.execute(self.SELECT + " WHERE c.idempotency_key=%s", (key,)).fetchone()
        return Checkout(**row) if row else None

    def by_id(self, order_id, customer_id=None):
        where = " WHERE c.order_id=%s"
        args = (order_id,)
        if customer_id is not None:
            where += " AND o.customer_id=%s"
            args += (customer_id,)
        row = self.connection.execute(self.SELECT + where, args).fetchone()
        return Checkout(**row) if row else None

    def list(self, cursor=None, limit=20, status=None, customer_id=None):
        where_clauses = []
        params = []
        if cursor is not None:
            where_clauses.append("o.id < %s")
            params.append(cursor)
        if status is not None:
            where_clauses.append("o.status = %s")
            params.append(status)
        if customer_id is not None:
            where_clauses.append("o.customer_id = %s")
            params.append(customer_id)
        where_sql = " WHERE " + " AND ".join(where_clauses) if where_clauses else ""
        limit_param = limit + 1
        params.append(limit_param)
        sql = f"{self.LIST_SELECT}{where_sql} ORDER BY o.id DESC LIMIT %s"
        rows = self.connection.execute(sql, tuple(params)).fetchall()
        has_more = len(rows) > limit
        items = rows[:limit]
        next_cursor = items[-1]["id"] if has_more else None
        return items, next_cursor, has_more

    def validate_customer(self, customer_id):
        return self.connection.execute("SELECT id FROM orders.customers WHERE id=%s", (customer_id,)).fetchone() is not None

    def create_checkout(self, key, body, correlation_id):
        with self.connection.transaction():
            order = self.connection.execute("""INSERT INTO orders.orders(customer_id,total_cents)
                VALUES (%s,%s) RETURNING id,created_at""", (body["customer_id"],body["quantity"]*body["unit_price_cents"])).fetchone()
            self.connection.execute("""INSERT INTO orders.order_items(order_id,order_created_at,product_id,quantity,unit_price_cents)
                VALUES (%s,%s,%s,%s,%s)""", (order["id"],order["created_at"],body["product_id"],body["quantity"],body["unit_price_cents"]))
            self.connection.execute("""INSERT INTO orders.checkout_requests(idempotency_key,order_id,order_created_at,request,correlation_id)
                VALUES (%s,%s,%s,%s,%s)""", (key,order["id"],order["created_at"],Jsonb(body),correlation_id))
        return self.load(key)

    def create(self, key, body, correlation_id):
        if not self.validate_customer(body["customer_id"]):
            raise OrderError(404, "Client introuvable.")
        return self.create_checkout(key, body, correlation_id)

    def advance(self, checkout, stage, reservation_id=None, payment_id=None, status=None):
        with self.connection.transaction():
            self.connection.execute("""UPDATE orders.checkout_requests SET stage=%s,
                reservation_id=COALESCE(%s,reservation_id),payment_id=COALESCE(%s,payment_id),updated_at=NOW()
                WHERE idempotency_key=%s""", (stage,reservation_id,payment_id,checkout.idempotency_key))
            if status:
                self.connection.execute("UPDATE orders.orders SET status=%s WHERE id=%s AND created_at=%s",
                                        (status,checkout.order_id,checkout.order_created_at))
        return self.load(checkout.idempotency_key)

    def set_status(self, order_id, current, status):
        return self.connection.execute("UPDATE orders.orders SET status=%s WHERE id=%s AND status=%s",
                                        (status, order_id, current)).rowcount == 1

    def update_request(self, key, request):
        with self.connection.transaction():
            self.connection.execute("UPDATE orders.checkout_requests SET request=%s, updated_at=NOW() WHERE idempotency_key=%s",
                                    (Jsonb(request), key))

    def write_outbox(self, event_type, aggregate_id, correlation_id, payload):
        event_id = uuid.uuid4()
        event_time = "NOW()"
        self.connection.execute("""
            INSERT INTO orders.outbox (event_id, event_type, event_time, aggregate_id, correlation_id, payload)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (str(event_id), event_type, event_time, str(aggregate_id), str(correlation_id), Jsonb(payload)))
