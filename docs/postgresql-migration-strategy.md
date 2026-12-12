# Stratégie de Migration PostgreSQL — AquaSave

Version: Lot 2, basé sur `feature/olist-etl@44b9f97`
Date: 12 décembre 2026

## 1. Contexte et objectif

Ce document décrit la stratégie pour migrer les bases de données existantes (branches `ikram-feature` et `feat/data-platform`) vers le schéma canonique défini dans le périmètre Ameni (`feature/olist-etl`).

Les scripts canoniques sont : `00_schema_snapshot.sql` → `03_create_roles.sql` → `05_partitioning.sql` → `06_payments_currency.sql` → `07_orders_checkout.sql`.

## 2. Divergences identifiées (Rappel)

| Composant | Canonique (A) | Branches I/D | Action requise |
|-----------|---------------|--------------|----------------|
| `orders.customers.id` | `integer` + séquence | `BIGINT GENERATED ALWAYS AS IDENTITY` | Migration type + recréation séquence |
| `orders.orders` PK | `(id, created_at)` partitionné | `order_id` simple | **Destruction/reconstruction** requise |
| `orders.order_items` FK | Composée `(order_id, order_created_at)` | Simple `order_id` | Recréation table avec FK composée |
| Partitionnement `orders` | Mensuel 2026-2027 + `orders_default` | Aucun | Application script 05 |
| Schéma `inventory` | Complet (warehouses, stock, reservations) | Absent | Création complète |
| Schéma `payments` | Avec `currency` + index unique EUR | Absent | Création complète + script 06 |
| Schéma `auth` | Complet (users, roles, user_roles) | Absent | Création complète |
| Rôles techniques | 4 rôles + privilèges isolés | Non définis | Application script 03 |

## 3. Principe général : Reconstruction, pas migration in-place

**Le script 05 (partitionnement) est destructif** : il supprime et recrée `orders.orders` et `orders.order_items`. Il **ne doit jamais** être exécuté sur une base contenant des données.

La stratégie retenue est donc :
1. **Sauvegarde complète** de la base existante (`pg_dump -Fc`)
2. **Reconstruction à vide** du schéma canonique sur une nouvelle instance
3. **Transformation et chargement** des données depuis la sauvegarde
4. **Validation** de l'intégrité (contraintes, comptes, cohérence Saga)
5. **Basculement** (DNS, configuration applicative)

## 4. Transformations de données par table

### 4.1 `orders.customers`
- **Type** : `BIGINT` → `integer` (vérifier que tous les IDs ≤ 2 147 483 647)
- **Séquence** : Recréer `customers_id_seq` et réassocier
- **Données** : Copie directe (email, name inchangés)

### 4.2 `orders.orders`
- **PK** : `order_id` (simple) → `(id, created_at)` (composée)
- **Partitionnement** : Les lignes sont automatiquement routées vers la bonne partition mensuelle selon `created_at`
- **Dates hors 2026-2027** : Vont dans `orders_default`
- **Séquence** : Recréer `orders_id_seq`

### 4.3 `orders.order_items`
- **PK** : `id` (séquence) conservé
- **FK** : Ajout de `order_created_at` (copié depuis `orders.orders.created_at` via jointure sur `order_id`)
- **FK composée** : `(order_id, order_created_at)` → `orders.orders(id, created_at)`
- **Index** : Recréer `idx_order_items_order` sur `(order_id, order_created_at)`

### 4.4 `inventory.warehouses` / `inventory.stock` / `inventory.stock_reservations`
- **Nouveaux** : Aucune donnée existante dans I/D
- **Peuplement initial** : Via seed AquaSave (24 produits, 1 entrepôt demo) ou données métier réelles

### 4.5 `payments.payments`
- **Colonne `currency`** : Qualifier chaque paiement historique (`EUR` ou `BRL`) avant d'appliquer `NOT NULL`
- **Index unique** : `uq_payments_success_eur_order` s'applique automatiquement après restauration
- **Séquence** : Recréer `payments_id_seq`

### 4.6 `auth.users` / `auth.roles` / `auth.user_roles`
- **Nouveaux** : Aucune donnée existante dans I/D (auth gérée par Gateway/JWT)
- **Compatibilité** : La table `auth.users` n'est pas utilisée par l'auth Gateway actuelle (comptes locaux + scrypt)

## 5. Procédure détaillée de migration

### Phase 1 : Préparation (sur base source)
```bash
# 1. Sauvegarde complète
pg_dump -h <source> -U <user> -d <db> -Fc -f backup-<timestamp>.dump

# 2. Export des données critiques pour validation post-migration
pg_dump -h <source> -U <user> -d <db> -t orders.orders -t orders.order_items -t payments.payments --data-only -f validation-data.sql
```

