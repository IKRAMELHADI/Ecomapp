#!/bin/bash
# Mots de passe des rôles de service, lus dans l'environnement du conteneur (fichier .env racine).
# Exécuté une seule fois par l'entrypoint PostgreSQL, à la création du volume.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v inventory="$INVENTORY_DB_PASSWORD" -v payments="$PAYMENTS_DB_PASSWORD" -v orders="$ORDERS_DB_PASSWORD" -v auth="$AUTH_DB_PASSWORD" \
  -v olist="$OLIST_LOADER_DB_PASSWORD" <<-'EOSQL'
    ALTER ROLE inventory_service WITH PASSWORD :'inventory';
    ALTER ROLE payments_service WITH PASSWORD :'payments';
    ALTER ROLE orders_service WITH PASSWORD :'orders';
    ALTER ROLE auth_service WITH PASSWORD :'auth';
    ALTER ROLE olist_loader WITH PASSWORD :'olist';
EOSQL

echo "Mots de passe des rôles de service configurés."
