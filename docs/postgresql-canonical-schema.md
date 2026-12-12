# Schéma PostgreSQL Canonique — AquaSave

Version: Lot 2, basé sur `feature/olist-etl@44b9f97`
Date: 12 décembre 2026

## 1. Scripts de référence (ordre d'exécution)

| Ordre | Script | Description | Préconditions |
|-------|--------|-------------|---------------|
| 1 | `00_schema_snapshot.sql` | Schéma de base : 4 schémas, 10 tables, séquences, PK, FK, index, CHECK | Base `aquasave`, propriétaire `aquasave` |
| 2 | `03_create_roles.sql` | 4 rôles techniques + privilèges par schéma | Schémas existants (00) |
| 3 | `05_partitioning.sql` | Partitionnement mensuel `orders.orders` + FK composée | Tables `orders` vides, 00+03 appliqués |
| 4 | `06_payments_currency.sql` | Colonne `currency` + index unique EUR succès | 00+03 (+05 recommandé) |
| 5 | `07_orders_checkout.sql` | Table `orders.checkout_requests` pour Saga | Partitionnement (05) appliqué |

## 2. Matrice de divergences : Canonique (A) vs Branches distantes (I/D)

### 2.1 Schéma `orders` — Tables principales

| Aspect | Canonique (A: 00+05) | Distant (I/D: 001_init.sql) | Impact |
|--------|---------------------|----------------------------|--------|
| **orders.customers.id** | `integer` + `customers_id_seq` | `BIGINT GENERATED ALWAYS AS IDENTITY` | Type différent, séquence implicite vs explicite |
| **orders.orders.id** | `integer` + `orders_id_seq` (PK simple) | `BIGINT GENERATED ALWAYS AS IDENTITY` (PK simple) | Type différent |
| **orders.orders PK** | `PRIMARY KEY (id, created_at)` (partitionné) | `PRIMARY KEY (order_id)` (non partitionné) | **Incompatible** : partitionnement requiert PK composée |
| **orders.orders.created_at** | `TIMESTAMPTZ NOT NULL DEFAULT NOW()` | `TIMESTAMPTZ NOT NULL DEFAULT NOW()` | Identique |
| **orders.order_items PK** | `id` (séquence) + FK composée `(order_id, order_created_at)` | `PRIMARY KEY (order_id, product_id)` + FK simple `order_id` | **Incompatible** : FK composée vs simple |
| **orders.order_items.order_created_at** | `TIMESTAMPTZ NOT NULL` (partie FK) | Absent | Requis pour FK composée |
| **Partitionnement** | Mensuel 2026-01 à 2027-12 + `orders_default` | Aucun | Architecture divergente |
| **Index `idx_orders_customer_date`** | `(customer_id, created_at DESC)` | `(customer_id, created_at DESC)` | Identique |
| **Index `idx_order_items_order`** | `(order_id, order_created_at)` | Absent | Requis pour FK composée |

### 2.2 Schéma `inventory` — Tables

| Aspect | Canonique (A) | Distant (I/D) | Impact |
|--------|---------------|---------------|--------|
| **inventory.warehouses** | `id integer` + séquence | Absent (pas de table warehouses) | **Manquant** côté I/D |
| **inventory.stock** | PK `(product_id, warehouse_id)`, `quantity`, `reserved_quantity`, CHECKs | Absent | **Manquant** côté I/D |
| **inventory.stock_reservations** | UUID PK, `idempotency_key` UNIQUE, FK vers stock | Absent | **Manquant** côté I/D |
| **Capacité entrepôt** | `warehouses.capacity_units` + CHECK > 0 | Non géré | Métier divergent |

### 2.3 Schéma `payments` — Tables

