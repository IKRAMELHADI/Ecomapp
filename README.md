# AquaSave — Ecomapp

Projet de plateforme e-commerce et de préparation des données Olist. Le dépôt contient les scripts PostgreSQL, les contrôles des CSV et la configuration locale PostgreSQL/MongoDB. Le backend Inventory Spring Boot reste à développer.

## Organisation

| Dossier | Contenu |
|---|---|
| `database/postgres/` | Snapshot, rôles techniques et partitionnement PostgreSQL |
| `scripts/seed/` | Analyse des CSV Olist : valeurs manquantes, relations, doublons, montants et statuts |
| `data/raw/olist/` | Données source locales, exclues de Git |
| `data/generated/` | Données générées locales, exclues de Git |
| `docs/` | Architecture, rapport de préparation ETL et revue de code |
| `artifacts/validation/PG-T06/` | Guide, validateurs et preuves C1.1 / EC1 |
| `tests/` | Tests de régression des validateurs, sans base requise |

## Démarrage local

Docker Compose utilise un fichier `.env` local non versionné. Les variables attendues sont `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `MONGO_ROOT_USER` et `MONGO_ROOT_PASSWORD`. Les scripts de droits PostgreSQL attendent la base et le propriétaire `aquasave`.

```powershell
docker compose up -d
```

PostgreSQL est publié sur `localhost:5433` et MongoDB sur `localhost:27018`. Compose ne monte pas les scripts SQL d'initialisation : démarrer les conteneurs ne reconstruit pas automatiquement les schémas.

Pour reconstruire et vérifier PostgreSQL, suivre le [guide PG-T06](artifacts/validation/PG-T06/GUIDE_VALIDATION_MANUELLE.md). Le script de partitionnement `05` supprime et recrée deux tables ; la procédure de validation l'exécute uniquement sur une instance temporaire vide.

Le contrôle en lecture seule sur la base de développement utilise aussi `INVENTORY_DB_USER=inventory_service` et `INVENTORY_DB_PASSWORD` dans `.env` :

```powershell
python artifacts/validation/PG-T06/verify_development.py
```

## Contrôles Olist et tests

Les scripts utilisent uniquement la bibliothèque standard Python et retrouvent les CSV depuis leur emplacement dans le dépôt.

```powershell
python scripts/seed/analyze_olist.py
python scripts/seed/validate_olist.py
python scripts/seed/check_duplicates.py
python scripts/seed/check_amounts.py
python scripts/seed/check_order_status.py
python -B -m unittest discover -s tests -v
```

Les scripts Olist produisent des diagnostics exploratoires : un lancement réussi ne signifie pas que toutes les données sont propres. Les règles de transformation et de chargement restent à développer.

## Avancement Ameni — PostgreSQL

### Preuve des performances : index et partitionnement

```powershell
python -B scripts/seed/benchmark_postgres.py
python -B -m unittest discover -s tests -v
```

Prérequis du benchmark : Docker actif et image `postgres:16` disponible localement. Le script reconstruit le schéma `00` puis le partitionnement `05` dans un conteneur jetable sans réseau, sans port publié et sans volume du projet. Il ne se connecte pas à la base de développement. Les données synthétiques sont générées directement en SQL : 10 000 clients et 240 000 commandes réparties sur les 24 mois de 2026–2027.

La requête retrouve une commande du client 42 en juin 2026. Le script retire l'index `idx_orders_customer_date` uniquement dans cette base temporaire, mesure la requête, puis recrée l'index existant dans le schéma et recommence. Chaque cas comporte un échauffement puis cinq `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`. Les plans, temps, résultats et contrôles sont conservés dans un seul [fichier de preuve](artifacts/validation/postgres_performance.json), remplacé à chaque exécution.

Résultat du 4 décembre 2026, PostgreSQL 16.14 :

| Contrôle | Résultat observé |
|---|---|
| Volume chargé | 240 000 commandes |
| Avant index | `Seq Scan`, médiane d'exécution 0,978 ms |
| Après index | `Index Scan`, médiane d'exécution 0,036 ms |
| Résultat métier | Même ligne avant et après : commande 50042, montant 1 500 centimes |
| Élagage des partitions | Seule `orders_2026_06` est consultée dans les deux cas |
| Nettoyage | Conteneur temporaire supprimé |
| Tests automatisés | 11 tests réussis, dont rejet d'un résultat vide, d'un index absent et d'une partition supplémentaire ; nettoyage après délai dépassé |

Ces durées concernent l'exécution SQL avec cache chaud, un client et des données synthétiques. Elles varient selon la machine et ne mesurent pas la latence HTTP. Aucun seuil de rapidité n'est imposé au test ; celui-ci vérifie les résultats, les plans et le nettoyage. La tâche de performances complète reste ouverte : charge simultanée, latence, erreurs, absence de survente et de double paiement restent à vérifier avec les API métier.

### Rôle des tables et contraintes (C1.1)

| Tables | Besoin métier et justification |
|---|---|
| `auth.users`, `auth.roles`, `auth.user_roles` | Séparer les comptes et les rôles permet plusieurs rôles par compte. Email et nom de rôle uniques ; clé composée de l'association et clés étrangères pour éviter doublons et références inexistantes. |
| `inventory.warehouses`, `inventory.stock` | Un produit peut être présent dans plusieurs entrepôts : stock identifié par `(product_id, warehouse_id)`. Quantités positives ou nulles et réservation inférieure ou égale au stock. La capacité de l'entrepôt est positive, mais son respect cumulé n'est pas encore garanti. |
| `inventory.stock_reservations` | Conserver le suivi des réservations séparément du stock. Quantité strictement positive, statuts contrôlés et clé d'idempotence unique. La FK composée impose un stock existant ; la cohérence du compteur réservé doit aussi être assurée par les transactions du futur service. |
| `orders.customers`, `orders.orders`, `orders.order_items` | Séparer le client, l'en-tête et les lignes évite de répéter les informations client à chaque article. Montants en centimes et quantités contrôlés. Après `05`, la FK `(order_id, order_created_at)` rattache chaque ligne à la bonne commande partitionnée. La somme des lignes doit encore être contrôlée par le service. |
| `payments.payments` | Isoler l'état des paiements et leur clé d'idempotence du cycle de commande. Montant positif ou nul et statuts contrôlés. La clé reste nullable dans le schéma actuel : l'API devra l'exiger pour empêcher les paiements rejoués. |

Les schémas séparent les responsabilités et permettent les droits par service. Les produits restent dans MongoDB : aucun lien PostgreSQL ne peut en vérifier directement l'existence. Le format partagé de `product_id` reste à convenir avec Ikram avant les API (entier SQL actuel, identifiant source Olist textuel). Les dates Olist historiques utilisent actuellement la partition `DEFAULT`, les partitions mensuelles couvrant 2026–2027.

Prochaine étape du lot Ameni : aligner `product_id` et le contrat Inventory avec Ikram, puis exposer le stock et tester les réservations concurrentes et l'idempotence. Ensuite viennent Payments, Orders et la compensation de commande. Le chargement Olist avec Idriss, la sauvegarde/restauration et la résilience restent à réaliser et à tester séparément.

## Documentation et preuves

- [Architecture existante et cible](docs/architecture/architecture.mmd)
- [Rapport de préparation ETL Olist](docs/reports/AquaSave_Rapport_Preparation_ETL_Olist.pdf)
- [Revue de code et nettoyage](docs/REVUE_CODE.md)
- [Reconstruction isolée PG-T06](artifacts/validation/PG-T06/run-20261113T203403Z/rapport.md)
- [Connexion Inventory à la base de développement](artifacts/validation/PG-T06/development-20261113T203907Z/rapport.md)

Ne pas versionner `.env`, les CSV source, les données générées ni les sauvegardes locales.

Les preuves PG-T06 conservent un `rapport.md` lisible et un `results.json` complet par exécution. Les journaux individuels, dont le contenu était entièrement dupliqué dans le JSON, ont été supprimés ; le validateur ne les recrée plus.
