# AquaSave — matrice d'évaluation RNCP BC1 et preuves de performance

**Date.** 16 décembre 2026, branche `feature/olist-etl`.

**Objet.** Relier les critères RNCP BC1 applicables aux preuves, tests,
résultats mesurés et limites. La correspondance des codes avec les éléments
du dossier reprend l'index de `docs/validation-rncp-bc1-ameni.md` ;
l'évaluation finale appartient au jury.

**Avertissement de lecture.** Ce document distingue ce qui a été **mesuré ou
rejoué pendant cette mission** de ce qui est **référencé** dans les rapports
antérieurs. Aucun résultat n'est extrapolé. Deux benchmarks ont été exécutés :
`postgres_load.json` (charge pgbench et 7 tests Inventory ciblés) et
`etl_benchmark.json` (trois méthodes de chargement Olist).

## Synthèse de couverture

| Critère | Libellé repris de l'index BC1 | Couverture par cette mission | Preuves principales |
|---|---|---|---|
| C1.1 | Initialisation PostgreSQL isolée, migrations, rôles, clés et contraintes | Partielle : schéma de benchmark et table ETL créés ; migrations 11–14 et rôles référencés | `postgres_load.json`, `etl_benchmark.json`, `database/postgres/13_bc1_roles.sql`, `14_olist.sql` |
| C1.4 | Disponibilité, compteurs, latences, comparaison avant/pendant/après panne | Partielle : latences/TPS/erreurs mesurés ; disponibilité et panne référencées | `postgres_load.json`, `docs/assets/postgres_load_*.svg`, `docs/preuves-bc1/reprise-run.txt` |
| C2.1 | Contrats OpenAPI, authentification, filtres et permissions | Référencée ; tests Inventory ciblés exécutés | `contracts/openapi`, `scripts/bc1/check.py`, `docs/validation-contracts-ameni.md` |
| C2.2 | Déploiement, conteneurs, Outbox, Kafka et Delta | Non rejouée ici ; référencée | `docker-compose*.yml`, `docs/preuves-bc1/reprise-proof.json`, `docs/validation-integration-finale-ameni.md` |
| C2.3 | Contrôles des sources Olist, chargement et rejeu | Directe pour le chargement PostgreSQL de `order_items` ; sources et rejeu complets référencés | `etl_benchmark.json`, `scripts/seed/benchmark_etl.py`, `docs/preuves-bc1/qualite.json`, `olist1.json`, `olist2.json` |
| C2.4 | Contrôles indépendants, KPI, alertes, Prometheus et suites de tests | Directe pour les benchmarks et 7 tests Inventory ; KPI/alertes/Prometheus référencés | `docs/benchmark-performance.md`, `postgres_load.json`, `etl_benchmark.json`, `docs/preuves-bc1/tests.json` |

## C1.1 — Initialisation PostgreSQL isolée, migrations, rôles, clés et contraintes

**Preuves.**

- `database/postgres/00_schema_snapshot.sql`, `05_partitioning.sql`,
  `11_saga_correlation.sql`, `12_inventory_delivery.sql`,
  `13_bc1_roles.sql`, `14_olist.sql`.
- `docs/validation-rncp-bc1-ameni.md` (section « Index des preuves » et
  comptes rendus antérieurs).
- `docs/preuves/validation/postgres_load.json` : initialisation d'un PostgreSQL
  16.14 jetable avec `00_schema_snapshot.sql` puis `05_partitioning.sql`,
  25 partitions, 240 000 commandes, 10 000 clients.

**Tests.**

- `scripts/seed/benchmark_postgres_load.py` : création du schéma et des
  données de charge dans un conteneur `postgres:16` isolé (`--network none`,
  sans volume projet).
- `scripts/seed/benchmark_etl.py` : création du schéma `bench` et de la table
  `bench.order_items` dans un second conteneur isolé.
- Initialisation SQL complète et restauration `pg_dump`/`pg_restore`
  référencées dans `docs/validation-rncp-bc1-ameni.md`.

**Résultats mesurés / référencés.**

- Dans cette mission : PostgreSQL 16.14 démarré, schéma de commandes
  partitionné en 25 partitions, 240 000 commandes et 10 000 clients insérés
  avant les scénarios ; table ETL créée et chargée avec 112 650 lignes.
- Dans les rapports antérieurs : migrations 11 à 14, rôles
  (`olist_loader`, `orders_service`, `inventory_relay`, `orders_relay`,
  `payments_relay`, etc.) et contrôles de privilèges documentés. Ces éléments
  n'ont **pas** été rejoués par les benchmarks de performance.

