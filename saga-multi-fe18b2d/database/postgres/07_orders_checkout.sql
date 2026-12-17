-- Durable single-product checkout state. Existing orders and partitions are preserved.
BEGIN;
CREATE TABLE IF NOT EXISTS orders.checkout_requests (
    idempotency_key TEXT PRIMARY KEY,
    order_id INTEGER NOT NULL UNIQUE,
    order_created_at TIMESTAMPTZ NOT NULL,
    request JSONB NOT NULL,
    stage TEXT NOT NULL DEFAULT 'created'
        CHECK (stage IN ('created','reserved','payment_succeeded','payment_failed','confirmed','released','stock_rejected','product_not_found','product_archived','price_mismatch')),
    reservation_id UUID,
    payment_id INTEGER,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    FOREIGN KEY (order_id, order_created_at) REFERENCES orders.orders(id, created_at)
);
GRANT SELECT, INSERT, UPDATE ON orders.checkout_requests TO orders_service;
COMMIT;
