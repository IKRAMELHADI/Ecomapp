BEGIN;
ALTER TABLE inventory.outbox DROP CONSTRAINT IF EXISTS outbox_event_type_check;
ALTER TABLE inventory.outbox ADD CONSTRAINT outbox_event_type_check
    CHECK (event_type IN ('stock_reserved','stock_released','stock_confirmed','stock_adjusted','warehouse_stock_updated'));
ALTER TABLE inventory.outbox ADD COLUMN IF NOT EXISTS delivery_id bigint GENERATED ALWAYS AS IDENTITY;
ALTER TABLE inventory.outbox ADD COLUMN IF NOT EXISTS rejected_at timestamptz;
CREATE INDEX IF NOT EXISTS pending_inventory_delivery ON inventory.outbox(delivery_id)
    WHERE NOT published AND rejected_at IS NULL;
ALTER TABLE inventory.outbox ALTER COLUMN event_time SET DEFAULT clock_timestamp();
COMMIT;