**Limites.**

- Cette mission ne revalide pas les migrations 11 à 14 ni les privilèges
  moindres ; elle ne remplace pas les contrôles PG-T06 et la recette
  d'intégration antérieure.
- La table ETL de benchmark n'a ni clé primaire, ni clé étrangère, ni index,
  ni contrainte de domaine : elle ne prouve pas la performance du schéma
  Olist de production sous contraintes.
- Les tests de charge ont utilisé `tmpfs` et une seule machine hôte.

## C1.4 — Disponibilité, compteurs, latences, comparaison avant/pendant/après panne

**Preuves.**

- `docs/preuves/validation/postgres_load.json` (scénarios, percentiles,
  transactions, erreurs, intégrité).
- `docs/assets/postgres_load_tps.svg`,
  `docs/assets/postgres_load_latency.svg`.
- `docs/preuves-bc1/reprise-run.txt` et
  `docs/validation-rncp-bc1-ameni.md` pour les compteurs Prometheus et la
  comparaison avant/pendant/après panne.
- `docs/benchmark-performance.md` (méthode, résultats et limites).

**Tests.**

- `pgbench` exécuté dans le conteneur PostgreSQL : smoke 1 client / 3 s, puis
  lecture et écriture à 1, 10, 25 et 50 clients pendant 10 s par scénario.
- 7 tests d'intégration Inventory ciblés sur les accès concurrents et les
  réservations (`InventoryIntegrationTest`), via Maven et Testcontainers.
- Pour la disponibilité et Prometheus : recette antérieure, non rejouée dans
  cette mission.

**Résultats mesurés.**

- Débit `pgbench` observé : de 9 008,5 TPS (lecture, 1 client) à
  75 991,7 TPS (lecture, 25 clients) ; écriture entre 9 402,2 et
  39 065,6 TPS selon le nombre de clients.
- Latence p99 observée : de 0,224 ms (écriture, 1 client) à 5,242 ms
  (écriture, 50 clients).
- Taux d'erreur : 0 % sur les 9 scénarios (3 337 559 transactions traitées,
  0 échec).
- Intégrité : 240 000 lignes initiales, 1 464 546 finales, écart d'écriture
  nul ; les scénarios de lecture n'ajoutent aucune ligne ; la requête de
  lecture renvoie 1 ligne avant et après.
- Tests Inventory ciblés : 7 exécutés, 0 échec, 0 erreur, 13,506 s.
- Résultats de disponibilité et de latence des API avant/pendant/après panne :
  voir `docs/preuves-bc1/reprise-run.txt` (non remesurés ici).

**Limites.**

- Les mesures de latence et de TPS concernent PostgreSQL en local, sur
  `tmpfs`, sans réseau réel, sans réplication ni bascule.
- Aucun seuil de performance n'a été fixé ; les chiffres sont descriptifs.
- Le benchmark ne mesure ni Prometheus, ni les API métier, ni Kafka sous
  charge.
- La preuve de panne et de reprise des services reste celle de la recette
  antérieure ; les benchmarks n'injectent aucune panne.
- Les 7 tests Inventory démontrent la cohérence fonctionnelle sous concurrence
  sur les scénarios testés, pas un débit soutenu.

## C2.1 — Contrats OpenAPI, authentification, filtres et permissions

**Preuves.**

- `contracts/openapi/inventory.yaml`, `contracts/openapi/orders.yaml`,
  `contracts/test_openapi.py`, `scripts/export_openapi.py`.
- `scripts/bc1/check.py`, `docs/validation-contracts-ameni.md`,
  `docs/validation-rncp-bc1-ameni.md` (JWT, rôles, refus 401/403 et
  Gateway).
- `services/inventory/src/test/java/fr/aquasave/inventory/InventoryIntegrationTest.java`
  (tests ciblés exécutés).

**Tests.**

- Contrats OpenAPI : suite locale documentée (10 tests) dans les rapports
  antérieurs, non rejouée dans cette mission.
- Permissions, JWT et filtres : contrôles `scripts/bc1/check.py` et recette
  d'intégration antérieure, non rejoués ici.
- Les 7 tests Inventory ciblés pendant cette mission traversent les routes
  HTTP authentifiées d'Inventory et vérifient les réservations concurrentes,
  les idempotences et les ajustements de stock.

**Résultats.**