| Aspect | Canonique (A: 00+06) | Distant (I/D) | Impact |
|--------|---------------------|---------------|--------|
| **payments.payments** | `id integer` + séquence, `currency` (EUR/BRL), index unique `uq_payments_success_eur_order` | Absent (pas de schéma payments) | **Manquant** côté I/D |
| **Idempotence** | `idempotency_key` (nullable dans 00, UNIQUE dans 06 pour EUR) | Non géré | Divergent |

### 2.4 Schéma `auth` — Tables

| Aspect | Canonique (A) | Distant (I/D) | Impact |
|--------|---------------|---------------|--------|
| **auth.users/roles/user_roles** | Tables complètes avec séquences, PK, FK, UNIQUE | Absent | **Manquant** côté I/D |

### 2.5 Rôles et privilèges

| Aspect | Canonique (A: 03_create_roles.sql) | Distant (I/D) | Impact |
|--------|-----------------------------------|---------------|--------|
| **Rôles créés** | `orders_service`, `inventory_service`, `payments_service`, `auth_service` (LOGIN) | Non définis dans 001_init.sql | **Manquant** côté I/D |
| **Isolation schémas** | `GRANT USAGE` par schéma + `REVOKE CREATE ON SCHEMA public` | Non géré | Sécurité divergente |
| **Default privileges** | `ALTER DEFAULT PRIVILEGES FOR ROLE aquasave` | Non géré | Futures tables non couvertes |

## 3. Décisions architecturales retenues

1. **Scripts 00/03/05/06/07 = référence canonique** : Conformes à l'audit (F07), testés par PG-T06 et suites métier (243 tests).
2. **Script 05 (partitionnement) = destructif** : Ne s'exécute **que sur instance vide**. Ne jamais l'appliquer comme migration sur données existantes.
3. **Types `integer` (int32) confirmés** : Tous les IDs métier (`product_id`, `order_id`, `payment_id`, `customer_id`, `warehouse_id`) sont `integer` 32 bits positifs. Les branches I/D utilisent `BIGINT` : incompatibilité avérée.
4. **FK composée `(order_id, order_created_at)`** : Nécessaire pour le partitionnement PostgreSQL. Les branches I/D ont une FK simple : incompatibilité structurelle.
5. **Schéma `inventory` complet** : Présent seulement dans le canonique. Requis par Inventory Spring Boot (105 tests).
6. **Schéma `payments` avec `currency` + index unique EUR** : Requis par Payments FastAPI (64 tests).
7. **Rôles techniques dédiés** : Isolation par schéma imposée. Pas de superutilisateur applicatif.

## 4. Ordre d'exécution et dépendances

```
00_schema_snapshot.sql
    ↓ (crée schémas, tables, séquences, PK, FK simples, index)
03_create_roles.sql
    ↓ (crée rôles, grants USAGE/SELECT/INSERT/UPDATE/DELETE par schéma, default privileges)
05_partitionning.sql
    ↓ (DROP/CREATE orders.orders partitionné + orders.order_items avec FK composée)
    ⚠ EXIGE tables orders vides
06_payments_currency.sql
    ↓ (ADD COLUMN currency, CHECK EUR/BRL, index unique partial)
07_orders_checkout.sql
    ↓ (CREATE TABLE checkout_requests + FK vers orders partitionné)
```

## 5. Points de vigilance pour migration future

- **Données existantes** : Toute migration depuis 001_init.sql vers canonique nécessite :
  - Sauvegarde complète (`pg_dump`)
  - Transformation `BIGINT` → `integer` (vérifier bornes ≤ 2 147 483 647)
  - Recréation tables `orders` partitionnées (perte de données si non gérée)
  - Recréation `order_items` avec `order_created_at`
  - Peuplement `warehouses` + `stock` (absents côté I/D)
- **Compatibilité applicative** : Orders Django, Payments FastAPI, Inventory Spring Boot dépendent du schéma canonique. Changer le schéma sans adapter le code cassera les services.
- **Jamais de `05` sur base non vide** : Le script lève une exception explicite si `orders.orders` ou `orders.order_items` contiennent des lignes.