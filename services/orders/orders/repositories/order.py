from psycopg.types.json import Jsonb
from orders.models.checkout import Checkout
from orders.services.errors import OrderError


class OrderRepository:
    SELECT = """SELECT c.idempotency_key,c.order_id,c.order_created_at,c.request,c.stage,
                       c.reservation_id,c.payment_id,o.status,o.total_cents
                FROM orders.checkout_requests c JOIN orders.orders o
                ON (o.id,o.created_at)=(c.order_id,c.order_created_at)"""

    def __init__(self, connection):
        self.connection = connection

    def load(self, key):
        row = self.connection.execute(self.SELECT + " WHERE c.idempotency_key=%s", (key,)).fetchone()
        return Checkout(**row) if row else None

    def by_id(self, order_id):
        row = self.connection.execute(self.SELECT + " WHERE c.order_id=%s", (order_id,)).fetchone()
        return Checkout(**row) if row else None

    def create(self, key, body):
        with self.connection.transaction():
            if not self.connection.execute("SELECT id FROM orders.customers WHERE id=%s", (body["customer_id"],)).fetchone():
                raise OrderError(404, "Client introuvable.")
            order = self.connection.execute("""INSERT INTO orders.orders(customer_id,total_cents)
                VALUES (%s,%s) RETURNING id,created_at""", (body["customer_id"],body["quantity"]*body["unit_price_cents"])).fetchone()
            self.connection.execute("""INSERT INTO orders.order_items(order_id,order_created_at,product_id,quantity,unit_price_cents)
                VALUES (%s,%s,%s,%s,%s)""", (order["id"],order["created_at"],body["product_id"],body["quantity"],body["unit_price_cents"]))
            self.connection.execute("""INSERT INTO orders.checkout_requests(idempotency_key,order_id,order_created_at,request)
                VALUES (%s,%s,%s,%s)""", (key,order["id"],order["created_at"],Jsonb(body)))
        return self.load(key)

    def advance(self, checkout, stage, reservation_id=None, payment_id=None, status=None):
        with self.connection.transaction():
            self.connection.execute("""UPDATE orders.checkout_requests SET stage=%s,
                reservation_id=COALESCE(%s,reservation_id),payment_id=COALESCE(%s,payment_id),updated_at=NOW()
                WHERE idempotency_key=%s""", (stage,reservation_id,payment_id,checkout.idempotency_key))
            if status:
                self.connection.execute("UPDATE orders.orders SET status=%s WHERE id=%s AND created_at=%s",
                                        (status,checkout.order_id,checkout.order_created_at))
        return self.load(checkout.idempotency_key)
