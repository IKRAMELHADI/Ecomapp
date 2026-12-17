-- Apply as the schema owner after 12. Assign login secrets separately.
BEGIN;
DO $$
DECLARE
    svc text;
    actor text;
    relay text;
BEGIN
    FOREACH svc IN ARRAY ARRAY['orders','inventory','payments'] LOOP
        actor := svc || '_service';
        relay := svc || '_relay';
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname=relay) THEN
            EXECUTE format('CREATE ROLE %I LOGIN', relay);
        END IF;
        EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I REVOKE ALL ON TABLES FROM %I',svc,actor);
        EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I REVOKE ALL ON SEQUENCES FROM %I',svc,actor);
        EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA %I FROM %I',svc,actor);
        EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA %I FROM %I',svc,actor);
        EXECUTE format('GRANT USAGE ON ALL SEQUENCES IN SCHEMA %I TO %I',svc,actor);
        EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I',svc,relay);
        EXECUTE format('GRANT INSERT, SELECT ON %I.outbox TO %I',svc,actor);
        EXECUTE format('GRANT SELECT, UPDATE(published,published_at,attempts,last_error) ON %I.outbox TO %I',svc,relay);
    END LOOP;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='olist_loader') THEN
        CREATE ROLE olist_loader LOGIN;
    END IF;
END $$;
GRANT UPDATE(rejected_at) ON inventory.outbox TO inventory_relay;
-- Embedded Inventory publisher uses the service account when enabled.
GRANT UPDATE(published,published_at,attempts,last_error,rejected_at) ON inventory.outbox TO inventory_service;
GRANT SELECT, INSERT, UPDATE(quantity,reserved_quantity) ON inventory.stock TO inventory_service;
GRANT SELECT, INSERT, UPDATE(status) ON inventory.stock_reservations TO inventory_service;
GRANT SELECT, INSERT, UPDATE(capacity_units) ON inventory.warehouses TO inventory_service;
GRANT SELECT, INSERT ON payments.payments TO payments_service;
GRANT SELECT(id) ON orders.customers TO orders_service;
GRANT SELECT, INSERT, UPDATE(status) ON orders.orders TO orders_service;
GRANT INSERT ON orders.order_items TO orders_service;
GRANT SELECT, INSERT, UPDATE(stage,reservation_id,payment_id,updated_at,request)
    ON orders.checkout_requests TO orders_service;
COMMIT;
