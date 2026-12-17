-- Service Auth : comptes, rôles de l'énoncé et jetons de renouvellement, dans le schéma auth.
-- L'e-mail des clients reste dans orders.customers ; un compte client porte seulement son customer_id.
BEGIN;

ALTER TABLE auth.users ALTER COLUMN email DROP NOT NULL;
ALTER TABLE auth.users ADD COLUMN username text;
ALTER TABLE auth.users ADD COLUMN customer_id integer;
ALTER TABLE auth.users ADD CONSTRAINT users_username_key UNIQUE (username);
ALTER TABLE auth.users ADD CONSTRAINT users_customer_id_key UNIQUE (customer_id);
ALTER TABLE auth.users ADD CONSTRAINT users_username_format
    CHECK (username ~ '^[a-z0-9][a-z0-9_.-]{2,63}$');
ALTER TABLE auth.users ALTER COLUMN username SET NOT NULL;
ALTER TABLE auth.users ADD CONSTRAINT users_customer_id_positive CHECK (customer_id > 0);

INSERT INTO auth.roles (name, description) VALUES
    ('admin', 'Administrateur plateforme'),
    ('catalog_manager', 'Responsable catalogue'),
    ('analyst', 'Analyste BI et marketing'),
    ('logistics', 'Responsable logistique'),
    ('service_account', 'Compte technique'),
    ('customer', 'Client de la boutique')
ON CONFLICT (name) DO NOTHING;

-- Jeton opaque : seule son empreinte SHA-256 est stockée. Chaque renouvellement révoque l'ancien jeton.
CREATE TABLE auth.refresh_tokens (
    token_hash bytea PRIMARY KEY CHECK (octet_length(token_hash) = 32),
    user_id integer NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    CHECK (expires_at > created_at)
);
CREATE INDEX refresh_tokens_user_idx ON auth.refresh_tokens (user_id);

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA auth TO auth_service;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA auth TO auth_service;

-- Les identifiants clients passent dans auth : l'ancienne table de comptes de Commandes disparaît.
DROP TABLE IF EXISTS orders.customer_accounts;

COMMIT;
