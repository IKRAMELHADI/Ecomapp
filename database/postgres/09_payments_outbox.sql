-- Transactional Outbox for Payments events.
-- Events are written in the same transaction as the business state change.
-- A separate relay process publishes events to Kafka and marks them as published.

BEGIN;

CREATE TABLE IF NOT EXISTS payments.outbox (
    event_id UUID PRIMARY KEY,
    event_type TEXT NOT NULL
        CHECK (event_type IN ('payment_succeeded', 'payment_failed')),
    schema_version INTEGER NOT NULL DEFAULT 1,
    event_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    aggregate_id TEXT NOT NULL,
    correlation_id UUID NOT NULL,
    payload JSONB NOT NULL,
    published BOOLEAN NOT NULL DEFAULT FALSE,
    published_at TIMESTAMPTZ,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_payments_outbox_unpublished
    ON payments.outbox (event_time)
    WHERE NOT published;

CREATE INDEX IF NOT EXISTS idx_payments_outbox_correlation
    ON payments.outbox (correlation_id);

GRANT SELECT, INSERT, UPDATE ON payments.outbox TO payments_service;

COMMIT;