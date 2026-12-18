# Compaction du lake

Lancée le 2026-12-02 08:52:17 UTC. État : **OK**.

Règle : au moins 10 fichiers et une taille moyenne sous 32 Mo. Lecture complète de chaque version, médiane de 3 lectures après une lecture de chauffe.

## Tables compactées

| Table | Versions | Fichiers | Taille moyenne | Lecture (médiane) | Lignes | Contenu | État |
|---|---|---|---|---|---|---|---|
| `consumption/olist_quality` | 2 → 3 | 49 → 1 | 2.4 Ko → 4.3 Ko | 2117 → 656 ms | 279 | identique | OK |
| `raw/kafka_events` | 48 → 49 | 148 → 4 | 24.4 Ko → 784.2 Ko | 3063 → 1497 ms | 22552 | identique | OK |
| `staging/events` | 46 → 47 | 46 → 1 | 62.7 Ko → 2742.4 Ko | 1433 → 601 ms | 21305 | identique | OK |
| `staging/olist/_bilan` | 2 → 3 | 19 → 1 | 4.2 Ko → 5.5 Ko | 1252 → 432 ms | 27 | identique | OK |

## Tables laissées telles quelles

| Table | Fichiers | Taille moyenne |
|---|---|---|
| `consumption/data_catalog` | 1 | 16.2 Ko |
| `consumption/olist_sales_daily` | 1 | 252.6 Ko |
| `consumption/orders_per_minute` | 6 | 1.7 Ko |
| `consumption/t09/20261130T151743Z/orders_per_minute` | 1 | 1.6 Ko |
| `consumption/t09/20261130T155635Z/orders_per_minute` | 1 | 1.6 Ko |
| `curated/olist/orders` | 3 | 6052.0 Ko |
| `curated/olist/products` | 3 | 465.5 Ko |
| `curated/olist/sales` | 3 | 2975.5 Ko |
| `staging/olist/_quarantine` | 3 | 3.8 Ko |
| `staging/olist/categories` | 3 | 3.4 Ko |
| `staging/olist/customers` | 3 | 3438.7 Ko |
| `staging/olist/geolocation` | 3 | 4667.2 Ko |
| `staging/olist/order_items` | 3 | 2452.7 Ko |
| `staging/olist/orders` | 3 | 3559.2 Ko |
| `staging/olist/payments` | 3 | 1231.9 Ko |
| `staging/olist/products` | 3 | 455.2 Ko |
| `staging/olist/reviews` | 3 | 3159.8 Ko |
| `staging/olist/sellers` | 3 | 47.0 Ko |
| `staging/quarantine_events` | 7 | 4.1 Ko |

## VACUUM (rétention de 7 jours)

Les fichiers non référencés restent sur le disque tant qu'une version de moins de 7 jours peut en avoir besoin.

| Table | Non référencés | Supprimés |
|---|---|---|
| `consumption/data_catalog` | 72 (0.63 Mo) | 0 (0.00 Mo) |
| `consumption/olist_quality` | 49 (0.12 Mo) | 0 (0.00 Mo) |
| `consumption/olist_sales_daily` | 2 (0.51 Mo) | 0 (0.00 Mo) |
| `consumption/orders_per_minute` | 153 (0.28 Mo) | 0 (0.00 Mo) |
| `consumption/t09/20261130T151743Z/orders_per_minute` | 11 (0.02 Mo) | 0 (0.00 Mo) |
| `consumption/t09/20261130T155635Z/orders_per_minute` | 11 (0.02 Mo) | 0 (0.00 Mo) |
| `curated/olist/orders` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `curated/olist/products` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `curated/olist/sales` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `raw/kafka_events` | 147 (3.60 Mo) | 0 (0.00 Mo) |
| `staging/events` | 46 (2.89 Mo) | 0 (0.00 Mo) |
| `staging/olist/_bilan` | 21 (0.08 Mo) | 0 (0.00 Mo) |
| `staging/olist/_quarantine` | 17 (0.05 Mo) | 0 (0.00 Mo) |
| `staging/olist/categories` | 12 (0.04 Mo) | 0 (0.00 Mo) |
| `staging/olist/customers` | 12 (41.26 Mo) | 0 (0.00 Mo) |
| `staging/olist/geolocation` | 12 (56.01 Mo) | 0 (0.00 Mo) |
| `staging/olist/order_items` | 12 (29.43 Mo) | 0 (0.00 Mo) |
| `staging/olist/orders` | 12 (42.71 Mo) | 0 (0.00 Mo) |
| `staging/olist/payments` | 12 (14.78 Mo) | 0 (0.00 Mo) |
| `staging/olist/products` | 12 (5.46 Mo) | 0 (0.00 Mo) |
| `staging/olist/reviews` | 12 (37.91 Mo) | 0 (0.00 Mo) |
| `staging/olist/sellers` | 12 (0.56 Mo) | 0 (0.00 Mo) |
| `staging/quarantine_events` | 53 (0.05 Mo) | 0 (0.00 Mo) |