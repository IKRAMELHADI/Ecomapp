-- Historical and explicitly routed reservations have no recorded strategy.
ALTER TABLE inventory.stock_reservations
    ADD COLUMN IF NOT EXISTS allocation_strategy text
    CHECK (allocation_strategy IN ('FIRST_FIT','MAX_AVAILABLE','SMARTSTOCK'));
