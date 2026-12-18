# AquaSave — plateforme e-commerce et data

Boutique d'équipements d'économie d'eau, construite pour le projet Market : microservices (Auth, Catalogue, Commandes, Stock, Paiement), gateway Kong, Kafka, Spark Structured Streaming, lakehouse MinIO + Delta Lake, API Dashboard, supervision Prometheus, Grafana et OpenTelemetry.

## Démarrer

Prérequis : Docker avec Compose v2 (environ 12 Go de mémoire libre pour la plateforme complète) et Python 3.

```bash
python scripts/init_env.py   # crée .env depuis .env.example et génère les secrets locaux
docker compose up -d         # démarre toute la plateforme
```

Au premier lancement, la construction des images prend plusieurs minutes. Le conteneur `seed` charge les 24 produits et leurs stocks, puis le conteneur `batch` alimente le lake et les recommandations (première passe en 3 minutes environ, puis toutes les 15 minutes). `docker compose ps` montre l'état de chaque service.

| Adresse | Contenu |
|---|---|
| http://127.0.0.1:5190 | Application AquaSave (5 onglets selon le rôle, plus la boutique) |
| http://127.0.0.1:3000 | Grafana : tableaux plateforme et pipeline data |
| http://127.0.0.1:9090 | Prometheus |
| http://127.0.0.1:16686 | Jaeger : traces |
| http://127.0.0.1:9001 | Console MinIO (zones du lake) |
| http://127.0.0.1:8080 | Kafka UI, en lecture seule : topics, messages des événements, lag des consommateurs |

L'interface n'appelle que la gateway, qui vérifie le jeton (401) et les quotas (429) ; chaque service contrôle ensuite le rôle (403).

## Comptes

Le mot de passe des comptes de démonstration est la valeur `AQUASAVE_DEMO_PASSWORD` du fichier `.env`.

| Compte | Onglets |
|---|---|
| visiteur | Boutique |
| client (inscription depuis la boutique) | Boutique, Mes commandes |
| `catalog_manager` | Vue d'ensemble, Catalogue (édition) |
| `analyst` | Vue d'ensemble, Commandes, Catalogue, Logistique (lecture) |
| `logistics` | Vue d'ensemble, Commandes et Catalogue (lecture), Logistique |
| `admin` | Les cinq onglets, gestion des comptes |

## Preuves en direct

Commandes à lancer depuis la racine pendant que la plateforme tourne ; l'effet se voit dans l'onglet indiqué. Sous Git Bash, préfixer les commandes qui contiennent un chemin de conteneur (`/validation/...`) par `MSYS_NO_PATHCONV=1`.

| Onglet | Commande | Effet attendu |
|---|---|---|
| Commandes | `python ci/parcours.py` | résultat de chaque contrôle dans le terminal : commande payée, refus au-dessus de 200 € avec stock rendu, rejeu idempotent, 401 et 403 ; les deux commandes du client `recette-…` apparaissent dans l'onglet (compte `admin`) |
| Commandes | `docker compose stop inventory`, commander trois fois, puis `docker compose start inventory` | les trois premières commandes attendent quelques secondes avant le 503, les suivantes échouent tout de suite : circuit ouvert (`docker compose logs orders` : « circuit ouvert vers inventory », panneau « Circuit breaker de Commandes » dans Grafana, métrique `aquasave_circuit_breaker_open`) ; une commande repasse quelques secondes après le redémarrage |
| Vue d'ensemble | `docker run --rm --network ecomapp_default -e KAFKA_BOOTSTRAP=kafka:9092 market-data python produce_stock.py --count 300 --rate 20` | alertes de rupture proche en quelques secondes, en haut de la liste |
| Vue d'ensemble | `docker kill market-spark-orders`, passer une ou deux commandes, puis `docker compose up -d spark-orders` | « Spark KPI » passe en panne dans l'onglet Observabilité ; après la relance, le KPI augmente exactement du montant des commandes passées pendant l'arrêt (checkpoint, sans perte ni doublon) |
| Catalogue | créer un produit dans le formulaire | sa ligne de stock à zéro apparaît (événement `product_created`) ; un produit déjà commandé est archivé au lieu d'être supprimé |
| Logistique | `docker compose run --rm -e PYTHONPATH=/app -v ./data/validation/time-travel:/validation --entrypoint python curate-olist /validation/validate.py` (profil `olist`, après le chargement Olist) | dans le terminal : incident sur un KPI retrouvé en relisant la version précédente, puis annulé par `RESTORE` ; rapport dans `data/validation/time-travel/run-*/`. Dans l'onglet : taux de remplissage et saturation proche des entrepôts. Zones du lake dans la console MinIO, catalogue de données par `docker compose --profile batch run --rm build-catalog` ; autres preuves du lake dans `data/validation/` |
| Observabilité | `docker compose stop payments`, puis `docker compose start payments` | Paiement « Indisponible » avec son alerte dans l'onglet et dans Grafana en moins de 10 s, puis retour à la normale |
| Auth | se connecter avec `admin` puis avec `analyst` | la santé des services (`/v1/dashboard/services`) répond à `admin` et refuse `analyst` (403) ; l'onglet n'est proposé qu'à `admin` |

## Dépôt

| Dossier | Contenu |
|---|---|
| `contracts/` | contrats écrits d'abord : OpenAPI, GraphQL, événements Kafka (AsyncAPI) |
| `services/` | `auth-service`, `catalog-service`, `orders-service`, `payment-service`, `stock-service` |
| `data/` | Kafka, Spark, lakehouse, batch, API Dashboard, collecteur de clics |
| `gateway/` | configuration Kong |
| `observability/` | Prometheus, Grafana, OpenTelemetry |
| `ui/` | application React |
| `database/` | scripts PostgreSQL (un schéma et un rôle par service) |
| `docs/` | ADR (`docs/adr/`), architecture, preuves (`docs/preuves/`), documentation data (`docs/data/`) |
| `ci/` | scripts lancés par l'intégration continue |

## Tests

La CI (`.github/workflows/ci.yml`) lance à chaque commit les tests des services, des contrats, de la plateforme data, de l'interface, la validation de la configuration (compose, Kong, règles Prometheus) et le parcours complet à travers la gateway. En local :

```bash
bash ci/config.sh     # compose, Kong, Prometheus, copies partagées
bash ci/auth.sh       # service Auth sur une base jetable
python ci/parcours.py # parcours de commande sur la plateforme démarrée
```

## Décisions

- [ADR-001 PostgreSQL](docs/adr/ADR-001-postgresql-commandes-stock-paiements.md)
- [ADR-002 MongoDB](docs/adr/ADR-002-mongodb-catalogue.md)
- [ADR-003 Lakehouse](docs/adr/ADR-003-lakehouse-minio-delta.md)
- [ADR-004 Gateway, API et authentification](docs/adr/ADR-004-gateway-api-authentification.md)
- [ADR-005 Kafka et Spark Streaming](docs/adr/ADR-005-kafka-spark-streaming.md)
- [ADR-006 Feature store et recommandation](docs/adr/ADR-006-feature-store-recommandation.md)
