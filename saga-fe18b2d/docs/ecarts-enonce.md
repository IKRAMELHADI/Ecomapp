# Écarts entre `main` et l'énoncé Market

Relevé du 17/12/2026 sur `main` (commit `4ebcdfa`, PR #1 fusionnée le 17/12 à 15h06), corrigé sur la branche `feat/conformite-enonce`.

`main` couvre une bonne partie de l'énoncé, mais 22 écarts ont été relevés : 6 critiques, 8 importants, 8 mineurs. Un 23e a été trouvé pendant les corrections. Pour chaque écart, ce document donne le passage de l'énoncé qui le justifie, ce qui a été constaté sur `main` et ce qui a été fait sur la branche.

Références, dans leur ordre de priorité :

1. l'énoncé officiel (`Projet_final_Market.docx` et `Market.pptx`) ;
2. les précisions de l'enseignant (rôle `customer`, points indispensables) ;
3. le découpage en microservices de l'enseignant ;
4. la grille d'évaluation BC01 (compétences C1.1 à C2.4).

Méthode : lecture du code de `main` fichier par fichier, comparée à chaque exigence. Les corrections sont vérifiées par les tests et les recettes listés dans [integration/branche-conformite-enonce.md](integration/branche-conformite-enonce.md).

## Synthèse

| # | Écart | Gravité | Volet | Compétence | Responsable | Sur la branche |
|---|---|---|---|---|---|---|
| 1 | Alertes temps réel non lancées (`spark-alerts`) | Critique | 4 | C2.2 | Idriss, Ikram | Corrigé |
| 2 | Pas de démarrage en une commande depuis le compose racine | Critique | Tous | C1.4 | Ikram, équipe | Corrigé (clone neuf à rejouer) |
| 3 | Jobs batch du lake lancés par aucun lanceur | Critique | 2 | C1.3, C2.3 | Idriss, Ikram | Corrigé |
| 4 | Aucune CI | Critique | Tous | — | Équipe | Corrigé |
| 5 | ADR PostgreSQL, MongoDB et API absents | Critique | 1, 3 | C1.1, C1.2, C2.1 | Ameni, Ikram | Corrigé |
| 6 | Onglet Logistique sans taux de remplissage ni statut | Critique | 2, 4 | C2.2 | Ikram | Corrigé |
| 7 | Gateway maison au lieu de Kong, Traefik ou NGINX | Important | 3 | C2.1 | Ikram | Corrigé |
| 8 | Pas de jeton de renouvellement | Important | 3 | C2.1 | Ikram | Corrigé |
| 9 | Pas de service Auth ni de routes `/v1/admin/*` | Important | 3 | C2.1 | Ikram, Ameni | Corrigé |
| 10 | Pas de suppression GraphQL ni de stock créé avec le produit | Important | 1, 3 | C1.2 | Ikram, Ameni | Corrigé |
| 11 | Indicateurs data absents de Grafana, alertes data non chargées | Important | 3, 4 | C2.4 | Idriss, Ikram | Corrigé |
| 12 | Mot de passe dans l'historique git | Important | Tous | C1.3 | Équipe | À décider à trois |
| 13 | Ruptures proches non affichées, alertes non rafraîchies | Important | 4 | C2.2 | Ikram | Corrigé |
| 14 | Aucun clic réel publié dans Kafka | Important | 4 | C2.2 | Ikram, Idriss | Corrigé |
| 15 | scrypt au lieu de bcrypt ou argon2 | Mineur | 3 | C2.1 | Ikram | Corrigé |
| 16 | Refus 401/403 journalisés sans utilisateur | Mineur | 3 | C2.1 | Ikram, Ameni | Corrigé |
| 17 | Matrice des droits différente de l'énoncé | Mineur | 3 | C2.1 | Ikram | Corrigé |
| 18 | Statuts « en préparation » et « livrée » jamais atteints | Mineur | 1 | C1.1 | Ameni | Corrigé |
| 19 | Format d'erreur différent pour l'API Dashboard | Mineur | 3 | C2.1 | Idriss | Corrigé |
| 20 | `customer_id` gardé sans limite dans `cart_sessions` | Mineur | 2 | C1.3 | Idriss | Corrigé |
| 21 | Arborescence différente du découpage | Mineur | Tous | — | Équipe | Corrigé |
| 22 | README limité, pas de dossier technique dans le dépôt | Mineur | Tous | — | Équipe | README corrigé, dossier en cours |
| 23 | Stock absent de l'onglet Catalogue | Mineur | 1, 3 | C1.2 | Ikram | Corrigé |

## Écarts critiques

Ces six points font tomber une preuve demandée en soutenance ou un point indispensable de l'enseignant.

### 1. Les alertes temps réel ne sont pas lancées

**Ce que dit l'énoncé**

> Volet 4 : « Au moins un cas d'usage : rupture de stock proche, pic de fraude ou panier abandonné. L'alerte apparaît dans le tableau de bord. »
>
> Onglet Logistique : « Taux de remplissage = stock ÷ capacité, alerte au-dessus de 90 %. »
>
> Preuves attendues, Vue d'ensemble : « une alerte qui apparaît en direct, puis une reprise sans perte après une panne volontaire. »

**Constat sur `main`.** Le job `spark-alerts` (rupture proche, saturation d'entrepôt, panier abandonné, pic de commandes) est rangé sous le profil `alertes` de `compose.recette-kafka.yml`, qu'aucun lanceur n'active. Seul `payment-failures` tourne. La Vue d'ensemble affiche « Aucune alerte enregistrée » pour le stock et les paniers.

**Sur la branche.** `spark-alerts` démarre par défaut avec le `docker-compose.yml` racine (`a692696`).

### 2. Pas de démarrage en une seule commande depuis le compose racine

**Ce que dit l'énoncé**

> Pour tout le projet : « Tout démarre avec une seule commande, expliquée dans le README. »
>
> Volet 3, à montrer : « services lancés avec docker-compose ».
>
> Checklist avant soutenance : « une seule commande pour tout démarrer ».
>
> Découpage de l'enseignant : « `docker-compose.yml` : démarre toute la plateforme avec une seule commande. »

**Constat sur `main`.** Le compose racine ne démarre que la partie data. La plateforme complète passe par un script bash en trois modes qui combine cinq fichiers compose et demande bash et `python3` sur l'hôte. Sous Windows, le script échoue. `scripts/init_env.py` pouvait tirer un secret commençant par un tiret, que `mc` lit comme une option.

**Sur la branche.** Un seul `docker-compose.yml` démarre services, data, supervision et interface ; les autres fichiers compose et les scripts `start-aquasave*.sh` sont supprimés ; `init_env.py` corrigé (`a692696`). Reste à rejouer le démarrage depuis un clone neuf.

### 3. Les traitements batch du lake ne sont lancés par aucun lanceur

**Ce que dit l'énoncé**

> Volet 2, à montrer : « pipeline qui tourne (batch et streaming), schéma des 4 zones, catalogue de données, rapport de qualité. »
>
> Points indispensables : « Streaming (Kafka) et batch » ; « Transformation des données : un processus de transformation et d'intégration de plusieurs sources, fiable à grande échelle. »

**Constat sur `main`.** `curate-events`, `stage-catalog`, `load-catalog`, `build-catalog` et les recommandations ne sont que dans le compose racine, qui forme une autre pile que celle lancée par le script (autres volumes). La zone curated, le catalogue de données et les recommandations restent vides en démonstration.

**Sur la branche.** Un conteneur `batch` enchaîne `load_catalog`, `stage_catalog`, `curate_events`, `reco_aquasave` et `build_catalog` au démarrage puis toutes les 15 min, sur la même pile (`a692696`). `load_catalog` lit le catalogue dans le service Catalogue par GraphQL (`a229082`).

### 4. Aucune intégration continue

**Ce que dit l'énoncé**

> Pour tout le projet : « Tests (unitaires, API, parcours complet) lancés à chaque commit (CI). »
>
> Checklist avant soutenance : « tests verts ».

**Constat sur `main`.** Ni `.github/workflows/`, ni `ci/`.

**Sur la branche.** `.github/workflows/ci.yml` et `ci/` : configuration (compose, Kong, Prometheus), tests des services, des contrats, de la data et de l'interface, puis un parcours complet de 12 contrôles sur la pile métier (`77383d6`, `5a41e3a`).

### 5. ADR manquants pour les bases et l'API

**Ce que dit l'énoncé**

> Volet 1 : « Un ADR par base de données : pourquoi celle-là et pas une autre. »
>
> Comment écrire un ADR : « Une page maximum, au moins un par volet. » L'énoncé donne en exemple « ADR-001 — PostgreSQL pour les commandes et le stock » et « ADR-002 — MongoDB pour le catalogue ».

**Constat sur `main`.** `docs/adr/` ne contient que ADR-003 (lakehouse), ADR-005 (streaming) et ADR-006 (recommandation) : rien pour les bases ni pour le volet 3.

**Sur la branche.** ADR-001 PostgreSQL, ADR-002 MongoDB et ADR-004 gateway et authentification, aux rubriques de l'énoncé (`fb714bf`). Les six ADR tiennent sur une page ; les versions longues d'ADR-003, 005 et 006 sont dans `docs/adr/details/` (`c4595fc`).

### 6. L'onglet Logistique n'affiche ni taux de remplissage ni statut

**Ce que dit l'énoncé**

> Onglet Logistique : « Entrepôts et taux de remplissage en %. Statut : normal ou saturation proche. »

**Constat sur `main`.** L'onglet montre l'identifiant, le nom et la capacité des entrepôts. La route `GET /v1/dashboard/warehouses` renvoie déjà `fill_rate_pct` et `status`, mais l'interface ne l'appelle pas.

**Sur la branche.** L'onglet affiche le remplissage et le statut par entrepôt à partir de `/v1/dashboard/warehouses` (`8b53a9a`).

## Écarts importants

Ces huit points contredisent une exigence écrite de l'énoncé.

### 7. Gateway écrite à la main au lieu de Kong, Traefik ou NGINX

**Ce que dit l'énoncé**

> Volet 3 : « API gateway (Kong, Traefik ou NGINX) : porte d'entrée unique, vérifie l'appelant (clé d'API ou JWT), limite le nombre d'appels. »

**Constat sur `main`.** `services/gateway/app.py` est une application FastAPI ; son quota est une fenêtre gardée en mémoire, qui ne tient pas avec plusieurs instances.

**Sur la branche.** Kong 3.9 sans base, configuré dans `gateway/kong.yml` : vérification du JWT (401), quotas (429), métriques Prometheus et traces OpenTelemetry (`e0717ff`). Kong relit le DNS toutes les 5 s pour suivre un conteneur recréé (`db9bf36`) et signale un service arrêté en 2 s (`3557518`). La gateway Python est supprimée ; ce qu'elle portait est passé dans l'API Dashboard, le Catalogue et Auth.

### 8. Pas de jeton de renouvellement

**Ce que dit l'énoncé**

> Authentification : « login (`POST /v1/auth/login`) → mot de passe vérifié (haché) → JWT valable 15 minutes + jeton de renouvellement → JWT dans `Authorization: Bearer` »

**Constat sur `main`.** Jeton de 900 s sans renouvellement : l'interface déconnecte l'utilisateur à l'expiration.

**Sur la branche.** `POST /v1/auth/refresh` ; jeton de renouvellement stocké haché, avec rotation à chaque usage ; l'interface le renouvelle avant l'expiration (`48e9d69`).

### 9. Pas de service Auth ni d'administration des utilisateurs

**Ce que dit l'énoncé**

> Découpage en microservices : « Auth (bonus, PowerPoint) — Utilisateurs, rôles, JWT — PostgreSQL, schéma `auth` (`users`, `roles`, `user_roles`). »
>
> Rôle admin : « gérer utilisateurs et rôles » ; matrice des droits : « `POST /v1/admin/users`, `POST /v1/admin/roles` : admin seulement. »
>
> Découpage de l'enseignant : « Auth (PostgreSQL · auth) » parmi les services.

**Constat sur `main`.** Le schéma `auth` existe mais aucun service ne le lit. Les comptes internes viennent d'une variable du `.env`, les comptes clients de `orders.customer_accounts`. Aucune route `/v1/admin/*`.

**Sur la branche.** Service `services/auth-service/` sur le schéma `auth` : connexion, renouvellement, déconnexion, `GET /v1/auth/me`, `POST /v1/admin/users` et `POST /v1/admin/roles` réservées à `admin`. L'inscription d'un client passe par `POST /v1/customers` dans Commandes, qui appelle Auth (`48e9d69`).

### 10. CRUD GraphQL incomplet et stock non créé avec le produit

**Ce que dit l'énoncé**

> Preuves attendues, Catalogue : « CRUD GraphQL : créer, lire, modifier, archiver, supprimer. […] Un produit déjà commandé est archivé, jamais supprimé. `product_id` attribué par l'application, unique. Création du stock liée au produit. »

**Constat sur `main`.** Le contrat GraphQL n'a que `createProduct`, `updateProduct` et `archiveProduct`. La ligne de stock n'est créée que par le script de chargement initial.

**Sur la branche.** Mutation `deleteProduct` : supprime, ou archive si le produit a déjà été commandé. Le Catalogue publie `product_created` dans `catalog.events` et Stock crée la ligne à zéro (`f81990d`).

### 11. Indicateurs data absents de Grafana et alertes data non chargées

**Ce que dit l'énoncé**

> Streaming et rôles : « Au moins deux indicateurs par rôle sur Grafana, et montrer qu'une optimisation les fait bouger (plus de partitions → moins de lag). »
>
> Rôle admin : « Métriques toutes les 5 s ; alerte sur le lag […] panne → alerte < 10 s ».
>
> Volet 4 : « Monitoring du flux : messages par seconde, lag, erreurs. »

**Constat sur `main`.** Le tableau Grafana n'a que des panneaux HTTP. Le tableau du pipeline data et les règles `KafkaLagHigh`, `KafkaUnreachable` et `DataServiceDown` ne sont pas chargés. Avec une collecte toutes les 5 s et `for: 10s`, l'alerte de disponibilité arrive après 10 s.

**Sur la branche.** Tableau du pipeline et indicateurs par rôle (`66532cf`) ; un seul Prometheus avec les règles data, collecte toutes les 3 s, évaluation toutes les 1 s (`a909125`). Mesure rejouée : service arrêté signalé en 5,7 s.

### 12. Mot de passe dans l'historique git

**Ce que dit l'énoncé**

> Pour tout le projet : « Jamais de mot de passe dans le dépôt (`.env` non partagé). »
>
> Checklist avant soutenance : « tests verts et aucun mot de passe dans le dépôt ».

**Constat sur `main`.** Les fichiers actuels sont propres, mais le `.env.example` du commit `6177892`, toujours dans l'historique, contient un mot de passe PostgreSQL et MongoDB. La branche `feat/data-platform` le contient encore.

**Sur la branche.** Non traité : réécrire l'historique touche les branches de tout le monde. À décider à trois avant le rendu ; dans tous les cas, ce mot de passe ne doit plus servir nulle part.

### 13. Vue d'ensemble : ruptures proches non affichées, alertes non rafraîchies

**Ce que dit l'énoncé**

> Onglet Vue d'ensemble : « Produits bientôt en rupture. Alertes en direct : rupture proche, échec de paiement, pic de commandes, panier abandonné. »

**Constat sur `main`.** `GET /v1/dashboard/summary` renvoie `low_stock` et les paniers abandonnés, mais l'écran ne les affiche pas. Les alertes ne se rechargent qu'avec le bouton Actualiser.

**Sur la branche.** Produits bientôt en rupture, paniers abandonnés, alertes rechargées toutes les 5 s (`8b53a9a`).

### 14. Aucun clic réel publié dans Kafka

**Ce que dit l'énoncé**

> Onglet Vue d'ensemble, à développer : « Kafka reçoit les événements (clics, commandes). »
>
> Contexte métier : Market « traite plusieurs millions d'événements par jour (clics, recherches, commandes, retours) ».

**Constat sur `main`.** Rien ne publie dans `web.events` à part le producteur de test. Le panier abandonné repose sur des données générées.

**Sur la branche.** Collecteur `data/collector/` (`POST /v1/events/web`) ; la boutique envoie `product_clicked`, `cart_updated` et `checkout_started`, publiés dans `web.events` (`825a095`).

## Écarts mineurs

Ces points ne bloquent aucune démonstration, mais chacun contredit un passage écrit.

### 15. Hachage scrypt au lieu de bcrypt ou argon2

> Règles d'authentification : « Mots de passe hachés (bcrypt ou argon2). »

**Constat sur `main`.** scrypt dans `services/security.py`.
**Sur la branche.** bcrypt dans le service Auth (`48e9d69`).

### 16. Refus 401/403 journalisés sans utilisateur

> Règles d'authentification : « Chaque refus 401/403 est journalisé avec date, utilisateur, action. »

**Constat sur `main`.** Log `access_denied` avec le statut et le droit, sans utilisateur.
**Sur la branche.** Chaque refus est journalisé avec `sub`, méthode, chemin et statut, dans Commandes, Stock et le Catalogue (`a4859fe`, `9b6a89e`).

### 17. Matrice des droits différente de l'énoncé

> Matrice des droits : « `GET /v1/warehouses` : admin, analyst, logistics » ; rôle catalog_manager : « lire les stocks » ; « au moins trois rôles, la matrice de l'équipe ».
>
> Précision de l'enseignant : « Ajoutez un rôle `customer` […] Droits du rôle `customer` : lire le catalogue, créer une commande, lire uniquement ses propres commandes. »

**Constat sur `main`.** `catalog_manager` ne lit pas les stocks ; quatre rôles hérités hors modèle (`viewer`, `order_operator`, `payment_operator`, `logistics_operator`).
**Sur la branche.** Rôles hérités retirés, onglets et droits alignés sur la matrice plus `customer` (`8b53a9a`) ; la commande d'un autre client répond 403 (`9b6a89e`). Codes mesurés dans [matrice-droits.md](matrice-droits.md). `service_account` reste limité aux appels dont Commandes a besoin, comme le dit l'énoncé : « Seulement les appels nécessaires au service ».

### 18. Statuts « en préparation » et « livrée » jamais atteints

> Onglet Commandes : « Statut : payée, en préparation, paiement en échec, livrée. »

**Constat sur `main`.** Statuts présents dans le schéma et le contrat, mais aucune route ne les atteint.
**Sur la branche.** `POST /v1/orders/{id}/status` fait passer une commande payée en préparation, expédiée puis livrée, avec un événement publié par l'Outbox (`fc13f64`).

### 19. Format d'erreur différent pour l'API Dashboard

> Découpage de l'enseignant, dossier `exceptions/` : « Erreurs métier et format d'erreur commun. »

**Constat sur `main`.** Orders, Payments et Inventory répondent en problem+json, l'API Dashboard en `{"detail"}`.
**Sur la branche.** L'API Dashboard répond en problem+json (`fab5e48`).

### 20. `customer_id` gardé sans limite dans `cart_sessions`

> Volet 2 : « Données personnelles : email client remplacé par un code dès staging. »
>
> Points indispensables : « Data Lake : une architecture qui gère plusieurs sources, la performance, la sécurité et la protection des données. »

**Constat sur `main`.** `consumption/cart_sessions` garde `customer_id` sans durée limite.
**Sur la branche.** Purge des paniers après un an et durée de conservation écrite pour chaque table gardée (`6e21fa3`).

### 21. Arborescence différente du découpage

> Découpage de l'enseignant, « Les répertoires du dépôt » : `services/orders-service/`, `stock-service/`, `payment-service/`, `catalog-service/`, `auth-service/`, `gateway/` pour la configuration de Kong, Traefik ou NGINX, `ui/` pour l'application, un seul `docker-compose.yml`.

**Constat sur `main`.** `services/catalog` au lieu de `catalog-service`, gateway dans `services/`, `frontend/` au lieu de `ui/`, `database/` et `databases/` en double, `main.py` à la racine, six fichiers compose.
**Sur la branche.** Dossiers renommés selon le découpage, catalogue en couches, interface dans `ui/`, doublons supprimés (`11644ee`, `d8473f9`, `615fe7b`). `database/` reste à la racine : un seul serveur PostgreSQL pour tous les services, comme le prévoit l'énoncé (« Un seul serveur PostgreSQL, un schéma et un rôle SQL par service »).

### 22. README limité, pas de dossier technique dans le dépôt

> Livrables : « Dépôt de code — code des quatre volets, docker-compose, scripts, README » ; « Documentation — schémas de données, OpenAPI/GraphQL, schéma d'architecture, guide d'utilisation » ; « Dossier technique — 15–25 pages ».

**Constat sur `main`.** Le README décrit surtout le Catalogue ; pas de dossier technique.
**Sur la branche.** README réécrit : démarrage, adresses, comptes, preuves par onglet (`fb714bf`). Le dossier technique est en cours dans `docs/dossier/`.

### 23. Stock absent de l'onglet Catalogue

Trouvé pendant les corrections.

> Onglet Catalogue : « Fiches produits : nom, catégorie, prix, stock. »

**Constat sur `main`.** L'onglet affiche nom, catégorie et prix, sans stock.
**Sur la branche.** Colonne stock dans l'onglet Catalogue, lue dans le service Stock (`8b53a9a`).

## Ce qui était déjà respecté sur `main`

| Volet | Exigence | Où c'est fait |
|---|---|---|
| 1 | Un schéma et un rôle PostgreSQL par service, droits limités par colonne | `database/postgres/03_create_roles.sql`, `13_bc1_roles.sql` |
| 1 | Clés étrangères et `CHECK` sur quantités, montants et statuts | `database/postgres/00_schema_snapshot.sql` |
| 1 | Commandes partitionnées par mois | `database/postgres/05_partitioning.sql` |
| 1 | Sauvegarde et restauration PostgreSQL et MongoDB documentées | `docs/postgresql-backup-restore.md`, `docs/catalog-backup.md` |
| 1 | MongoDB : index texte sur nom et description, index catégorie, `product_id` unique | Service Catalogue |
| 3 | Contrats d'abord, versionnés en `/v1` : OpenAPI, GraphQL, AsyncAPI | `contracts/` |
| 3 | Timeout, retry, circuit breaker et bulkhead côté Commandes | Client HTTP de Commandes |
| 3 | Saga, idempotence par clé, publication par Outbox | Service Commandes et ses relais |
| 3 | Paiement refusé au-dessus de 20 000 centimes | Service Paiement |
| 3 | Traces OpenTelemetry, métriques Prometheus, alerte de disponibilité | `observability/` |
| 2, 4 | Lake en quatre zones, Delta, quarantaine, catalogue de données, KPI par fenêtre avec watermark et checkpoint | `data/` |
| Tous | Les cinq onglets existent et lisent les vraies API | Interface |

## Ce qui reste

- Écart 12 : décision à trois sur l'historique git.
- Écart 2 : rejouer le démarrage depuis un clone neuf.
- Preuves chronométrées de la partie data (Kafka, Spark, lake, API Dashboard).
- Écart 22 : finir le dossier technique.
