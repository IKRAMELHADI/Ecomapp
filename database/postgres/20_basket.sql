BEGIN;
ALTER TABLE orders.order_items
 ADD COLUMN product_name text,
 ADD COLUMN line_total_cents bigint GENERATED ALWAYS AS (quantity::bigint * unit_price_cents) STORED,
 ADD COLUMN reservation_id uuid,
 ADD COLUMN reservation_status text CHECK (reservation_status IN ('pending','reserved','confirmed','released','restored','unavailable')),
 ADD COLUMN allocation_strategy text;
ALTER TABLE orders.orders DROP CONSTRAINT chk_order_status,
 ADD CONSTRAINT chk_order_status CHECK (status IN ('pending','awaiting_payment','paid','preparing','shipped','out_for_delivery','delivered','payment_failed','cancellation_requested','cancellation_in_progress','cancelled'));
COMMIT;
