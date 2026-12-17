-- Suivi d'une commande payée (en préparation, expédiée, livrée) publié par l'Outbox d'Orders.
BEGIN;

ALTER TABLE orders.outbox DROP CONSTRAINT IF EXISTS outbox_event_type_check;
ALTER TABLE orders.outbox ADD CONSTRAINT outbox_event_type_check
    CHECK (event_type IN ('order_created', 'order_confirmed', 'order_failed', 'order_status_changed'));

COMMIT;
