BEGIN;
ALTER TABLE orders.checkout_requests ADD COLUMN IF NOT EXISTS correlation_id uuid;
UPDATE orders.checkout_requests c
SET correlation_id = COALESCE((
    SELECT correlation_id FROM orders.outbox
    WHERE aggregate_id = c.order_id::text AND event_type = 'order_created'
    ORDER BY event_time, event_id LIMIT 1
), gen_random_uuid())
WHERE c.correlation_id IS NULL;
ALTER TABLE orders.checkout_requests ALTER COLUMN correlation_id SET NOT NULL;
COMMIT;
