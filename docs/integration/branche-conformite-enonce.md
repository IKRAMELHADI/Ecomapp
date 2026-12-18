# Branche `feat/conformite-enonce` : ce qui a changé

Branche créée le 17/12 depuis `main` (4ebcdfa) pour corriger les écarts relevés entre `main` et l'énoncé Market (22 écarts, plus un 23e : le stock absent de l'onglet Catalogue). Sur cette branche seulement, le code de chacun a pu être modifié. Rien n'est poussé : 21 commits locaux, à relire avant toute fusion vers `main`.

Le but : toute l'application démarre avec une commande, et chaque preuve de la soutenance se rejoue en direct depuis le terminal.

## En bref

| Sujet | Avant (`main`) | Après (branche) |
|---|---|---|
| Démarrage | Plusieurs fichiers compose, scripts `start-aquasave*.sh` | Un seul `docker-compose.yml` racine |
| Gateway | Gateway Python maison (`services/gateway/`) | Kong 3.9 sans base, configuration dans `gateway/kong.yml` |
| Authentification | Connexion et comptes dans la gateway Python | Service `services/auth-service/` sur le schéma `auth` |
| Inscription client | `/internal/customer/*` et table `orders.customer_accounts` | `POST /v1/customers` dans Commandes, qui appelle Auth |
| Dossiers | `services/orders`, `payments`, `inventory`, `catalog`, `frontend/` | `services/orders-service`, `payment-service`, `stock-service`, `catalog-service`, `auth-service`, `ui/` |
| Catalogue ↔ Stock | Ligne de stock créée à la main | Événement `product_created` dans `catalog.events`, lu par Stock |
| Statuts de commande | `paid` ou `payment_failed` seulement | `paid` → `preparing` → `shipped` → `delivered`, par `admin` |
| Onglets | Visibles selon d'anciens rôles | Matrice de l'énoncé + rôle `customer` |
| Intégration continue | Aucune | `.github/workflows/ci.yml` et scripts dans `ci/` |
| ADR | ADR-003, 005, 006 (data) | + ADR-001 PostgreSQL, ADR-002 MongoDB, ADR-004 gateway et authentification |

## Démarrer la branche

```sh
git switch feat/conformite-enonce
cp .env.example .env
python scripts/init_env.py      # remplit les mots de passe et la clé JWT
docker compose up -d --build
```

- Interface : http://127.0.0.1:5190 (elle n'appelle que Kong).
- Comptes de démonstration : `admin`, `analyst`, `logistics`, `catalog_manager`, avec le mot de passe `AQUASAVE_DEMO_PASSWORD` du `.env`. Un client s'inscrit depuis la boutique.
- Le conteneur `seed` charge le catalogue MongoDB et les stocks au premier démarrage ; il peut être relancé sans doublon.
- Nouvelles variables dans `.env.example` : `AUTH_DB_PASSWORD`, `AQUASAVE_DEMO_PASSWORD`, `BATCH_INTERVAL_MINUTES`, `CART_SESSION_GAP_MINUTES`. Les mots de passe des bases sont dans `.env` (plus de dossier `secrets/`).

---

## Ameni : Commandes, Paiement, Stock, PostgreSQL

### Dossiers (commit `11644ee`)

- `services/orders` → `services/orders-service`, `services/payments` → `services/payment-service`, `services/inventory` → `services/stock-service`.
- Chaque Dockerfile se construit depuis le dossier du service (contexte = le dossier). Pour cela, `aquasave_runtime.py` et `api_contract.py`, partagés avant depuis `services/`, sont copiés dans `orders-service/` et `payment-service/`. Le script `ci/config.sh` vérifie à chaque commit que les copies restent identiques : **toute modification doit être faite dans les deux copies**.
- Le code de Paiement n'a pas changé, seulement son emplacement et son Dockerfile.

### Inscription des clients (commit `48e9d69`)

- Nouvelle route `POST /v1/customers` dans [orders/routers/customers.py](../../services/orders-service/orders/routers/customers.py). Commandes crée la ligne `orders.customers`, puis demande à Auth de créer le compte (`runtime.auth.create_customer`), dans la même transaction : si Auth refuse, le client n'est pas gardé. Réponse 201, ou 409 si le nom ou l'e-mail existe déjà.
- L'appel à Auth passe par le client résilient existant (`orders/clients/http.py` : délai, nouvelles tentatives, circuit breaker).
- Supprimé : `orders/routers/customer_accounts.py` (`/internal/customer/*`) et la table `orders.customer_accounts`. Les mots de passe ne sont plus dans le schéma `orders`.
- Pourquoi : l'énoncé place les comptes dans le schéma `auth`, et Commandes reste le seul service qui en appelle d'autres.

