# AquaSave — benchmarks de performance (PostgreSQL et chargement Olist)

**Date.** 16 décembre 2026, branche `feature/olist-etl`.

**Périmètre.** Deux mesures distinctes ont été exécutées dans des conteneurs
PostgreSQL 16 jetables, sans port publié et sans toucher aux conteneurs,
volumes, données ou secrets préexistants :

1. charge concurrente `pgbench` dans le conteneur PostgreSQL ;
2. comparaison de trois méthodes de chargement des mêmes lignes Olist dans
   PostgreSQL.

Les résultats bruts sont dans `docs/preuves/validation/postgres_load.json` et
`docs/preuves/validation/etl_benchmark.json`. Les graphiques sont générés
exclusivement à partir de ces deux fichiers par
`scripts/seed/render_benchmark_charts.py`.

> Les chiffres ci-dessous sont ceux réellement mesurés. Aucun objectif de
> débit ni seuil de latence n'a été fixé : il s'agit d'une mesure comparative
> sur une machine locale, pas d'une garantie de production.

## 1. Benchmark PostgreSQL concurrent (`pgbench`)

### Conditions expérimentales

| Élément | Valeur mesurée |
|---|---|
| Image | `postgres:16` (`sha256:fe03a760…bffd54`) |
| Version serveur | PostgreSQL 16.14 (Debian 16.14-1.pgdg13+1) |
| Outil | `pgbench (PostgreSQL) 16.14`, exécuté par `docker exec` |
| Réseau | `--network none`, aucun port publié |
| Stockage | `tmpfs` de 6 Gio, aucun volume projet |
| Schéma appliqué | `00_schema_snapshot.sql` puis `05_partitioning.sql` |
| Données | 10 000 clients, 240 000 commandes, 25 partitions |
| Requête lue | `SELECT id, total_cents` pour `customer_id=42` sur juin 2026 (1 ligne) |
| Écriture | `INSERT` d'une commande pour `customer_id=43` en juin 2026 |
| Mode | `pgbench -n -M simple`, sans vacuum |
| Durée | smoke 3 s, scénarios 10 s chacun |
| Clients / threads | 1, 10, 25 et 50 (`-c N -j N`) |
| Latences | percentiles calculés depuis le journal par transaction de `pgbench` |

Le smoke test a été exécuté séparément (1 client, 3 s). Les huit scénarios
(lecture et écriture pour 1, 10, 25 et 50 clients) ont été lancés un par un,
et le JSON a été réécrit après chaque scénario.

### Résultats mesurés

| Scénario | Clients | TPS | p50 (ms) | p95 (ms) | p99 (ms) | Transactions | Erreurs | Lignes ajoutées |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Smoke lecture (3 s) | 1 | 8 903,7 | 0,094 | 0,179 | 0,242 | 26 699 | 0 | 0 |
| Lecture | 1 | 9 008,5 | 0,094 | 0,175 | 0,230 | 90 070 | 0 | 0 |
| Écriture | 1 | 9 402,2 | 0,087 | 0,176 | 0,224 | 94 005 | 0 | 94 005 |
| Lecture | 10 | 54 451,1 | 0,175 | 0,267 | 0,323 | 544 463 | 0 | 0 |
| Écriture | 10 | 36 018,0 | 0,253 | 0,452 | 0,612 | 359 939 | 0 | 359 939 |
| Lecture | 25 | 75 991,7 | 0,230 | 0,630 | 1,146 | 759 540 | 0 | 0 |
| Écriture | 25 | 39 065,6 | 0,523 | 1,356 | 2,102 | 390 835 | 0 | 390 835 |
| Lecture | 50 | 69 489,6 | 0,580 | 1,430 | 3,185 | 692 241 | 0 | 0 |
| Écriture | 50 | 37 999,3 | 0,988 | 3,308 | 5,242 | 379 767 | 0 | 379 767 |

Taux d'erreur observé : **0 % sur tous les scénarios** (0 transaction en
échec sur 3 337 559 transactions traitées, smoke inclus).

### Intégrité des données