### Phase 2 : Reconstruction cible (instance vide)
```bash
# 1. Démarrer PostgreSQL vide
docker run -d --name pg-target -e POSTGRES_DB=aquasave -e POSTGRES_USER=aquasave -e POSTGRES_PASSWORD=... postgres:16

# 2. Appliquer les scripts canoniques dans l'ordre
psql -h pg-target -U aquasave -d aquasave -f 00_schema_snapshot.sql
psql -h pg-target -U aquasave -d aquasave -f 03_create_roles.sql
psql -h pg-target -U aquasave -d aquasave -f 05_partitioning.sql
psql -h pg-target -U aquasave -d aquasave -f 06_payments_currency.sql
psql -h pg-target -U aquasave -d aquasave -f 07_orders_checkout.sql

# 3. Définir les mots de passe des rôles de service
psql -h pg-target -U aquasave -d aquasave -c "ALTER ROLE inventory_service WITH PASSWORD '...';"
psql -h pg-target -U aquasave -d aquasave -c "ALTER ROLE payments_service WITH PASSWORD '...';"
psql -h pg-target -U aquasave -d aquasave -c "ALTER ROLE orders_service WITH PASSWORD '...';"
```

### Phase 3 : Transformation et chargement des données
```bash
# Option A : Restauration données-only depuis dump (si structure compatible)
pg_restore -h pg-target -U aquasave -d aquasave --data-only backup.dump

# Option B : Scripts de transformation ETL (si structure divergente)
# - Extraire données source
# - Transformer (CAST BIGINT→integer, ajouter order_created_at, etc.)
# - Charger via COPY ou INSERT
```

### Phase 4 : Validation
```bash
# 1. Vérifier contraintes
psql -h pg-target -U aquasave -d aquasave -c "SELECT * FROM inventory.stock WHERE quantity < 0;"  -- doit être vide
psql -h pg-target -U aquasave -d aquasave -c "SELECT * FROM inventory.stock WHERE reserved_quantity > quantity;"  -- doit être vide

# 2. Vérifier partitionnement
psql -h pg-target -U aquasave -d aquasave -c "SELECT id, created_at, tableoid::regclass FROM orders.orders;"

# 3. Vérifier FK composée
psql -h pg-target -U aquasave -d aquasave -c "SELECT COUNT(*) FROM orders.order_items oi LEFT JOIN orders.orders o ON oi.order_id=o.id AND oi.order_created_at=o.created_at WHERE o.id IS NULL;"  -- doit être 0

# 4. Vérifier index unique payments
psql -h pg-target -U aquasave -d aquasave -c "SELECT indexname FROM pg_indexes WHERE indexname='uq_payments_success_eur_order';"

# 5. Vérifier rôles et privilèges
psql -h pg-target -U inventory_service -d aquasave -c "SELECT * FROM inventory.stock;"
psql -h pg-target -U inventory_service -d aquasave -c "SELECT * FROM payments.payments;"  -- doit échouer (42501)
```

### Phase 5 : Tests d'intégration
- Lancer les 243 tests de référence (Inventory 105, Payments 64, Orders 47, Locaux 17, Contrats 10)
- Tester un parcours complet Order → Reservation → Payment → Confirmation
- Vérifier l'idempotence et la reprise après interruption

### Phase 6 : Basculement
- Arrêter les services sur l'ancienne base
- Mettre à jour la configuration (DNS, variables d'environnement)
- Démarrer les services sur la nouvelle base
- Surveiller les logs pendant 24h

## 6. Risques et mitigations

| Risque | Probabilité | Impact | Mitigation |
|--------|-------------|--------|------------|
| Perte de données pendant basculement | Faible | Critique | Double écriture pendant transition, validation checksum |
| IDs > 2 147 483 647 (BIGINT→integer) | Moyenne | Bloquant | Audit préalable `SELECT MAX(id) FROM ...` sur toutes les tables |
| `order_created_at` manquant pour FK composée | Certain | Bloquant | Jointure systématique `orders.orders` lors de l'ETL |
| Paiements historiques sans `currency` | Certain | Bloquant | Qualification manuelle/auto avant `NOT NULL` (script 06) |
| Downtime prolongé | Moyenne | Majeur | Réplication logique ou double écriture, basculement DNS rapide |
| Incompatibilité applicative post-migration | Faible | Majeur | Tests d'intégration complets avant basculement |

## 7. Rollback

En cas d'échec post-basculement :
1. Remettre l'ancienne base en service (DNS rollback)
2. Les services sont stateless (pas de migration de schéma destructive sur l'ancienne base)
3. Analyser les erreurs, corriger les scripts ETL, rejouer

## 8. Planning estimé

| Phase | Durée estimée | Ressources |
|-------|---------------|------------|
| Audit et préparation | 1 jour | 1 DBA + 1 dev |
| Reconstruction cible | 2 heures | Automatisé |
| ETL / chargement données | 2-4 heures | 1 dev |
| Validation complète | 1 jour | 1 QA + 1 dev |
| Basculement et surveillance | 4 heures | 1 ops + 1 dev |
| **Total** | **~3 jours** | |

## 9. Décision : Ne pas migrer l'existant dans ce lot

Conformément aux instructions, **aucune migration réelle n'est exécutée sur les bases de développement existantes** dans ce lot. Ce document sert de référence pour le lot futur dédié à la migration. Les bases de développement (`aquasave-postgres` sur port 5433) restent intactes.