### Suivi des commandes (commit `fc13f64`)

- Nouvelle route `POST /v1/orders/{id}/status`, réservée à `admin` : fait avancer une commande payée vers `preparing`, `shipped`, puis `delivered` (`CheckoutService.advance_status`).
- Chaque changement écrit un événement `order_status_changed` dans l'Outbox, publié dans `orders.events` par le relais existant.
- Migration [18_order_status_events.sql](../../database/postgres/18_order_status_events.sql).
- Boutons de statut dans l'onglet Commandes.

### Stock initial par événement (commit `f81990d`)

- Nouveau [CatalogEventsListener.java](../../services/stock-service/src/main/java/fr/aquasave/inventory/catalog/CatalogEventsListener.java), activé par `CATALOG_EVENTS_ENABLED=true` dans le compose. Il lit `catalog.events` :
  - `product_created` → `createEmptyStock` : une ligne de stock à zéro ;
  - `product_deleted` → `deleteEmptyStock` : retire les lignes vides du produit.
- `spring-kafka` était déjà dans le `pom.xml`. Stock n'appelle toujours personne.

### Sécurité

- Rôles hérités retirés (`viewer`, `order_operator`, `payment_operator`, `logistics_operator`) dans `ServiceFilter.java` et `aquasave_runtime.py`.
- Émetteur du jeton renommé `aquasave-auth` partout.
- Chaque refus 401 ou 403 est journalisé avec l'utilisateur (`sub`), la méthode et le chemin (`access_denied sub=… method=… path=… status=…`), dans Stock (commit `a4859fe`) comme dans Commandes.

### Circuit breaker visible

- L'énoncé demande de montrer le circuit qui s'ouvre (T12 : « métrique visible »). Le disjoncteur de [http.py](../../services/orders-service/orders/clients/http.py) fonctionnait, mais rien ne le montrait : même 503 qu'il soit ouvert ou non.
- Chaque client porte maintenant le nom de sa dépendance (`inventory`, `payments`, `catalog`, `auth`). Le disjoncteur journalise « circuit ouvert vers inventory pour 5 s apres 3 echecs », puis « circuit referme vers inventory » au premier appel réussi.
- Jauge `aquasave_circuit_breaker_open{dependency}` dans le `/metrics` de Commandes, lue au scrape dans [supervision.py](../../services/orders-service/orders/supervision.py) : elle reste à 1 tant qu'aucun appel n'a réussi depuis l'ouverture. `aquasave_runtime.py` n'est pas touché (copie partagée avec Paiement).
- Panneau « Circuit breaker de Commandes » ajouté au tableau Grafana de la plateforme.
- Test `test_inventory_stopped_circuit_opens_and_recovers` étendu (log et métrique à l'ouverture puis à la fermeture) ; Orders : 71 tests passés.

### PostgreSQL

- [17_auth_service.sql](../../database/postgres/17_auth_service.sql) : schéma `auth` (utilisateurs, `refresh_tokens`, six rôles) et rôle SQL `auth_service`.
- `99-init-service-passwords.sh` prend aussi le mot de passe d'Auth.
- `databases/` supprimé : c'était un doublon de `database/`. `database/` reste à la racine avec `Dockerfile.postgres` (un seul serveur PostgreSQL pour tous les services, écart noté dans l'ADR-001).

### Tests

- Orders : le `conftest.py` lance le Catalogue du dépôt (`catalog.main:app`) dans son propre environnement `services/catalog-service/.venv`. L'ancienne copie tirée de `git archive b738d33` est retirée. Raison : les versions de FastAPI de Paiement et du Catalogue sont incompatibles dans un même environnement.
- `requirements-dev.txt` d'Orders : Orders + Paiement + `pymongo` (le `conftest.py` prépare MongoDB lui-même) + pytest.
- Test d'inscription réécrit : `test_registration_creates_customer_then_account_and_checkout` (201, 409, retrait du client si Auth refuse, puis commande).
- Stock (Maven) : 150 tests passés ; Paiement : 64 passés ; Orders : 53 passés (avec un JDK 21 et le JAR de Stock).

### Fichiers rangés, rien supprimé

