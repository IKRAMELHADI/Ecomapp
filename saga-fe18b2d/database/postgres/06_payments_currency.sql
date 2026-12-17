-- Apply as the schema owner after 00/03 (and 05 for a complete reconstruction).
-- Historical payments must be assigned their actual currency before NOT NULL.
-- This migration never assumes that unqualified historical data is EUR.
BEGIN;

ALTER TABLE payments.payments ADD COLUMN IF NOT EXISTS currency TEXT;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM payments.payments WHERE currency IS NULL) THEN
        RAISE EXCEPTION 'Payments migration stopped: qualify historical currencies (EUR/BRL) before retrying';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                   WHERE conrelid = 'payments.payments'::regclass AND conname = 'chk_payment_currency') THEN
        ALTER TABLE payments.payments ADD CONSTRAINT chk_payment_currency
            CHECK (currency IN ('EUR', 'BRL'));
    END IF;
END
$$;

ALTER TABLE payments.payments ALTER COLUMN currency SET NOT NULL;

-- Olist BRL history may contain multiple payments per order: preserve that model.
-- Only the EUR simulator enforces at most one accepted payment per order.
CREATE UNIQUE INDEX IF NOT EXISTS uq_payments_success_eur_order
    ON payments.payments(order_id) WHERE status = 'succeeded' AND currency = 'EUR';

COMMIT;
