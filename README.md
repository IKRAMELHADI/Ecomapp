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

## Déroulement de la démo

Environ 10 minutes. Ouvrir à l'avance l'application (une fenêtre `admin`, une fenêtre privée pour le client), Grafana, Kafka UI et la console MinIO. Les commandes complètes sont dans le tableau « Preuves en direct ».

| # | Compte et écran | Action | Ce qu'on montre |
|---|---|---|---|
| 0 | terminal | `docker compose ps`, puis `python ci/parcours.py` | toute la plateforme démarrée par un seul compose ; 12 contrôles OK |
| 1 | client (inscription depuis la boutique), puis `admin` sur la Vue d'ensemble | commander un Mousseur pour robinet (7,90 €), « Payer maintenant » avec la carte d'acceptation | commande payée ; l'événement `order_created` dans Kafka UI (topic `orders.events`, onglet Messages) ; le KPI augmente du montant en 5 s environ |
| 2 | client, puis `admin` sur Commandes et Logistique | panier de plus de 200 € (9 Douchettes économiques), ou carte de refus | paiement refusé, réservation rendue au stock : la Saga |
| 3 | `admin` sur la Vue d'ensemble, terminal | `produce_stock.py` | alertes de rupture proche en haut de la liste en quelques secondes ; lag des consommateurs dans Kafka UI |
| 4 | `admin` sur Observabilité, terminal | `docker kill market-spark-orders`, une commande, `docker compose up -d spark-orders` | « Spark KPI » en panne, puis KPI rattrapé exactement après la relance (checkpoint) |
| 5 | `admin` sur Observabilité et Grafana | `docker compose stop inventory`, trois commandes, `docker compose start inventory` | service en panne détecté, circuit breaker ouvert (panneau « Circuit breaker de Commandes »), reprise |
| 6 | `analyst` | se connecter, parcourir les onglets | onglets en lecture, pas d'Observabilité ; la route `/v1/dashboard/services` lui répond 403 |
| 7 | console MinIO, `data/validation/` | parcourir les zones du lake et les rapports | raw, staging, curated et consumption ; preuves chronométrées (alertes, compaction, time travel, réplication Kafka) |

À savoir avant de commencer :

- la gateway limite les connexions à 10 par minute depuis un même poste : attendre une minute après `parcours.py` avant de changer plusieurs fois de compte ;
- relancer chaque service arrêté pendant la démo (`docker compose start …`) et ne pas lancer `parcours.py` pendant l'arrêt de Paiement : une commande interrompue à ce moment garde son stock réservé tant qu'elle n'est pas reprise (« Reprendre le paiement » côté client) ;
- ne pas lancer les preuves chronométrées de `data/validation/` pendant la démo : elles écrivent dans les mêmes topics et gonflent les KPI ;
- si la console MinIO ne répond plus, `docker restart market-minio`.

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

## Données Olist

Historique de ventes réel (jeu public « Brazilian E-Commerce Public Dataset by Olist », 2016 à 2018, en BRL), traité à part de la boutique, sous le profil `olist`. Déposer ses 9 fichiers CSV dans `data/raw/olist/` (ignoré par Git), puis, plateforme démarrée, lancer dans cet ordre :

```bash
docker compose run --rm load-olist      # raw/olist : fichiers tels quels et manifeste
docker compose run --rm stage-olist     # staging : UTC, centavos, clients pseudonymisés, quarantaine
docker compose run --rm quality-olist   # rapport de qualité : data/validation/olist-qualite/run-*/rapport.md
docker compose run --rm load-olist-pg   # schéma PostgreSQL olist, refusé si le rapport n'est pas OK
docker compose run --rm curate-olist    # curated et KPI par date et catégorie
docker compose run --rm features-olist  # feature store, un instantané par mois
docker compose run --rm reco-olist      # modèle de recommandation évalué face à la popularité
```

Le rapport de qualité donne, table par table, les lignes lues, chargées, mises en quarantaine et signalées, avec leurs motifs. `load-olist-pg` garde les identifiants source, les dates et la devise BRL, et vérifie les statuts et le rapprochement des montants contre ce rapport ; relancé, il n'ajoute rien. Relevé du 18/12 : 451 464 lignes dans 6 tables en 17 s, 0 au second passage ; son rôle `olist_loader` ne peut qu'ajouter et lire dans le schéma `olist`.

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
| `docs/` | ADR (`docs/adr/`), schémas d'architecture (`docs/architecture/`), procédures (sauvegardes, gateway, observabilité) et preuves (`docs/preuves/`) |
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
