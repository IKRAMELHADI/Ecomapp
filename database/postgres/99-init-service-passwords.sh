#!/bin/bash
# Script d'initialisation des mots de passe des rôles de service
# Exécuté automatiquement par l'entrypoint PostgreSQL après la création de la base

set -e

echo "Initialisation des mots de passe des rôles de service..."

# Lire les mots de passe depuis les fichiers secrets
INVENTORY_PWD=$(cat /run/secrets/inventory_db_password)
PAYMENTS_PWD=$(cat /run/secrets/payments_db_password)
ORDERS_PWD=$(cat /run/secrets/orders_db_password)

# Définir les mots de passe pour les rôles existants
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    ALTER ROLE inventory_service WITH PASSWORD '$INVENTORY_PWD';
    ALTER ROLE payments_service WITH PASSWORD '$PAYMENTS_PWD';
    ALTER ROLE orders_service WITH PASSWORD '$ORDERS_PWD';
EOSQL

echo "Mots de passe des rôles de service configurés avec succès."