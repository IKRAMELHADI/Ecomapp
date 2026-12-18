BEGIN;
ALTER TABLE orders.orders DROP CONSTRAINT chk_order_status,
 ADD CONSTRAINT chk_order_status CHECK (status IN ('pending','awaiting_payment','paid','preparing','shipped','delivered','payment_failed','cancellation_requested','cancelled'));
ALTER TABLE orders.checkout_requests DROP CONSTRAINT checkout_requests_stage_check,
 ADD CONSTRAINT checkout_requests_stage_check CHECK (stage IN ('created','reserved','payment_succeeded','payment_failed','confirmed','released','stock_rejected','product_not_found','product_archived','price_mismatch','awaiting_payment','refund_processing','stock_restoration_processing','cancelled','expired'));
ALTER TABLE inventory.stock_reservations DROP CONSTRAINT chk_reservation_status,
 ADD CONSTRAINT chk_reservation_status CHECK (status IN ('reserved','confirmed','released','restored'));
ALTER TABLE orders.outbox DROP CONSTRAINT outbox_event_type_check,
 ADD CONSTRAINT outbox_event_type_check CHECK (event_type IN ('order_created','order_confirmed','order_failed','order_status_changed','order_cancellation_requested','order_cancelled'));
ALTER TABLE payments.outbox DROP CONSTRAINT outbox_event_type_check,
 ADD CONSTRAINT outbox_event_type_check CHECK (event_type IN ('payment_succeeded','payment_failed','payment_refunded'));
GRANT UPDATE(status) ON payments.payments TO payments_service;
CREATE UNIQUE INDEX uq_eur_settled_order ON payments.payments(order_id)
 WHERE currency='EUR' AND status IN ('succeeded','refunded');
COMMIT;