- Les 7 tests Inventory ciblés passent (0 échec, 0 erreur).
- Les résultats de contrat OpenAPI, d'authentification JWT, de filtres et de
  permissions sont ceux des rapports antérieurs ; ils ne sont pas
  re-mesurés par les benchmarks de performance.

**Limites.**

- Aucun test de charge des API, de la Gateway ou de la vérification JWT n'a
  été exécuté dans cette mission.
- La matrice de permissions et l'absence de rôle `customer` restent des
  points ouverts documentés dans `docs/validation-rncp-bc1-ameni.md` et
  `docs/validation-integration-finale-ameni.md`.
- Les benchmarks ne valident pas les contrats OpenAPI.

## C2.2 — Déploiement, conteneurs, Outbox, Kafka et Delta

**Preuves.**

- `docker-compose.yml`, `docker-compose.integration.yml`,
  `docker-compose.relays.yml`.
- `docs/preuves-bc1/reprise-proof.json`,
  `docs/preuves-bc1/reprise-published.json`,
  `docs/preuves-bc1/initial-proof.json`,
  `docs/validation-integration-finale-ameni.md`,
  `docs/validation-kafka.md`.
- `database/postgres/11_saga_correlation.sql`,
  `12_inventory_delivery.sql`.

**Tests.**

- Recette intégrée conteneurisée (Kafka KRaft, relays, Spark, Delta,
  MinIO, Prometheus) décrite dans `docs/validation-rncp-bc1-ameni.md` et
  `docs/validation-integration-finale-ameni.md`.
- Tests de panne Kafka/Payments, rejeu et réconciliation outbox → Kafka →
  Delta documentés dans ces rapports.
- Aucun de ces déploiements ou scénarios Kafka n'a été rejoué par les deux
  benchmarks de performance.

**Résultats.**

- Non mesurés dans cette mission. Les résultats de référence sont ceux des
  rapports antérieurs (21 publications, réconciliation, quarantaine vide,
  reprise après panne).
- Les benchmarks de cette mission ont seulement créé puis supprimé deux
  conteneurs PostgreSQL jetables ; ils ne prouvent rien sur le déploiement
  applicatif complet.

**Limites.**

- Aucune validation de déploiement, de Kafka, de Delta, des relays ou de la
  livraison exactly-once n'est apportée par ce benchmark.
- Les conteneurs préexistants ont été préservés et ne font pas partie des
  mesures.

## C2.3 — Contrôles des sources Olist, chargement et rejeu

**Preuves.**

- `docs/preuves/validation/etl_benchmark.json`.
- `docs/benchmark-performance.md` (méthode et résultats).
- `docs/assets/etl_load_time.svg`, `docs/assets/etl_load_throughput.svg`.
- `scripts/seed/benchmark_etl.py`,
  `data/raw/olist/olist_order_items_dataset.csv`.
- `scripts/bc1/load.py`, `docs/preuves-bc1/qualite.json`,
  `docs/preuves-bc1/olist1.json`, `docs/preuves-bc1/olist2.json` pour les
  neuf CSV et le rejeu complet.

**Tests.**

- Benchmark direct : 112 650 lignes `order_items`, trois méthodes
  (`INSERT` individuel, `INSERT` par lots de 1 000, `COPY`), trois tours en
  rotation, sur la même source et le même schéma cible.
- Contrôle d'intégrité après chaque exécution : nombre de lignes, sommes
  `price` et `freight_value`, empreinte MD5 ordonnée avec `COLLATE "C"`.
- Pour les neuf CSV, le staging Delta et le rejeu historique : rapports
  antérieurs non rejoués ici.

**Résultats mesurés.**

| Méthode | Médiane (s) | Débit médian (lignes/s) | Intégrité (3 tours) |
|---|---:|---:|---|
| INSERT individuel | 7,213029 | 15 617,57 | oui |
| INSERT par lots (1000) | 0,764782 | 147 296,88 | oui |
| COPY | 0,219194 | 513 928,30 | oui |

- Source : 112 650 lignes, SHA-256
  `0bc4d068c4fe38cbb01bd90e8746e3c613fe7b4baef75fab7b0e329701c3e279`.
- Empreinte commune aux 9 exécutions :
  `af2eb0eda049adb7e8005db609aa7800`.
- Sommes vérifiées : `price` 13 591 643,70 et `freight_value` 2 251 909,54.
- COPY est 32,91 fois plus rapide que l'INSERT individuel et 3,49 fois plus
  rapide que l'INSERT par lots.

**Limites.**