| Contrôle | Résultat |
|---|---|
| Lignes initiales | 240 000 |
| Lignes finales | 1 464 546 |
| Écritures attendues (somme des scénarios d'écriture) | 1 224 546 |
| Écritures réelles (`final - initial`) | 1 224 546 |
| Écart | 0 |
| Scénarios de lecture | 0 ligne ajoutée sur les 4 scénarios |
| Lignes à montant négatif | 0 |
| Requête de lecture avant / après | 1 ligne / 1 ligne |
| Nettoyage du conteneur | effectué (`docker rm -f`) |

### Absence de survente : tests Inventory réels

Le benchmark de charge PostgreSQL ci-dessus ne teste pas la logique de
réservation. L'absence de survente a été vérifiée avec les vrais tests
d'intégration Spring/PostgreSQL d'Inventory, exécutés via le wrapper Maven du
projet :

```text
services/stock-service/mvnw.cmd -B -ntp \
  -Dtest=InventoryIntegrationTest#concurrentUniqueReservationsCannotOversell+concurrentSameKeyCreatesOneReservation+concurrentSameTerminalActionChangesStockOnce+concurrentConfirmAndReleaseHaveOneTerminalWinner+concurrentAdjustmentsOfOneStockHaveOnlyOneWinner+concurrentReservationAndStockReductionCannotViolateReservedQuantity \
  test
```

Résultat enregistré dans `postgres_load.json` :

- 7 tests exécutés, **0 échec, 0 erreur**, 0 ignoré, en 13,506 s ;
- statut `ok: true` ;
- ces tests créent leur propre PostgreSQL jetable avec Testcontainers et
  utilisent le vrai schéma, les vrais verrous et les vraies routes HTTP
  Inventory.

Le test `concurrentUniqueReservationsCannotOversell` soumet 16 réservations
concurrentes et vérifie que 8 réussissent, 8 sont en conflit, et que le stock
et les réservations restent cohérents. Les autres méthodes ciblées vérifient
les clés d'idempotence concurrentes, les actions terminales concurrentes et
les ajustements de stock concurrents. Ils démontrent l'absence de survente
fonctionnelle dans ces scénarios ; ils ne constituent pas une mesure de débit
sous charge prolongée.

### Graphiques

![TPS PostgreSQL par nombre de clients](assets/postgres_load_tps.svg)

![Latences PostgreSQL p50, p95 et p99](assets/postgres_load_latency.svg)

## 2. Benchmark ETL — trois méthodes de chargement PostgreSQL

### Conditions expérimentales

| Élément | Valeur |
|---|---|
| Source | `data/raw/olist/olist_order_items_dataset.csv` |
| Lignes | 112 650 |
| SHA-256 du CSV | `0bc4d068c4fe38cbb01bd90e8746e3c613fe7b4baef75fab7b0e329701c3e279` |
| Table cible | `bench.order_items` (colonnes Olist, `NOT NULL`, sans clé, index ni déclencheur) |
| Colonnes | `order_id`, `order_item_id`, `product_id`, `seller_id`, `shipping_limit_date`, `price`, `freight_value` |
| Conteneur | `postgres:16` jetable, `--network none`, tmpfs 1 Gio |
| Client | `psql` exécuté dans le conteneur |
| Répétitions | 3 tours, méthodes en rotation à chaque tour |
| Chronométrage | temps mural autour de la commande de chargement `docker exec` uniquement |
| Ordre des tours | `insert_individual`, `insert_batch_1000`, `copy` |

Les trois méthodes chargent exactement les mêmes 112 650 lignes, avec les
mêmes valeurs et le même ordre de rotation. Les définitions sont :

- **INSERT individuel** : une instruction `INSERT` par ligne, `psql` en
  autocommit ;
- **INSERT par lots** : instructions multi-lignes de 1 000 lignes, dans une
  seule transaction ;
- **COPY** : unique `\copy ... WITH (FORMAT csv, HEADER true)` depuis le CSV
  source, dans une seule transaction.

### Résultats mesurés (secondes et lignes/s)

| Méthode | Tour 1 (s) | Tour 2 (s) | Tour 3 (s) | Médiane (s) | Min / Max (s) | Débit médian (lignes/s) |
|---|---:|---:|---:|---:|---:|---:|
| INSERT individuel | 7,330849 | 7,213029 | 7,207927 | 7,213029 | 7,207927 / 7,330849 | 15 617,57 |
| INSERT par lots (1000) | 0,805017 | 0,764782 | 0,750079 | 0,764782 | 0,750079 / 0,805017 | 147 296,88 |
| COPY | 0,219194 | 0,230888 | 0,217570 | 0,219194 | 0,217570 / 0,230888 | 513 928,30 |

Comparaisons calculées sur les médianes :

- COPY est **32,91 fois** plus rapide que l'INSERT individuel ;
- COPY est **3,49 fois** plus rapide que l'INSERT par lots de 1 000 ;
- l'INSERT par lots est **9,43 fois** plus rapide que l'INSERT individuel.

Les trois méthodes produisent toutes le même résultat d'intégrité :

| Contrôle | Valeur attendue | Valeur observée |
|---|---|---|
| Nombre de lignes | 112 650 | 112 650 |
| Somme `price` | 13 591 643,70 | 13 591 643,70 |
| Somme `freight_value` | 2 251 909,54 | 2 251 909,54 |
| Empreinte MD5 ordonnée | `af2eb0eda049adb7e8005db609aa7800` | `af2eb0eda049adb7e8005db609aa7800` |
| Intégrité par méthode sur les 3 tours | vraie | vraie |

L'empreinte MD5 est calculée sur l'ensemble des lignes triées par
`(order_id, order_item_id)` avec `COLLATE "C"` pour être indépendante de la
collation locale. Les 9 exécutions (3 méthodes × 3 tours) ont la même
empreinte et les mêmes totaux.

### Graphiques

![Temps médian de chargement Olist](assets/etl_load_time.svg)

![Débit médian de chargement Olist](assets/etl_load_throughput.svg)

## 3. Incidents et corrections observés

- L'ancienne exécution de `benchmark_postgres_load.py` avait échoué avec
  `PostgreSQL not ready after 45 seconds` à cause de la configuration réseau
  Docker et de la publication d'un port. La version corrigée lance `pgbench`
  directement dans le conteneur via `docker exec`, avec `--network none` et
  sans port publié.
- Lors d'un premier essai d'écriture à 25 clients, le `tmpfs` de 512 Mio a été
  saturé (`No space left on device`). Le conteneur jetable a été supprimé et
  l'essai relancé avec un `tmpfs` de 6 Gio.
- Le script d'écriture utilise `customer_id=43` pour que la requête de lecture
  (`customer_id=42`) conserve exactement 1 ligne avant et après les écritures ;
  la première version écrivait sur `customer_id=42` et faussait la lecture.
- Le benchmark ETL a d'abord produit une empreinte différente à cause d'un
  séparateur `E'\n'` interprété en fin de ligne Windows ; le séparateur a été
  corrigé en échappement SQL `E'\\n'` et le tri fixé en `COLLATE "C"`.

## 4. Limites de validation

### Benchmark PostgreSQL

- Une seule machine hôte (Docker Desktop Windows), stockage `tmpfs`, aucun
  disque durable ni réseau réel : les TPS ne sont pas transposables tels quels
  à un serveur distant.
- `pgbench` et PostgreSQL tournent dans le même conteneur ; la latence réseau
  client-serveur est quasi nulle.
- Charge uniquement en lecture simple (1 ligne par index) ou écriture d'une
  ligne ; aucun mélange lecture/écriture, aucune requête analytique lourde,
  aucun `UPDATE`/`DELETE`, aucun vacuum (`-n`).
- Aucun test de bascule, de redémarrage, de réplication ni de saturation
  disque.
- Les tests Inventory sont des tests fonctionnels concurrents sous HTTP, pas
  une mesure de débit soutenue ; le nombre de threads et la durée sont ceux
  des tests.

### Benchmark ETL

- Un seul fichier (112 650 lignes `order_items`), pas les neuf CSV Olist ni le
  pipeline Delta/Kafka complet.
- Table sans clés primaires, clés étrangères, index, contraintes de domaine
  ni déclencheurs : les temps mesurent le chargement nu, pas le coût des
  contraintes de production.
- `psql` est exécuté dans le même conteneur, sur `tmpfs` ; le temps inclut le
  démarrage du processus `psql` mais exclut la création du schéma, la table,
  le `TRUNCATE`, le démarrage du conteneur et le nettoyage.
- Les trois méthodes n'ont pas le même modèle transactionnel (autocommit pour
  l'INSERT individuel, transaction unique pour les lots et COPY) ; c'est le
  comportement défini et documenté pour cette comparaison.
- Trois répétitions seulement ; pas d'analyse statistique avancée, pas de
  mesure de variance inter-machines.

## 5. Reproduction

Depuis la racine du dépôt, avec Docker disponible :

```powershell
python scripts/seed/benchmark_postgres_load.py
python scripts/seed/benchmark_etl.py
python scripts/seed/render_benchmark_charts.py
```

Les deux scripts créent leurs propres conteneurs `aquasave-load-*` et
`aquasave-etl-*`, supprimés dans leur bloc `finally`. Aucune commande Git
d'écriture n'est nécessaire.
