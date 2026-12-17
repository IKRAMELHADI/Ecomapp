BEGIN;
ALTER TABLE orders.order_items
 ADD COLUMN product_name text,
 ADD COLUMN line_total_cents bigint GENERATED ALWAYS AS (quantity::bigint * unit_price_cents) STORED,
 ADD COLUMN reservation_id uuid,
 ADD COLUMN reservation_status text CHECK (reservation_status IN ('pending','reserved','confirmed','released','restored','unavailable')),
 ADD COLUMN allocation_strategy text;
ALTER TABLE orders.orders DROP CONSTRAINT chk_order_status,
 ADD CONSTRAINT chk_order_status CHECK (status IN ('pending','awaiting_payment','paid','preparing','shipped','out_for_delivery','delivered','payment_failed','cancellation_requested','cancellation_in_progress','cancelled'));
CREATE VIEW orders.commercial_stock AS
 SELECT product_id, sum(quantity::bigint-reserved_quantity) AS available FROM inventory.stock GROUP BY product_id;
CREATE VIEW orders.saga_events AS
 SELECT 'Orders' AS service,event_id,event_type,event_time,correlation_id,published,published_at,attempts,
        payload->>'product_id' AS product_id,payload->>'status' AS status FROM orders.outbox
 UNION ALL SELECT 'Inventory',event_id,event_type,event_time,correlation_id,published,published_at,attempts,
        payload->>'product_id',NULL FROM inventory.outbox
 UNION ALL SELECT 'Payments',event_id,event_type,event_time,correlation_id,published,published_at,attempts,NULL,
        payload->>'status' FROM payments.outbox;
GRANT SELECT ON orders.commercial_stock,orders.saga_events TO orders_service;
COMMIT;