- `artifacts/validation` → `docs/preuves/validation` (chemins des scripts PG-T06 corrigés).
- `scripts/smartstock`, `scripts/digital_twin`, `scripts/bc1` restent dans `scripts/`, avec leurs chemins mis à jour vers `orders-service`, `payment-service` et `stock-service`. Ces démos ne passent pas par la gateway : elles démarrent leur propre plateforme temporaire.
  - SmartStock : démo rejouée de bout en bout (connexion, 4 produits du Catalogue, 5 entrepôts, comparaison des stratégies, achat de 12 mousseurs confirmé par SmartStock, achat de 239,20 € refusé et stock rendu, 403 pour le profil boutique sur l'analyse).
  - Jumeau numérique : `python -m unittest test_twin`, 9 tests passés.
  - Guides [demo-smartstock.md](../demo-smartstock.md) et [demo-digital-twin.md](../demo-digital-twin.md) mis à jour.
  - `scripts/smartstock/pipeline.py` et `scripts/bc1/` : chemins mis à jour mais non rejoués. Ces recettes d'avant la fusion récupèrent encore les branches `origin/ikram-feature` et `origin/feat/data-platform` ; le `docker-compose.yml` unique les remplace.

---

## Ikram : Catalogue, Gateway, Auth, interface, observabilité

### Gateway Kong (commit `e0717ff`)

- [gateway/kong.yml](../../gateway/kong.yml) remplace `services/gateway/` (supprimé). Kong vérifie le JWT (signature, émetteur `aquasave-auth`, expiration au plus 900 s) et répond 401 ; chaque service vérifie le rôle et répond 403.
- Quotas : 120 appels par minute au global ; 10 par minute sur connexion, renouvellement et inscription ; 12 par minute sur l'assistant ; 60 par minute sur les clics. Au-delà : 429.
- Métriques Prometheus (port d'état 8100) et traces OpenTelemetry par les greffons de Kong.
- Le `Dockerfile` de `gateway/` injecte la clé JWT depuis `.env` au démarrage.
- Ce qui était dans la gateway Python a été déplacé :
  - le résumé d'observabilité → `GET /v1/dashboard/services` de l'API Dashboard, réservé à `admin` ;
  - l'assistant d'achat → service Catalogue ;
  - la connexion et les comptes → service Auth.
- Guide réécrit : [docs/gateway.md](../gateway.md).

### Service Auth (commit `48e9d69`)

- `services/auth-service/` en couches (`routers`, `schemas`, `services`, `repositories`, `security`, `core`), FastAPI, bcrypt, JWT HS256 avec la clé commune.
- Routes : `POST /v1/auth/login`, `/v1/auth/refresh`, `/v1/auth/logout`, `GET /v1/auth/me`, `POST /v1/admin/users`, `POST /v1/admin/roles`.
- Jeton d'accès de 15 min. Jeton de renouvellement stocké haché, avec rotation à chaque usage.
- Comptes de démonstration créés au démarrage depuis `.env`.
- Contrat `contracts/openapi/auth.yaml` écrit avant le code. Tests : 8 passés.

### Catalogue en couches (commit `d8473f9`)

- `services/catalog` → `services/catalog-service/catalog/` : `main.py`, `routers/`, `schemas/`, `services/`, `repositories/`, `security/`, `clients/`, `core/`.
- `services/security.py` → `catalog/security/auth.py` ; `scripts/catalog_backup.py` et `scripts/shopping_rehearsal.py` → `services/catalog-service/scripts/` (lancer avec `python -m scripts.backup` depuis le dossier du service).
- Tests déplacés de `tests/` vers `services/catalog-service/tests/`. Dans le test d'intégration Mongo, le jeton de lecture utilise le rôle `analyst` : un jeton `customer` sans `customer_id` est désormais refusé.
- Ancien point d'entrée racine `main.py` supprimé.

### Suppression de produit et événements (commit `f81990d`)

- Mutation GraphQL `deleteProduct` : supprime le produit, ou l'archive s'il a déjà été commandé. Le résultat (`Deletion`) dit lequel des deux.
- Le Catalogue publie `product_created`, `product_updated`, `product_archived`, `product_deleted` dans `catalog.events`.
- Nouveau conteneur `catalog-orders-listener` (`python -m catalog.orders_listener`) : lit `orders.events` pour savoir quels produits ont été commandés.
- Limite assumée : pas d'Outbox côté MongoDB (noté dans l'ADR-002).
- Chaque refus est journalisé avec le statut, l'utilisateur, la méthode, le chemin et le droit demandé (commit `a4859fe`).

### Interface (`frontend/` → `ui/`)

- Le service compose s'appelle `ui`, le conteneur `market-ui`.
- Onglets selon la matrice des rôles ([ui/src/main.jsx](../../ui/src/main.jsx)) :

| Public | Onglets |
|---|---|
| Visiteur | Boutique |
| `customer` | Boutique, Commandes (les siennes) |
| `catalog_manager` | Overview, Catalog (édition) |
| `analyst` | Overview, Orders, Catalog, Logistics (lecture) |
| `logistics` | Overview, Orders (lecture), Catalog (lecture), Logistics |
| `admin` | Les cinq, dont Platform Observability |

- Catalog : colonne stock (écart 23) et bouton Supprimer.
- Orders : colonne client, statuts en français, boutons de suivi pour `admin`.
- Logistics : remplissage et statut par entrepôt (`/v1/dashboard/warehouses`).
- Overview : produits bientôt en rupture, paniers abandonnés, alertes rechargées toutes les 5 s.
- `session.jsx` : connexion par `/v1/auth/login`, renouvellement automatique avant l'expiration, déconnexion par `/v1/auth/logout`.
- Nouveau `tracking.js` : la boutique envoie `product_clicked`, `cart_updated` et `checkout_started` au collecteur, qui les publie dans `web.events`.
- Tests de l'interface : 11 passés.

### Observabilité (commit `a909125`)

- Un seul Prometheus pour toute la plateforme : collecte toutes les 3 s, évaluation toutes les 1 s. Un service arrêté passe en alerte en moins de 10 s.
- Règles et tableau du pipeline data ajoutés à `observability/` : deux tableaux Grafana.
- `observability/compose*.yml` supprimés (tout est dans le compose racine).
- `observability/demo.py` réécrit pour la pile du compose : trace Kong → Catalogue dans Jaeger, erreur GraphQL comptée, puis arrêt et relance du conteneur du Catalogue suivis dans l'API Dashboard, Prometheus et Grafana. Trois passages : alerte en 5,7 s, Kong en 503 pendant la panne.
- Guide réécrit : [docs/observability.md](../observability.md).

---

## Idriss : plateforme data

- Un conteneur `batch` enchaîne `load_catalog`, `stage_catalog`, `curate_events`, `reco_aquasave` et `build_catalog` au démarrage, puis toutes les 15 min. Les recommandations se mettent donc à jour sans lancer de job à la main.
- `load_catalog` lit le catalogue dans le service Catalogue par GraphQL. Si le service est vide ou injoignable, il garde le dernier dépôt, sinon le fichier de départ.
- Collecteur `data/collector/` (`POST /v1/events/web`) pour les clics et le panier.
- `GET /v1/dashboard/services` pour l'onglet Platform Observability ; erreurs au format problem+json.
- `spark-alerts` démarre par défaut. Purge des paniers à 1 an. Tableau Grafana du pipeline.

## Commun

- Contrats régénérés : AsyncAPI (événements `catalog.events` et `order_status_changed`), GraphQL (`deleteProduct`, `Deletion`), OpenAPI d'Orders, de l'API Dashboard et d'Auth. `scripts/export_openapi.py --check` ne montre aucune dérive ; tests des contrats : 49 passés.
- Fichiers compose supprimés : `compose.ameni.yml`, `compose.olist-source.yml`, `compose.publication.yml`, `compose.recette-kafka.yml`, `docker-compose.integration.yml`, `docker-compose.relays.yml`. Les scripts `scripts/start-aquasave*.sh` aussi.
- Anciens tests racine : `tests/` → `scripts/tests/`. `test_gateway.py` et `test_observability.py` sont retirés avec la gateway Python.
- Documentation : nouveaux ADR-001, 002, 004 ; README réécrit (démarrage, adresses, comptes, preuves par onglet) ; [docs/matrice-droits.md](../matrice-droits.md) avec les codes mesurés.

## Intégration continue

[.github/workflows/ci.yml](../../.github/workflows/ci.yml), à chaque commit :

| Job | Ce qu'il vérifie |
|---|---|
| `config` | Copies partagées identiques, `docker compose config`, configuration Kong, configuration et règles Prometheus |
| `services` | Auth, Catalogue (avec MongoDB), Paiement, scripts, contrats |
| `stock-orders` | Maven `verify` sur Stock, puis pytest d'Orders |
| `data` | Images data, API Dashboard, collecteur et leurs tests |
| `ui` | `npm ci`, tests, build |
| `parcours` | Démarre la pile métier et joue [ci/parcours.py](../../ci/parcours.py) |

Le parcours fait 12 contrôles : 401 sans jeton, jeton falsifié refusé, inscription, commande payée, demande rejouée, refus au-dessus de 200 € avec stock rendu, un client ne voit que ses commandes, commande sans `customer_id` rattachée au client du jeton, 403 sur la commande d'un autre client, `customer` refusé sur les entrepôts, `analyst` refusé à la commande. Dernier passage en local : 12/12. La CI n'a pas encore tourné sur GitHub, puisque rien n'est poussé.

## Vérifications faites

| Vérification | Résultat |
|---|---|
| `ci/config.sh` | OK |
| `ci/parcours.py` | 10/10 |
| Auth | 8 passés |
| Catalogue (avec MongoDB) | 22 passés |
| Paiement | 64 passés |
| Stock (Maven) | 150 passés |
| Orders | 53 passés |
| Jumeau numérique | 9 passés |
| Démo SmartStock | Rejouée de bout en bout |
| `ci/parcours.py` | 12/12, dont commande d'un autre client (403) et `customer_id` pris dans le jeton |
| Contrats | 49 passés |
| API Dashboard | 137 passés |
| Collecteur | 10 passés |
| Interface | 11 passés |
| Scénarios du rôle `customer` (`docs/specs/role-customer.md`) | 16/16, et refus journalisés partout |
| Archivage d'un produit | Il sort des recommandations après un passage du batch et y revient après réactivation |

Pas encore fait :

- la suite data complète ;
- le démarrage depuis un clone neuf ;
- les preuves chronométrées.

## Points à décider ensemble

1. **Commande d'un autre client** (tranché) : 403, refus journalisé avec le `sub`, comme tout refus de droit dans les services ; 404 seulement pour une commande inexistante.
2. **`customer_id` à la commande** (tranché) : un client peut l'omettre, Commandes prend celui du jeton ; s'il l'envoie, il doit être le sien (403 sinon). L'interface qui l'envoie continue de fonctionner. Obligatoire pour un compte interne (422).
3. **`sub` du jeton** (tranché) : reste le nom d'utilisateur. Le lien compte-commandes passe par `customer_id`, stable ; changer le `sub` toucherait Auth, les comptes techniques et les journaux sans rien apporter.
4. **Recettes d'avant la fusion** : `scripts/bc1` et `scripts/smartstock/pipeline.py` ont leurs chemins à jour mais n'ont pas été rejoués ; le `docker-compose.yml` unique les remplace. À garder ou à retirer.
5. **Kong et le DNS** (corrigé) : Kong gardait l'ancienne adresse d'un conteneur recréé (durée de vie Docker de 600 s, puis adresse périmée resservie jusqu'à 3 600 s) et répondait 502 ou 503. Il relit maintenant le DNS toutes les 5 s (`KONG_DNS_VALID_TTL`, `KONG_DNS_STALE_TTL`, `KONG_DNS_NOT_FOUND_TTL` dans le compose). Mesure : Catalogue recréé sur une nouvelle adresse, un seul 502 pendant son démarrage puis 200, contre plus de 70 s de 502 avant. Délai de connexion ramené de 60 s à 2 s, sans nouvelle tentative, et DNS en adresses A seulement : un service arrêté donne un 503 immédiat au lieu d'une attente.
6. **Longueur des ADR** (corrigé) : les six ADR tiennent sur une page A4 (rendu en 11 pt, marges de 2 cm), aux rubriques de l'énoncé. Les versions longues d'ADR-003, 005 et 006, avec tous les tableaux de droits, de conservation et de mesures, sont rangées telles quelles dans `docs/adr/details/` et liées depuis chaque ADR.
7. **Fusion vers `main`** : vos branches ont pu avancer depuis le 17/12. Les dossiers ayant changé de nom, une fusion directe fera des conflits ; mieux vaut reporter vos derniers changements sur cette branche, puis fusionner.
8. **Historique de `main`** (écart 12) : pas touché ici, à décider à trois.

## Où regarder

```sh
git log --oneline main..feat/conformite-enonce             # les 21 commits
git diff -M --stat main..feat/conformite-enonce -- services/orders-service services/payment-service services/stock-service
git diff -M --stat main..feat/conformite-enonce -- services/catalog-service services/auth-service gateway ui observability
```
