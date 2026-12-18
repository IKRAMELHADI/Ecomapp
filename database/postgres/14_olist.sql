BEGIN;
-- Rôle du chargeur historique (data/load_olist_pg.py) : lecture et ajout sur olist, rien d'autre.
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='olist_loader') THEN
        CREATE ROLE olist_loader LOGIN;
    END IF;
END $$;
CREATE SCHEMA IF NOT EXISTS olist;
CREATE TABLE IF NOT EXISTS olist.customers (
    customer_id text PRIMARY KEY CHECK (customer_id ~ '^[0-9a-f]{32}$'),
    customer_key text NOT NULL CHECK (customer_key ~ '^[0-9a-f]{64}$'),
    customer_zip_code_prefix text NOT NULL,
    customer_city text NOT NULL,
    customer_state text NOT NULL
);
CREATE TABLE IF NOT EXISTS olist.products (
    product_id text PRIMARY KEY CHECK (product_id ~ '^[0-9a-f]{32}$'),
    product_category_name text
);
CREATE TABLE IF NOT EXISTS olist.sellers (
    seller_id text PRIMARY KEY CHECK (seller_id ~ '^[0-9a-f]{32}$')
);
CREATE TABLE IF NOT EXISTS olist.orders (
    order_id text PRIMARY KEY CHECK (order_id ~ '^[0-9a-f]{32}$'),
    customer_id text NOT NULL REFERENCES olist.customers,
    order_status text NOT NULL CHECK(order_status IN
        ('delivered','shipped','canceled','unavailable','invoiced','processing','created','approved')),
    order_purchase_ts timestamptz NOT NULL,
    order_approved_ts timestamptz,
    order_delivered_carrier_ts timestamptz,
    order_delivered_customer_ts timestamptz,
    order_estimated_delivery_date date NOT NULL
);
CREATE TABLE IF NOT EXISTS olist.order_items (
    order_id text REFERENCES olist.orders,
    order_item_id integer CHECK(order_item_id > 0),
    product_id text NOT NULL REFERENCES olist.products,
    seller_id text NOT NULL REFERENCES olist.sellers,
    shipping_limit_ts timestamptz NOT NULL,
    price_cents bigint NOT NULL CHECK(price_cents > 0),
    freight_cents bigint NOT NULL CHECK(freight_cents >= 0),
    currency text NOT NULL CHECK(currency='BRL'),
    PRIMARY KEY (order_id, order_item_id)
);
CREATE TABLE IF NOT EXISTS olist.payments (
    order_id text REFERENCES olist.orders,
    payment_sequential integer CHECK(payment_sequential > 0),
    payment_type text NOT NULL,
    payment_installments integer NOT NULL CHECK(payment_installments >= 0),
    payment_cents bigint NOT NULL CHECK(payment_cents >= 0),
    currency text NOT NULL CHECK(currency='BRL'),
    PRIMARY KEY(order_id,payment_sequential)
);
GRANT USAGE ON SCHEMA olist TO olist_loader;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA olist TO olist_loader;
COMMIT;
