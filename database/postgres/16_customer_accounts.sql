BEGIN;

CREATE TABLE IF NOT EXISTS orders.customer_accounts (
    username text PRIMARY KEY,
    customer_id integer NOT NULL UNIQUE REFERENCES orders.customers(id),
    salt bytea NOT NULL CHECK (octet_length(salt) = 16),
    verifier bytea NOT NULL CHECK (octet_length(verifier) = 64),
    CHECK (username ~ '^[a-z0-9][a-z0-9_.-]{2,63}$')
);

REVOKE ALL ON orders.customer_accounts FROM PUBLIC;
GRANT SELECT, INSERT ON orders.customer_accounts TO orders_service;
GRANT INSERT (name, email) ON orders.customers TO orders_service;
GRANT USAGE ON SEQUENCE orders.customers_id_seq TO orders_service;

COMMIT;