- Un seul CSV (`order_items`) et une table de benchmark sans clés, index,
  contraintes de domaine ni déclencheurs.
- Une seule machine, `tmpfs`, client `psql` dans le même conteneur.
- Pas de mesure du pipeline complet Olist (`load-olist`, `stage-olist`,
  `quality-olist`), ni du rejeu Delta, ni des neuf CSV.
- Les trois méthodes ont des modèles transactionnels différents, documentés
  dans `docs/benchmark-performance.md`.
- Trois répétitions seulement, sans analyse de variance multi-machines.

## C2.4 — Contrôles indépendants, KPI, alertes, Prometheus et suites de tests

**Preuves.**

- `docs/preuves/validation/postgres_load.json`,
  `docs/preuves/validation/etl_benchmark.json`,
  `docs/benchmark-performance.md`,
  `docs/rncp-bc1-evaluation-matrix.md`.
- `scripts/seed/benchmark_postgres_load.py`,
  `scripts/seed/benchmark_etl.py`,
  `scripts/seed/render_benchmark_charts.py`.
- `docs/preuves-bc1/tests.json`, `docs/preuves-bc1/reprise-run.txt`,
  `scripts/bc1/evidence.py` pour les contrôles indépendants antérieurs.

**Tests.**

- Benchmark `pgbench` : 9 scénarios (smoke inclus), 3 337 559 transactions,
  0 échec, intégrité vérifiée.
- 7 tests Inventory ciblés (concurrence, idempotence, actions terminales,
  ajustements) via Maven/Testcontainers, 0 échec.
- Benchmark ETL : 9 exécutions avec contrôle d'intégrité après chacune.
- Les suites plus larges (Inventory complète, Orders, Payments, tests locaux,
  contrats, PG-T06, validateur Data) et les contrôles KPI/alertes/Prometheus
  sont documentés dans `docs/validation-rncp-bc1-ameni.md` et
  `docs/preuves-bc1/tests.json` ; ils n'ont pas été tous rejoués ici.

**Résultats.**

- Les résultats mesurés dans cette mission sont consignés dans les deux JSON
  et dans `docs/benchmark-performance.md`.
- Les graphiques sont générés uniquement depuis les JSON mesurés ; aucun
  point de donnée n'est saisi manuellement.
- Les résultats KPI, alertes, Dashboard et Prometheus restent ceux des
  rapports antérieurs.

**Limites.**

- Les benchmarks ne constituent pas une suite de tests unitaires ou
  d'intégration complète.
- Aucun test de charge des API, de Kafka, de Spark, de Delta ou de Prometheus
  n'a été exécuté dans cette mission.
- Aucun seuil d'acceptation de performance n'a été défini par le dossier ;
  les résultats sont des mesures comparatives locales.
- Les preuves de disponibilité, de panne et de reprise ne sont pas rejouées
  par les benchmarks.

## Fichiers de preuve produits ou mis à jour

| Fichier | Contenu |
|---|---|
| `scripts/seed/benchmark_postgres_load.py` | Benchmark pgbench dans conteneur PostgreSQL isolé, sauvegarde progressive, tests Inventory réels |
| `scripts/seed/benchmark_etl.py` | Benchmark des trois méthodes de chargement Olist |
| `scripts/seed/render_benchmark_charts.py` | Génération des SVG depuis les seuls JSON mesurés |
| `docs/preuves/validation/postgres_load.json` | 9 scénarios pgbench, intégrité, 7 tests Inventory |
| `docs/preuves/validation/etl_benchmark.json` | 9 exécutions ETL, médianes, débits, intégrité |
| `docs/benchmark-performance.md` | Méthode, résultats, graphiques et limites |
| `docs/rncp-bc1-evaluation-matrix.md` | Présent document |
| `docs/assets/postgres_load_tps.svg` | TPS lecture/écriture par nombre de clients |
| `docs/assets/postgres_load_latency.svg` | p50/p95/p99 lecture/écriture (échelle log) |
| `docs/assets/etl_load_time.svg` | Temps médian des trois méthodes |
| `docs/assets/etl_load_throughput.svg` | Débit médian des trois méthodes |

## Reproduction

```powershell
python scripts/seed/benchmark_postgres_load.py
python scripts/seed/benchmark_etl.py
python scripts/seed/render_benchmark_charts.py
```

Les benchmarks créent et suppriment uniquement leurs conteneurs jetables
`aquasave-load-*` et `aquasave-etl-*`. Aucune opération Git d'écriture n'a été
effectuée.
