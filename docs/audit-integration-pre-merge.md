# AquaSave — Audit d’intégration avant merge

Audit du **12 décembre 2026**, sur les objets Git effectivement récupérés. **Merge non autorisable en l’état** : les services d’Ameni ont des contrats exploitables, mais le Gateway, Catalog et la plateforme Data ne sont pas encore raccordés à ces contrats. Les corrections ci-dessous sont des propositions : aucune implémentation n’a été modifiée.

## 1. État des branches et préservation locale

Remote vérifié : `origin`, `https://github.com/IKRAMELHADI/Ecomapp.git`. Branche de travail : `feature/olist-etl`, HEAD `44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8`. État initial : index et arbre propres, aucun fichier non suivi. Il n’y avait donc aucune modification à mettre de côté et aucun stash n’a été créé.

`git fetch --all` a réussi. Les références distantes étaient déjà aux commits ci-dessous ; la récupération n’a pas annoncé de nouvelle avancée. Cela confirme leur disponibilité locale à la date de l’audit, sans supposer de travail non poussé par l’équipe.

| Branche | Commit complet audité | État / dernier sujet |
|---|---|---|
| locale + `origin/feature/olist-etl` | `44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8` | Synchronisées ; catalogue AquaSave et ajustements du stock testés, 05/12 |
| locale + `origin/feature/postgresql-setup` | `f85ec1a7cecba75a0cf128bf4ef562625b61423f` | Synchronisées ; contrôles qualité Olist, 31/10 |
| locale `main` | `52906501685aeb5346cac56ed99756f4b3697b96` | Deux commits derrière `origin/main` |
| `origin/main`, cible de `origin/HEAD` | `6177892145f0e87d3a05564558fe22e2577b91ab` | Ancien socle « microservices », 23/10 |
| `origin/chore/structure-depot` | `43cc8241ff2f13939cfc99f4d36ad16ef954caae` | Arborescence pédagogique, 01/12 ; principalement emplacements réservés |
| `origin/ikram-feature` | `b738d33f4f7abde0ee1e2840dafe01cf46b2c016` | Documentation d’intégration, 12/12 |
| `origin/feat/data-platform` | `7eb6cb892fd20449a19844667da447ba67b2ab3f` | Journal et suivi E5, 08/12 |

Dans la suite, **A = `feature/olist-etl@44b9f97`**, **I = `ikram-feature@b738d33`**, **D = `feat/data-platform@7eb6cb8`**. Chaque référence de fichier s’applique à ce snapshot, et non à un futur état de la branche. Les responsables proposés suivent les périmètres constatés : Ameni pour PostgreSQL/Inventory/Payments/Orders, Ikram pour Catalog/Gateway/frontend/supervision, Idriss pour Data. Ils restent à valider en équipe.

Base commune de A avec I et D : `52906501685aeb5346cac56ed99756f4b3697b96`. Comparaison `HEAD...origin/ikram-feature` : **10 commits propres à A / 10 propres à I** ; avec D : **10 / 59**. Le diff depuis la base commune apporte 68 fichiers, 7 054 insertions et 1 suppression côté I, et 105 fichiers, 12 749 insertions côté D. Un diff entre les deux sommets affiche les services absents des branches sœurs : ce n’est pas une preuve de suppression volontaire du travail d’Ameni.

Deux worktrees détachés ont permis la lecture et les essais sans checkout sur A : `%TEMP%/aquasave-audit-20261212-44b9f97/ikram` et `%TEMP%/aquasave-audit-20261212-44b9f97/idriss`, aux commits I et D. Après contrôle de leurs sources inchangées, ils ont été retirés avec `git worktree remove`, sans forçage. Le checkout principal est le seul worktree restant. Les dépendances d’audit ont été installées dans un environnement temporaire distinct, pas dans les environnements des services existants.

Les 89 fichiers suivis préexistants et `.env` ont été protégés par comparaison d’empreintes avant/après, sans publier d’empreinte ni de contenu secret. Aucun service n’a été démarré contre les bases de développement ; aucun import, migration, seed, backup/restauration ou `docker compose up` n’a été exécuté. Seul ce rapport est ajouté au dépôt. Aucun merge, rebase, reset, commit ou push n’a été exécuté.

## 2. Derniers travaux disponibles et documentation récupérée

| Périmètre | Commits récents examinés | Travail réellement présent |
|---|---|---|
| Ameni | `44b9f97`, `471914e`, `3747f90`, `bb0a14a` | PUT du stock, 24 produits, Saga Orders durable, Payments EUR, réservations transactionnelles |
| Ikram | `b738d33`, `6ff66ef`, `d11eb8e`, `3f15b2c`, `deca943`, `e49fa9b`, `71e6c97`, `1daa7c1` | Catalog GraphQL/MongoDB, React, JWT/RBAC Gateway, Prometheus/Grafana/OTel, sauvegarde MongoDB, recommandations frontend, assistant Qwen avec repli |
| Idriss | `7eb6cb8`, `75767a0`, `7cdf074`, `cfb724c`, `6be9e96` | Kafka/Spark/Delta/MinIO, traitement Olist, KPI/alertes, features et recommandations Olist, API Dashboard/recommandations, politiques d’accès et validations |

Le fichier [I — `docs/integration-equipe.md`][I-doc] a été récupéré et lu intégralement, lignes 1–193. Il indique lui-même que les besoins proposés ne sont pas des réponses observées (lignes 3–7). Il repère le conflit de paiement UUID/entier, mais sa description d’Inventory, du schéma SQL et des routes partagées est dépassée par A.

**Les trois fichiers `contracts/openapi/orders.yaml`, `inventory.yaml`, `payments.yaml` liés à sa ligne 34 sont absents des arbres Git audités** A, I, D, `origin/main` et `origin/chore/structure-depot`. Leur contenu ne peut pas être audité. Les contrats réellement disponibles sont `services/inventory/openapi.yaml` sur A, les générateurs OpenAPI Payments/Orders sur A, `contracts/graphql/catalog.graphql` sur I et `data/api/openapi.yaml` sur D. Il faut publier/relier ces sources réelles, pas reconstituer des contrats supposés.

## 3. Cartographie des composants et des données

| Composant / propriétaire | Architecture réelle et stockage | Entrée locale / dépendances |
|---|---|---|
| Inventory / Ameni, A | Spring Boot 4.1.0, Java 21, controllers → services → repositories JDBC → records `entity`, DTO séparés ; PostgreSQL `inventory` | `127.0.0.1:8081` ; `inventory_service`, PostgreSQL `5433/aquasave` ; pas de Catalog client |
| Payments / Ameni, A | FastAPI ; `routers`, `schemas`, `services`, `clients`, `repositories`, `models` ; PostgreSQL `payments` | `127.0.0.1:8082` ; `payments_service`, PostgreSQL 5433 ; simulation EUR, aucun prestataire externe |
| Orders / Ameni, A | Django ; mêmes couches Python ; SQL explicite, dataclasses, pas d’ORM Django ; schéma `orders` + `checkout_requests` | `127.0.0.1:8083` ; `orders_service`, PostgreSQL 5433 ; clients REST Inventory/Payments directs |
| Catalog / Ikram, I | FastAPI + Strawberry GraphQL ; `schema.py` / `storage.py`, MongoDB ; validation JWT des mutations | Port de lancement documenté 8000 ; défaut MongoDB 27022, base `catalog`, collection `products` |
| Gateway / Ikram, I | FastAPI ; routage HTTP explicite, module `services/security.py`, quotas mémoire, HTTPX | 8080 dans les guides ; Catalog 8000, Orders 8001, Inventory 8002, Payments 8003 par défaut |
| Frontend / Ikram, I | React 19.1.1 + Vite 7.1.5 ; client GraphQL, session JWT, recommandations et assistant | Vite 5173 ; proxy Gateway 8080 ; Orders/Logistics/Overview encore écrans réservés |
| Supervision / Ikram, I | Prometheus 9090, Grafana 3000, OTLP HTTP 4318, Jaeger 16686 ; Compose séparé | Cibles et résumé actuels limités à Catalog/Gateway ; pas de surveillance intégrée des trois API d’Ameni |
| API Dashboard / Idriss, D | FastAPI/Pydantic ; routers → services → repository Delta, JWT ; tables MinIO/Delta en lecture | Hôte 8010 → conteneur 8000 ; summary, alerts, recommendations et metrics ; pas de route health |
| Transport / Idriss, D | Kafka 3.9.1 KRaft, broker unique ; init topics ; producteurs synthétiques | Kafka hôte 9094 / interne `kafka:9092` ; aucun producteur métier dans A |
| Lake et traitements / Idriss, D | MinIO, Spark 3.5.9/Delta 3.3.3 ; streaming, staging, qualité, compaction/rétention, curated, features/reco Olist | Zones raw/staging/curated/consumption/checkpoints ; comptes et politiques séparés ; exporter et validations propres |
| PostgreSQL / Ameni, A | Scripts `00`, `03`, `05`, `06`, `07` ; rôles par schéma ; commandes partitionnées, FK composée | Le Compose ne monte pas ces scripts à l’initialisation ; `05` reconstruit deux tables, exclusivement sur instance vide lors des recettes |

**Logistics n’est pas un microservice exécutable identifié dans ces snapshots.** L’écran Logistics d’I vise les fonctions entrepôts/stock d’Inventory ; les événements `logistics.events` de D constituent un contrat de transport, pas une API HTTP de livraison trouvée dans le code. Les dossiers `*-service` de `chore/structure-depot` ne remplacent pas les services exécutables ci-dessus.

Le seed A contient 24 produits 1001–1024, 6 catégories, prix en centimes EUR, `status`, SKU, `images`, provenance démo ; son chargeur cible `aquasave.products` et initialise Inventory séparément sans réécrire les stocks existants. I fournit un autre seed (IDs 1–3, `active`). D utilise encore des prix synthétiques pour 1001–1010 et des identifiants Olist dans ses traitements historiques. Ces trois jeux ne sont pas interchangeables.

Les rôles SQL d’A sont distincts des rôles JWT : [A — droits PostgreSQL][A-roles], lignes 37–79 et privilèges par défaut suivants. Aucun accès direct au schéma d’un autre service ne doit remplacer un appel métier. Le schéma `auth.users` d’A n’est pas relié au login Gateway : celui-ci utilise des comptes locaux configurés et des hashes scrypt, pas cette table.

## 4. Matrice comparative des contrats API

Les codes ci-dessous sont ceux des contrôleurs/routeurs réels. « GW » désigne I. Les corps traversent le proxy sans traduction ; une route autorisée par le proxy n’atteste donc pas de sa compatibilité avec l’amont.

| Opération | Implémentation de référence | Gateway / consommateur actuel | Écart |
|---|---|---|---|
| GET `/v1/warehouses` | A : `200` tableau `{id,name,capacity_units}` | GW route présente, `inventory:read` | Destination par défaut erronée ; pas de statut d’entrepôt dans le DTO |
| POST `/v1/warehouses` | A : `{name,capacity_units}` → `201`; 400/409/503 | Pas de route GW | Provisionnement indisponible par GW |
| GET `/v1/inventory?product_id=1001` | A : `200` tableau par entrepôt `{product_id,warehouse_id,quantity,reserved_quantity,available_quantity}` ; `[]` si absent ; 400/503 | GW reconnaît seulement `/v1/inventory/1001` | Vrai chemin rejeté 404 ; chemin GW inexistant dans A |
| POST `/v1/inventory` | A : `{product_id,warehouse_id,quantity}` → `201`; 400/404/409/503 | Pas de route GW | Création initiale déjà disponible dans A, absente du proxy |
| PUT `/v1/inventory/{product_id}` | A : `{warehouse_id,quantity,expected_quantity}` ; quantité absolue, réservations conservées ; `200`; 400/404/409/503 | GW accepte seulement GET/POST au niveau du dispatcher | 405, aucune transmission |
| POST `/v1/reservations` | A : `{order_id,product_id,warehouse_id,quantity}` + clé ; `201`, rejeu `200`; 400/404/409/503 ; `id` UUID | GW route présente, `inventory:write` | Type UUID approprié ici ; conserver tous les champs et la clé |
| POST `/v1/reservations/{id}/confirm` | A : confirme, décrémente physique et réservé ; `200` idempotent ; 400/404/409/503 | Pas de route GW | Saga bloquée si clients redirigés vers GW |
| POST `/v1/reservations/{id}/release` | A : libère seulement le réservé ; `200` idempotent ; 400/404/409/503 | GW route présente | Auth technique restant à raccorder |
| POST `/v1/payments` | A : `{order_id,amount_cents,currency:"EUR"}` + clé ; `201` même si refus métier, rejeu `200`; 409/422/500/503 | GW route présente, `payments:write` | Lire `status`, pas seulement HTTP 201 ; seuil accepté ≤ 20 000 centimes |
| GET `/v1/payments/{payment_id}` | A : entier positif ≤ 2 147 483 647 ; `{id,order_id,amount_cents,currency,status,created_at,decline_reason}` ; 200/404/422/500/503 | GW n’accepte qu’une forme UUID | Incompatibilité confirmée ; réponse historique peut être BRL |
| POST `/v1/orders` | A : mono-produit `{customer_id,product_id,warehouse_id,quantity,unit_price_cents,currency:"EUR"}` + clé ; 201/200, 409/422/503 notamment | GW route présente, `orders:write` ; timeout 5 s | Prix client non contrôlé par Catalog ; délai/reprise à intégrer |
| GET `/v1/orders/{order_id}` | A : `{order_id,created_at,status,stage,total_cents,currency,reservation_id,payment_id,retryable}` ; 200/404/422/503 | GW accepte ID décimal | Pas de lignes, pas de données client dans le résumé actuel |
| GET `/v1/orders` | A : même URL que création, contrôleur POST → 405 `Allow: POST` | GW annonce une lecture et transmet | Pas de liste implémentée ; pas de pagination/filtres |
| GraphQL `/graphql` | I : `products`, `product`, catégories ; mutations create/update/archive ; ID chaîne décimale, `active`, prix en centimes | Client React conforme au SDL I | Pas conforme au seed A pour statut/DB ; pas de devise/SKU/images exposés |
| GET `/v1/dashboard/summary?date=AAAA-MM-JJ` et `/alerts` | D : journée UTC, montants centimes, devise EUR, détails de fraîcheur ; JWT ; 503 si table absente | Pas de route GW ; Overview réservé | API existante sur D, raccordement absent |
| GET `/v1/recommendations?product_id=1001&limit=4` | D : `{product_id,fallback,model,window_days,as_of,recommendations:[{rank,product_id,reason,category,avg_price_cents,currency,orders_in_window}],source}` | React attend `{product_ids:["1001",...]}`, sans Authorization ; GW sans route | Enveloppe, auth et chemin non intégrés |
| GET `/health`, `/metrics` | I : Catalog health Mongo + métriques ; GW health constant + métriques ; D : metrics uniquement ; A : aucun de ces endpoints métier | Scrape I limité à I ; scrape D séparé | Couverture et readiness incomplètes |

Références : [A — Inventory controller][A-inv-controller], [A — OpenAPI Inventory][A-inv-api], [A — DTO stock][A-stock-dto], [A — Payments router][A-pay-router], [A — Payments schemas][A-pay-schema], [A — Orders routes][A-order-urls], [A — Orders router/OpenAPI][A-order-router], [A — Orders schemas][A-order-schema], [I — Gateway][I-gw], [I — Catalog SDL][I-sdl], [D — contrat API][D-openapi].

## 5. Incompatibilités confirmées et limites établies

P0 : empêche un parcours intégré correct ou sa sécurisation. P1 : fonctionnalité d’intégration, exploitation ou données manquante. P2 : décision de périmètre à figer. Les responsables et les modifications minimales sont proposés ; ils ne constituent pas une autorisation de changer les branches.

### F01 — Identifiant de paiement : entier contre UUID — P0

- **Preuves / comportement :** I, `services/gateway/app.py:35` exige 36 caractères UUID ; A, `services/payments/payments/routers/payment.py:32–38` exige un entier int32, et `schemas/payment.py:30` renvoie un entier. A, `orders/clients/business.py:19–25` consomme également un entier. La sonde GW authentifiée rejette `/v1/payments/42` en 404 sans appeler l’amont et transmet une forme UUID au mock. Ce dernier 200 est une réponse simulée, pas un succès de Payments réel.
- **Cause et correction minimale :** liste de routage GW fondée sur un ancien contrat ; accepter un ID décimal positif borné et conserver le modèle PostgreSQL/Payments existant. Ne pas convertir les paiements en UUID.
- **Responsable :** Ikram ; Ameni valide le contrat. **Risque :** régression des tests GW qui emploient aujourd’hui des UUID. **Tests :** paiement réel puis GET par son `id`, UUID/0/négatif/hors limite, rôle autorisé/interdit, idempotence inchangée. Sources : [I-GW][I-gw], [A-Payments][A-pay-router].

### F02 — Consultation du stock : mauvais chemin et mauvaises attentes d’absence — P0

- **Preuves / comportement :** I, GW ligne 33 et doc d’intégration lignes 19/44 : chemin `/inventory/{id}`. A, `InventoryController.java:55–60` et OpenAPI lignes 50–114 : query `product_id`, tableau de stocks, absence `200 []`. Le DTO expose explicitement le disponible. Sonde : vrai GET → 404 sans transmission ; ancien chemin transmis au mock seulement.
- **Cause et correction :** contrat ancien côté consommateur. Conserver le GET testé d’A ; aligner la règle GW, les liens de documentation et le futur écran Logistics. Afficher séparément « aucun stock enregistré » et « stock existant disponible = 0 ».
- **Responsable :** Ikram ; revue Ameni. **Risque :** écran traitant un tableau comme un objet ou un stock absent comme une panne. **Tests :** plusieurs entrepôts, `[]`, zéro disponible, identifiant absent/texte/hors limite, erreurs 503. Sources : [controller][A-inv-controller], [DTO][A-stock-dto], [GW][I-gw].

### F03 — PUT d’ajustement, confirmations et provisionnement absents du Gateway — P0

- **Preuves / comportement :** A implémente POST entrepôt/stock et PUT dans `InventoryController.java:30–47`, confirm/release dans `ReservationController.java:37–44`. OpenAPI A : PUT ligne 115, confirm ligne 212. I, `app.py:30–37,139–146` n’expose aucun de ces ajouts et refuse globalement PUT. Sondes : PUT 405 ; confirm et les deux POST de provisionnement 404.
- **Cause et correction :** le proxy n’a pas évolué avec Inventory. Ajouter les méthodes/chemins et permissions dédiées ; conserver le corps `expected_quantity`, la quantité absolue et les erreurs 409. Autoriser confirm au service Orders ; distinguer ajustement/provisionnement des réservations plutôt que donner toutes les écritures à tous les opérateurs.
- **Responsable :** Ikram pour le proxy/RBAC, Ameni pour les tests communs. **Risque :** survente ou écrasement si le PUT devient un incrément ou perd la comparaison de quantité ; extension excessive des droits. **Tests :** reprise du PUT, ajustement concurrent, capacité/réservations, création en double, confirm/release répétés et opposés, Saga complète via l’architecture d’auth retenue. Sources : [Inventory][A-inv-controller], [service stock][A-inv-service], [réservations][A-res-controller], [GW][I-gw].

### F04 — JWT Gateway et Data incompatibles, rôles non alignés — P0

- **Preuves / comportement :** I, `services/security.py:17–27,45–54,69–80` : `role` singulier, issuer/audience contrôlés, TTL 900 s, rôles `logistics_operator`/`order_operator`/etc. D, `data/api/app/security/auth.py:19–35` : `roles` liste obligatoire, aucun audience/issuer fourni à `jwt.decode`. D, `routers/dashboard.py:11` définit les lecteurs `admin,catalog_manager,analyst,logistics` ; `routers/recommendations.py:4,16` les réutilise. `JWT_SECRET` contre `AQUASAVE_JWT_SECRET` pour le nom de configuration.
- **Reproduction :** la validation Data réelle refuse en 401 un JWT Gateway signé avec la même clé synthétique (`MissingRequiredClaimError`). Ajouter seulement `roles` laisse le refus 401 (`InvalidAudienceError`, PyJWT 2.10.1). Une clé commune seule ne résout pas le contrat.
- **Correction minimale :** convenir d’un contrat unique émetteur/audience/claims et mapper explicitement les rôles existants dans Data, en validant signature, durée et droits. Le choix le moins invasif est de faire consommer les JWT I à D ; ne pas désactiver la validation d’audience. Définir les droits KPI des rôles manquants et le renouvellement des jetons techniques sans journaliser de secret.
- **Responsables :** Idriss + Ikram ; Ameni pour l’identité technique Orders. **Risque :** refus généralisé ou accès excessif si on accepte indistinctement plusieurs formats. **Tests :** JWT réel GW → D, absence/mauvais algorithme/signature/issuer/audience/expiry, liste de rôles mal typée, matrice 401/403/200, expiration en cours de reprise. Sources : [JWT I][I-security], [JWT D][D-auth], [routes D][D-reco-router].

### F05 — Services métier accessibles sans auth, clients techniques non préparés — P0

- **Preuves / comportement :** A, contrôleurs Inventory, Payments router lignes 26/37, Orders router lignes 55–76 et `orders/settings.py` ne vérifient pas de JWT ; `SecurityMiddleware` Django n’est pas une authentification métier. I sécurise ses routes métier au Gateway et ses mutations directement dans Catalog. A, `orders/clients/http.py:38–52` n’envoie que la clé d’idempotence, pas Authorization. Rediriger ces clients vers le GW entraîne des refus ; exposer les amonts contourne les permissions GW.
- **Correction minimale :** choisir puis appliquer un périmètre réseau interne et une validation JWT à l’entrée métier, avec identité technique Orders à privilèges minimaux. Préserver les appels directs internes si retenus, mais les authentifier ; ne pas réutiliser le token navigateur comme identité du service. Les comptes SQL techniques restent distincts et limités à leurs schémas.
- **Responsables :** Ameni pour ses entrées/clients ; Ikram pour RBAC, émission et frontières réseau. **Risque :** casser Saga/reprise/sondes en ajoutant l’auth sans token technique ; droits trop larges sur confirm/release/PUT. **Tests :** mêmes refus en accès direct et via GW, token humain/technique, mauvaise permission, rotation/expiry, reprises avec les mêmes clés. Sources : [clients A][A-order-http], [router A][A-order-router], [JWT I][I-security], [droits SQL][A-roles].

### F06 — Catalog ne sait pas lire les produits AquaSave existants — P0

- **Preuves / comportement :** A, `data/seed/aquasave_catalog.json:5–28` utilise `status:"active"`; `scripts/seed/seed_catalog.py` cible `aquasave.products`. I, `services/catalog/storage.py:7–21` utilise par défaut Mongo 27022/base `catalog`, et `schema.py:46–51` lit `document["active"]`. Mapper le premier produit A avec cette méthode réelle lève `KeyError('active')`. Le filtre `active:true` ne sélectionne pas un document sans ce champ. D attend aussi `status == "active"` dans `data/api/app/repositories/lake.py:76–77`.
- **Cause et correction minimale :** jeux/contrats Mongo développés séparément. Configurer Catalog sur la base de l’environnement d’intégration et ajouter une adaptation explicite `status` ↔ `active` pour lecture/écriture/archivage ; conserver provenance, SKU, photos, prix et IDs 1001–1024. Choisir une représentation canonique et synchroniser le snapshot Data ; éviter deux champs d’activité contradictoires. Pas de reseed destructif ni de remplacement par les IDs 1–3.
- **Responsables :** Ikram, validation Ameni ; Idriss pour l’export consommé. **Risque :** catalogue vide, erreurs GraphQL, réactivation de produits archivés, perte de photos. **Tests :** 24 fiches existantes, filtres actif/inactif/catégorie, mutation/archive/relecture et visibilité Data ; import rejoué sans perte de champs. Les noms d’index diffèrent aussi (`uq_product_id` A / nom automatique I) : compatibilité de création d’index à vérifier sur MongoDB temporaire, non reproduite ici. Sources : [seed][A-seed], [stockage I][I-storage], [schema I][I-catalog], [lake D][D-lake].

### F07 — Deux schémas PostgreSQL incompatibles portent les mêmes responsabilités — P0

- **Preuves / comportement :** I et D embarquent `databases/postgres/001_init.sql:4–35`, avec `orders.customers.customer_id`, `orders.orders.order_id BIGINT`, FK simple d’items. A utilise `customers.id`, `orders.id`, partitionnement et FK `(order_id,order_created_at)` ; `orders/repositories/order.py:7–10,25–32` dépend de cette structure, complétée par `07_orders_checkout.sql`. Des `CREATE TABLE IF NOT EXISTS` anciens ne migrent pas ces colonnes.
- **Correction minimale :** déclarer `database/postgres/00_schema_snapshot.sql` puis `03`, `05`, `06`, `07` comme source de référence pour une reconstruction **vide et isolée** ; retirer l’ancien `001` des procédures d’initialisation actives après accord. Pour toute base non vide, concevoir une migration dédiée avec sauvegarde/restauration vérifiée ; ne jamais lancer `05` comme une mise à jour anodine.
- **Responsables :** Ameni pour SQL ; Ikram/Idriss pour leurs procédures/Compose. **Risque :** échec Orders, perte de partitions/données, suppression des protections EUR/BRL. **Tests :** reconstruction jetable PG-T06, FK/contraintes/rôles, commandes dans partitions attendues, `06` refuse devise historique inconnue, `07` et Saga fonctionnent ; comparaison de données sur restauration isolée. Sources : [SQL ancien][I-sql], [snapshot A][A-snapshot], [partitionnement][A-partition], [checkout SQL][A-checkout-sql], [repository][A-order-repo].

### F08 — Ports, noms de services, volumes et démarrage non unifiés — P0

- **Preuves / comportement :** A, `docker-compose.yml:2–35` : PostgreSQL 5433, `mongo` 27018, volumes `postgres_data`/`mongo_data`. I et D : PostgreSQL 5432, `mongodb` 27022 et `mongodb_data`. I, GW lignes 23–28 vise Orders 8001, Inventory 8002, Payments 8003, alors qu’A utilise 8083/8081/8082. Les Compose racine ne construisent pas ces trois API métier. D ajoute une API 8010 et une grande plateforme, pas le Gateway/React d’I.
- **Correction minimale :** préparer un Compose/override d’intégration explicite, à projet et volumes dédiés. Mapper `ORDERS_API_URL → 8083`, `INVENTORY_API_URL → 8081`, `PAYMENTS_API_URL → 8082` pour un GW sur l’hôte ; dans un conteneur employer les DNS et ports internes appropriés, jamais `127.0.0.1` pour joindre un autre conteneur. Conserver `INVENTORY_URL` et `PAYMENTS_URL` côté Orders selon l’architecture retenue. Définir dépendances, healthchecks et provisionnement SQL sans connecter les volumes de développement.
- **Responsables :** équipe ; Ameni pour PG/APIs, Ikram pour GW/Catalog/supervision, Idriss pour Data. **Risque :** brancher une base vide différente et croire à une perte, réutiliser un volume incompatible, afficher de faux signaux verts. **Tests :** résolution des cibles réelles, arrêt/reprise de chaque dépendance, isolation du projet/volumes/ports ; configuration rendue avec valeurs synthétiques, aucun `.env` réel affiché. Sources : [Compose A][A-compose], [Compose I][I-compose], [Compose D][D-compose], [GW][I-gw], [config Orders][A-order-config].

### F09 — Prix et existence du produit non vérifiés lors de la commande — P0 pour un checkout intégré

- **Preuves / comportement :** A, `orders/schemas/order.py:9–21`, `repositories/order.py:25–32` accepte le prix du client et calcule le total à partir de celui-ci ; aucun client Catalog dans Orders/Inventory. Un stock existant suffit pour la réservation. I archive dans MongoDB seulement (`schema.py:157–163`) : un ancien stock peut donc encore être commandé directement. D, `produce_orders.py:13–23` utilise d’autres prix pour les mêmes IDs : 1001 = 4 990 centimes contre 790 dans A.
- **Correction minimale :** ajouter une lecture Catalog contrôlée au début d’une nouvelle commande, vérifier existence/activité/devise et fixer un instantané de prix côté serveur. Si `unit_price_cents` est conservé dans la requête, le comparer au prix de référence et refuser un écart. Au rejeu, réutiliser l’instantané durable de la commande ; ne pas recalculer une demande déjà payée après changement de prix. Garder les générateurs synthétiques explicitement séparés des événements de vente.
- **Responsables :** Ameni + Ikram ; Idriss pour ses fixtures. **Risque :** sous-facturation, vente de produit archivé, changement du montant lors d’une reprise. **Tests :** faux prix, inconnu/archivé, Catalog indisponible, prix/devise changés après checkpoint, même clé et même montant final, prix du produit 1001 cohérent de bout en bout. Sources : [schema Orders][A-order-schema], [repository][A-order-repo], [Catalog][I-catalog], [générateur][D-producer].

### F10 — Liste/détail Orders et Logistics : fonctionnalités attendues encore absentes — P1

- **Preuves / comportement :** A, `orders/routers/urls.py:4–5` ne définit aucune vue de liste ; GET collection arrive dans `create_order` et renvoie 405. Son détail n’expose que `OrderResponse` (`schemas/order.py:25–34`), sans lignes. I, `frontend/src/main.jsx:8–14,49–58` contient des écrans réservés Orders/Logistics/Overview. La doc I lignes 38–45 énumère des champs à contractualiser, pas un format frontend déjà observé. Le GW transmet la collection et filtre `Allow` hors de ses en-têtes de réponse (`app.py:40`).
- **Correction minimale :** faire afficher d’abord le résumé existant, puis convenir d’ajouts compatibles pour liste paginée et lignes détaillées, avec permissions. Pour Logistics, consommer les tableaux existants d’Inventory et ajouter une recherche multi-produits seulement si le besoin est validé. Préserver les routes existantes ; propager `Allow` lors d’un 405.
- **Responsables :** Ameni pour nouvelles lectures, Ikram pour UI/proxy. **Risque :** fuite client, requête non bornée, rupture d’un client attendant un tableau. **Tests :** liste vide, pagination stable/tri/filtres, détail mono-produit et champs optionnels, profils, stock absent vs nul, headers d’erreur. Sources : [routes][A-order-urls], [réponse][A-order-schema], [UI][I-ui], [doc][I-doc].

### F11 — Modèle d’identifiants et champs Catalog trop larges/incomplets pour les consommateurs — P1

- **Preuves / comportement :** I, `schema.py:20–23` et frontend `product-input.js` admettent un ID int64 encodé en chaîne. A exige un int32 positif et D limite le paramètre de recommandations à 2 147 483 647. I, `ProductInput/document:57–91` permet un prix zéro ; A exige un prix unitaire positif. SDL I lignes 12–29 n’expose ni devise, SKU ni images, pourtant présents dans le seed A.
- **Correction minimale :** pour les produits applicatifs partagés, retenir l’entier positif int32 confirmé par Ameni, tout en pouvant le sérialiser en chaîne GraphQL. Rejeter hors borne à la création Catalog et convertir explicitement à la frontière REST. Les IDs Olist restent des identifiants source avec correspondance séparée. Définir la politique produit gratuit ; tant que checkout strict, empêcher une offre commandable à zéro. Exposer devise/SKU/images par ajouts compatibles, sans inventer des photos ni mélanger BRL et EUR.
- **Responsables :** Ikram + Ameni ; Idriss pour correspondance Olist/AquaSave. **Risque :** fiches créées mais impossibles à stocker/acheter/recommander ; mauvais prix affiché en EUR. **Tests :** 1, 2 147 483 647, valeur supérieure, chaîne décimale invalide, prix zéro, EUR/BRL, images vides puis réelles et conservation au rejeu. Sources : [Catalog][I-catalog], [SDL][I-sdl], [Orders][A-order-schema], [route Data][D-reco-router].

### F12 — Création/archivage produit non raccordés au stock — P1

- **Preuves / comportement :** I, `schema.py:135–163` insère/actualise/archive MongoDB seulement. A sait déjà créer un entrepôt et un stock avec contrôle de capacité, doublon 409 et réservations initiales à zéro. Le seed A traite les deux systèmes séparément et reprend les absents ; il ne constitue pas un workflow de création Catalog.
- **Correction minimale :** conserver cette séparation de stockage et choisir un appel de provisionnement avec reprise durable, ou un événement consommé de façon idempotente. Réutiliser POST `/v1/inventory` ; en cas de doublon vérifier le couple existant, sans réinitialiser quantité/réservations. Prévoir un état « stock à provisionner » et une permission technique distincte. L’archivage ne supprime ni historique ni réservations en cours.
- **Responsables :** Ikram pour Catalog/UX, Ameni pour interface Inventory ; Idriss si transport événementiel retenu. **Risque :** produit visible sans stock, surstock au rejeu, perte de réservations. **Tests :** création, double envoi, panne entre Mongo et Inventory, reprise après capacité dépassée, stock déjà ajusté, archivage pendant une commande. Sources : [Catalog][I-catalog], [Inventory][A-inv-service], [seed][A-seed-script].

### F13 — Réponse et accès aux recommandations incompatibles avec React — P1

- **Preuves / comportement :** D, `schemas/recommendations.py:8–25` et service lignes 26–34 renvoient des objets classés avec IDs entiers ; I, `frontend/src/recommendations-api.js:5–15` exige `product_ids` de chaînes. Le parseur réel rejette une enveloppe D synthétique. Le fetch I lignes 26–28 n’envoie pas de JWT. Ni `/v1/recommendations` ni `/v1/dashboard/*` n’est routé par le GW ; le proxy Vite optionnel direct vers Data n’ajoute pas d’authentification.
- **Correction minimale :** conserver l’API riche de D et adapter le client React pour extraire `recommendations[].product_id` dans l’ordre, convertir en chaînes et vérifier les fiches actives via Catalog. Ajouter les routes Data/scopes au GW et le token au client après F04. Garder des messages distincts pour liste vide, données non calculées 503 et accès refusé.
- **Responsables :** Ikram, revue Idriss. **Risque :** classement réordonné, produits archivés affichés, métadonnées de fraîcheur perdues. **Tests :** vraie réponse Data → UI, contexte produit/général, rangs/doublons/limites, archive entre calcul et affichage, 401/403/503/timeout, aucune requête Catalog inutile si liste vide. Sources : [client I][I-reco-client], [service D][D-reco-service], [schema D][D-reco-schema], [Vite][I-vite].

### F14 — Tables de recommandation AquaSave non produites par les jobs présents — P1

- **Preuves / comportement :** D, `core/config.py:5–8` attend `aquasave_recommendations`, `aquasave_products`, `aquasave_catalog`, en précisant que le job E6 reste attendu. Les jobs `features_olist.py:11–13` et `reco_olist.py:14–16` produisent `olist_products`, `olist_copurchase`, `olist_recommendations`, `olist_evaluation`. Le repository Data filtre `status`, non `active`. Les tests API construisent des tables locales artificielles ; ils ne démontrent pas un producteur AquaSave connecté.
- **Correction minimale :** Idriss doit produire les snapshots AquaSave à partir des événements métier et du catalogue canonique, ou annoncer explicitement une démonstration Olist séparée. Ne pas changer simplement les chemins de tables Olist en AquaSave : IDs, unités et schémas ne sont pas équivalents. Tant que les tables manquent, conserver le 503 explicite.
- **Responsables :** Idriss, avec Ikram/Ameni pour sources et statuts. **Risque :** recommandations d’autres produits, aucun résultat malgré des API démarrées, confusion entre preuves Olist et ventes AquaSave. **Tests :** bootstrap sur 24 références, même instantané features/reco, statut archivé actuel, mise à jour incrémentale, table absente vs classement calculé vide et fraîcheur. Sources : [config D][D-config], [features][D-features], [reco Olist][D-reco-olist], [repository][D-lake].

### F15 — Aucun événement métier publié, sémantique du chiffre d’affaires à définir — P1

- **Preuves / comportement :** A, services Orders/Payments/Inventory ne contiennent ni producteur Kafka ni outbox ; les transitions durables restent locales. D, `events.py:8–24,35–44` définit une enveloppe/version/topics ; le producteur de démonstration crée des commandes synthétiques. `stream_orders.py:67–79` ne compte que `order_created` et nomme leur somme `revenue_cents`. Un futur `order_confirmed` seul serait ignoré ; compter `created` inclurait des commandes ensuite refusées. D `config.py:10–11` suppose EUR car l’événement ne porte pas la devise. Le KPI de rupture est volontairement `null`, pas connecté à Inventory.
- **Correction minimale :** figer événements et unités avec les propriétaires avant publication ; distinguer volume de commandes créées et revenu des commandes payées/confirmées. Ajouter progressivement une outbox transactionnelle et un relay après validation du plan, avec `event_id` persistant réutilisé au rejeu, devise explicite et référence de commande/produit cohérente. Garder les transactions métier et ne pas publier avant commit. Prévoir contrat de stock/KPI et synchronisation Catalog ; aucune écriture directe interschémas.
- **Responsables :** Ameni pour producteurs métier/outbox ; Idriss pour schémas/consommateurs/KPI ; Ikram pour Catalog/web. **Risque :** double comptage, événement perdu après commit, fausse recette EUR, divulgation de données client. **Tests :** crash entre commit/publication/checkpoint, doublons, ordre inversé, paiement refusé, retard dépassant watermark, reprise Kafka/Spark/Delta, même revenu que les ventes de référence ; exclure BRL ou agréger séparément. Les garanties Delta `txnAppId/txnVersion` et déduplication sous watermark de D ne prouvent pas un exactly-once métier global. Sources : [Saga][A-saga], [événements][D-events], [stream][D-stream], [summary][D-summary].

### F16 — Délai Gateway trop court pour certains parcours et compensation à préserver — P1

- **Preuves / comportement :** I, `app.py:77–79` limite l’appel Orders à 5 s. A, `orders/clients/http.py:38–55` permet deux essais par étape avec timeouts de 3 s, plus bulkhead/circuit breaker ; la Saga enchaîne réservation, paiement et finalisation. A, `checkout.py:28–68` garde les checkpoints et retourne une erreur rejouable ; un résultat de paiement inconnu ne provoque pas de libération automatique. Le timeout GW peut survenir pendant que la Saga poursuit son travail ; ce risque découle du budget de délais, sans essai de charge réel ici.
- **Correction minimale :** fixer un budget de bout en bout compatible, éventuellement configurable par route ; faire conserver la clé et le corps initial par le frontend et reprendre la même demande après 503/504. GET est une lecture, pas un moteur de reprise. Un passage asynchrone 202 serait une évolution de contrat séparée, pas une correction implicite. Ne pas supprimer verrous, retries bornés, checkpoints ni index d’unicité.
- **Responsables :** Ikram pour GW/UI, Ameni pour contrat/reprise. **Risque :** double commande si nouvelle clé, libération après débit réussi, réservation bloquée sans opérateur de reprise. **Tests :** délai >5 s, réponse perdue après paiement, panne confirm/release puis rejeu, processus Orders arrêté, paiement réussi unique et stock cohérent. Absence d’expiration automatique, de worker de reprise et de remboursement après confirmation : limites réelles à documenter, pas des compensations à inventer pendant le merge. Sources : [GW][I-gw], [client][A-order-http], [Saga][A-saga], [unicité paiement][A-currency].

### F17 — Supervision partielle et traces interrompues aux frontières métier — P1

- **Preuves / comportement :** A ne monte pas health/metrics ni instrumentation distribuée. I, `services/gateway/app.py:120–122,148–149` retourne un health/readiness constant sans vérifier les amonts ; `observability.py:13–14,49–78` limite résumé et jobs à Catalog/Gateway. `observability/prometheus/prometheus.yml:8–14` ne scrape que ces deux services. D expose des familles `market_http_requests_total`, `market_http_request_duration_seconds`, `market_kpi_age_seconds` (`core/metrics.py:5–7`) et une configuration scrape Data séparée. I utilise des familles `aquasave_*` avec `status_class`. I propage tracecontext vers ses amonts ; A ne l’extrait/poursuit pas et son client HTTP n’injecte pas traceparent.
- **Correction minimale :** liveness et readiness distinctes, probes des dépendances obligatoires et endpoints protégés par réseau de supervision. Instrumenter A selon chaque framework sans changer ses transactions ; adapter les requêtes/règles avec correspondance explicite des labels plutôt que renommer aveuglément les métriques Data. Réunir les cibles sur un réseau joignable, étendre résumé/dashboard/alertes et propager W3C tracecontext jusqu’aux clients métier.
- **Responsables :** Ameni pour instrumentation de ses services, Idriss pour Data, Ikram pour agrégation. **Risque :** faux « tout vert », labels à forte cardinalité, métriques 4xx/5xx mal agrégées. **Tests :** panne DB/amont, readiness 503/rétablissement, scrape/alerte réels, latences et compteurs concordants, trace unique checkout → Inventory/Payments sans secrets ni IDs individuels dans les labels. Sources : [telemetry I][I-telemetry], [résumé I][I-observe], [scrape I][I-prom], [metrics D][D-metrics], [scrape D][D-prom], [client A][A-order-http].

### F18 — Contrats partagés et réponses d’erreur non publiés de façon cohérente — P1

- **Preuves / comportement :** I, doc lignes 28–34/47–53 cite des OpenAPI absents et un ancien SQL BIGINT ; A possède déjà PUT et int32, contrairement à cette description. Inventory renvoie des erreurs 400 pour types/corps invalides ; Orders/Payments utilisent 422 et `application/problem+json`. Le Gateway produit ses propres `{detail:...}` pour 401/403/404/429/502/504 et transmet autrement les corps de l’amont. Ses tests `tests/test_gateway.py:20–41,101–121` utilisent un mock 200 générique : ils valident le routage local, pas le contrat réel.
- **Correction minimale :** garder les contrats locaux comme sources de vérité et publier un index partagé avec des liens corrects ou des exports générés contrôlés. Documenter les différences d’erreur et créer un parseur frontend tolérant aux formats explicitement supportés ; ne pas changer tous les 422 en 400 pour satisfaire une ancienne table. Ajouter une vérification automatique des routes/DTO contre les producteurs et quelques tests avec vraies API.
- **Responsables :** chacun pour son contrat ; Ikram pour index/client/GW. **Risque :** documentation encore divergente, duplications manuelles, tests verts sur des mocks faux. **Tests :** liens présents, OpenAPI/SDL générés conformes, bornes int32, clés requises, champs inconnus, 201 refus métier vs paiement accepté, contenu/headers d’erreur préservés. Sources : [doc][I-doc], [tests GW][I-tests-gw], [OpenAPI Inventory][A-inv-api], [Payments router][A-pay-router], [Orders OpenAPI][A-order-router].

## 6. Répartition et ordre de correction proposés

| Lot | Responsable principal | Corrections / dépendances | Résultat revu avant intégration |
|---|---|---|---|
| C1 — Contrats de transport | Ikram, revue Ameni | F01–F03, F18 ; mapping des ports F08 | Vrais IDs/routes Inventory/Payments exposés ; PUT et confirm couverts ; aucune réécriture des services A |
| C2 — Données de référence | Ikram + Ameni | F06, F07, F11, puis F09/F12 | Schéma SQL canonique, 24 produits lisibles, IDs/prix/statuts/devise cohérents ; migrations de données séparées et validées |
| C3 — Sécurité | Ikram + Idriss + Ameni | F04/F05, permissions des nouveaux chemins | JWT accepté par les bons services et refusé hors rôle ; accès direct sécurisé ; token technique opérationnel |
| C4 — Parcours navigateur | Ikram + Ameni | F10/F13/F16 après C1–C3 | UI Orders/Logistics/Overview réellement connectée, reprise avec même clé, recommandations D consommées |
| C5 — Événements et Data | Idriss + Ameni, Ikram pour Catalog/web | F14/F15 après contrat des données | Publication durable et KPI/reco AquaSave reproductibles ; Olist séparé |
| C6 — Exploitation | Chaque propriétaire, coordination Ikram | F08/F17 et non-régression de tous les lots | Environnement dédié, probes, scrape/traces/alertes, reprise et preuve de restauration |

Les ajustements du Gateway vers les contrats déjà testés sont prioritaires. Le provisionnement Catalog, l’auth métier, les nouvelles lectures et l’outbox sont des évolutions à approuver explicitement. Les réservations, locks, CAS du PUT, devise et index de paiement, checkpoints Saga et tests d’A constituent le socle à préserver.

Les environnements Python doivent rester **séparés par service**. A Payments épingle FastAPI 0.165.1/Pydantic 2.14.4, I FastAPI 0.162.5 et D FastAPI 0.115.12/Pydantic 2.11.7 ; Orders utilise Django 6.1.4 et `httpx2`, I `httpx`. Un unique `pip install -r` agrégé n’est pas une intégration compatible. Les dépendances transitives d’I ont émis un avertissement Starlette sur son TestClient `httpx` durant l’audit ; aucun échec associé observé. Prévoir le verrouillage/renouvellement propre à I, sans changer les dépendances d’A par fusion automatique.

## 7. Stratégie d’intégration des branches — à exécuter après validation seulement

1. Refaire état/fetch et enregistrer les nouveaux SHA ; si un sommet a avancé, réexaminer les fichiers concernés avant de réutiliser cette conclusion. Sauvegarder les changements locaux éventuels sans les perdre. L’audit porte sur les trois SHA figés ci-dessus.
2. Créer une branche d’intégration distincte issue d’A, après accord, afin de conserver le schéma et les trois API validées. Effectuer les corrections chez leurs propriétaires avec revues ciblées ; aucune correction directe des worktrees audités.
3. Intégrer d’abord le travail d’I corrigé, puis celui de D corrigé, par PR/merges revus. Ne pas remplacer A par un checkout d’une branche sœur et ne pas copier ses services dans les dossiers vides de `chore/structure-depot`.
4. Résoudre explicitement les chemins modifiés depuis la base commune : A/I partagent `.gitignore`, `README.md`, `docker-compose.yml` ; A/D partagent `.gitignore`, `docker-compose.yml` ; I/D partagent `.env.example`, `.gitignore`, `databases/postgres/001_init.sql`, `docker-compose.yml`, `docs/architecture/microservices.mmd`. Ce sont des zones de divergence identifiées, pas un résultat de tentative de merge. La nature exacte des conflits Git n’a pas été simulée.
5. Pour Compose, construire une configuration combinée et des volumes dédiés ; pour SQL, garder la référence A et marquer le vieux `001` hors initialisation active ; pour `.gitignore`, conserver secrets, CSV, sauvegardes, targets, caches/envs Python et ajouter les sorties frontend. Ne pas copier un `.env` d’un worktree. Les exemples de configuration se fusionnent par noms documentés, sans secrets.
6. Conserver toutes les suites, avec environnements de lancement distincts : `tests/` A et I contient des fichiers différents mais exige des dépendances différentes ; ne pas supprimer des tests pour rendre un `discover` global vert. Étendre CI et contrats après chaque lot.
7. Exécuter la recette entière sur des données de test dédiées, examiner le diff final et les preuves, puis demander l’autorisation du merge final. La mise à jour de `main`, les migrations sur données existantes et tout déploiement restent des actions séparées.

## 8. Vérifications exécutées et plan de tests

### Résultats effectivement obtenus pendant cet audit

| Vérification | Résultat du 12/12/2026 | Portée / limite |
|---|---|---|
| Fetch, branches, historiques, diffs, worktrees | Réussis | Aucun merge de simulation, aucun checkout sur A |
| A : `python -B -m unittest discover -s tests -v` | **17 réussis**, aucun ignoré | Validation/seed et nettoyages simulés ; aucune connexion DB ni import réel |
| I : unittest `tests/` avec dépendances Gateway, worktree isolé | **24 découverts : 18 réussis, 6 ignorés**, aucun échec | Six tests Catalog Mongo nécessitent `CATALOG_TEST_MONGO=1`, volontairement non activé ; Gateway/observability/assistant utilisent des doubles |
| I : `npm.cmd test` | **9 réussis** | Tests des clients frontend ; ne prouve pas une connexion à D |
| I : `npm.cmd ci --ignore-scripts --no-audit --no-fund`, puis `npm.cmd run build` | Compilation réussie, **31 modules** | Dépendances/dist uniquement temporaires ; premier essai esbuild bloqué par accès sandbox, puis build réussi avec droits adaptés |
| D : pytest `data/tests/test_events.py`, config `data/pytest.ini`, cache désactivé | **26 réussis** | Validateur d’événements seulement ; pas Spark/Kafka/Delta, pas la suite API D |
| Sondes intercontrats : TestClient réel GW + transport mock, token synthétique | Écarts F01–F03/F13 confirmés | 11 requêtes : détail ci-dessous ; aucun amont métier réellement appelé |
| Mapping réel Catalog avec premier document seed A | `KeyError('active')` | Défaut de schéma confirmé en mémoire, sans Mongo |
| Validateur JWT réel D avec JWT I, puis variante ajoutant `roles` | 401 / 401 | PyJWT 2.10.1, clé d’audit synthétique ; manque `roles`, puis audience invalide |
| Parseur React réel face à enveloppe de recommandations D synthétique | Erreur « réponse de recommandations invalide » | Rejet d’enveloppe confirmé, pas un appel API réel |
| Analyse syntaxique Python I/D sans bytecode | 20 fichiers I, 74 D : syntaxe valide | Pas une validation d’exécution/imports ou de dépendances Data |
| Docker pour recettes isolées | **Indisponible : moteur Docker Desktop Linux non démarré** | Aucune image/conteneur de test lancé ; aucune action sur les volumes de développement |

Sondes GW exécutées avec le rôle autorisé : GET payment entier → 404/non transmis ; GET payment forme UUID → 200 du mock/transmis ; GET inventory query → 404/non transmis ; GET inventory chemin → 200 du mock/transmis ; PUT inventory → 405 ; POST confirm → 404 ; POST inventory → 404 ; POST warehouses → 404 ; GET dashboard summary → 404 ; GET recommendations → 404 ; GET collection orders → 200 du mock/transmis. Le dernier cas confirme seulement que GW transmet un GET qu’A refuse en 405 ; les contrôleurs A fournissent cette preuve statique.

Les validations historiques du README A (105 Inventory, 64 Payments, 47 Orders) **n’ont pas été rejouées ici**. Les tests de ces services utilisent PostgreSQL temporaire, et ceux d’Orders démarrent les vrais Inventory/Payments ; le moteur Docker absent bloque leur recette actuelle. La suite API D prévoit des tables Delta locales mais son environnement épinglé (Docker Python 3.12) n’a pas été reconstitué ; le poste ne fournit que Python 3.14.3. Les nombres de tests historiques ne valent pas une preuve du futur assemblage.

### Recette d’intégration et de non-régression à réaliser

| Groupe | Cas à exécuter sur environnement jetable | Critère d’acceptation |
|---|---|---|
| T01 — Socle PostgreSQL | Reconstruire vide 00/03/05/06/07 ; PG-T06 ; PK/FK/contraintes/partitions ; utilisateurs techniques et refus interschémas | Toutes protections conservées, aucune requête vers la base de développement |
| T02 — Suites A | Inventory `mvnw.cmd -B -ntp verify` ; Payments/Orders selon leurs guides, environnements séparés, PostgreSQL temporaire | Suites historiques au complet, aucun test affaibli/ignoré ; tests ajoutés selon corrections |
| T03 — Routes/contrats | Chaque ligne de la matrice via GW puis comparaison directe ; ID valides/invalides, champs inconnus, erreurs, clés, headers | Réponse et types conformes ; pas de routes annoncées sans producteur |
| T04 — Stock concurrent | Réservations concurrentes > disponible ; clé identique ; ajustement/création/confirmation concurrents, capacité multi-produits | Pas de stock négatif/survente ; un effet par clé ; réservations couvertes et capacité respectée |
| T05 — Paiements | 20 000/20 001 centimes, clé rejouée/changée, deux clés pour même commande, crash/rollback | Un seul paiement EUR accepté ; refus persisté ; historique BRL préservé |
| T06 — Saga via intégration | Succès, refus/libération, stock absent, timeouts/502/503/504, perte de checkpoint/réponse, reprise après redémarrage | Même commande/réservation/paiement, état terminal cohérent, résultat inconnu jamais compensé arbitrairement |
| T07 — Auth | Toutes routes nouvelles et anciennes, direct/GW, humains/technique/Data, signature/algorithme/issuer/aud/expiry, 401/403/429 | Matrice approuvée, pas de contournement par port amont, pas de secret dans logs |
| T08 — Catalog/prix/photos | Vrais 24 documents dans Mongo de test ; mutations/archive, ID bornés, prix altéré, import/reprise, images vides puis présentes | Tous les liens int32 et prix EUR cohérents ; aucune perte de provenance/photo/stock |
| T09 — UI réelle | Lire/créer/reprendre une commande, écran Logistics, erreurs métier, session expirée, liste/pagination décidées | Vérification via navigateur et réseau réel ; aucun écran réservé annoncé terminé |
| T10 — Data/reco | Tables AquaSave réellement produites, vrais JWT, réponse D → React ; archive après calcul, inconnu/vide/503/fraîcheur ; suites API/Delta et Spark D | Même produit et même classement d’un bout à l’autre ; données Olist séparées |
| T11 — Événements/KPI | Vente connue + refus connu ; publication/rejeu/crash/retard ; reprise checkpoints, stock et devise | Recette égale aux ventes retenues par la règle métier, doublons maîtrisés, source/fraîcheur visibles |
| T12 — Exploitation | Scrape/règles Prometheus, pannes puis rétablissement, lag Kafka et micro-lots, trace de checkout, charge simultanée | SLO chiffrés définis avant essai ; latences p95/p99, erreurs, absence survente/double paiement mesurées |
| T13 — Reprise/restauration | Backup/restore PostgreSQL et Mongo dans instances dédiées ; permissions MinIO autorisées/interdites par identité/zone ; relance après restauration | Données et droits vérifiés, procédures sûres ; aucune restauration sur développement |

Les politiques Data existent déjà : par exemple `data/minio/policies/lake-api.json:1–25` limite l’identité API à la lecture/listing de `consumption`. Leur application effective, les refus sur raw/écriture et la portée de listing restent à vérifier en environnement réel ; ne pas annoncer un défaut d’accès confirmé sans cet essai. La sauvegarde Mongo d’I ne couvre pas PostgreSQL ni la restauration coordonnée d’un checkout.

Conserver une preuve concise par recette (SHA exacts, commandes, nombre de tests réussis/ignorés, résultats métier et mesures), sans logs dupliqués ni secrets. Les sondes ponctuelles de cet audit ont été exécutées en mémoire ; aucun fichier de test ou journal supplémentaire n’a été ajouté au dépôt.

## 9. Conditions nécessaires pour autoriser le merge

- [ ] L’équipe valide ce diagnostic, les propriétaires et le périmètre livré ; les fonctionnalités différées sont explicites, notamment UI, événements et recommandations AquaSave.
- [ ] F01–F08 sont résolus et vérifiés ; F09 l’est avant d’annoncer un checkout intégré à Catalog. Aucun composant ne pointe par défaut vers un mauvais service/base.
- [ ] Les contrats réels sont publiés avec IDs int32 applicatifs, UUID réservations, prix/devise/statuts et erreurs ; les liens OpenAPI cassés et les descriptions obsolètes sont corrigés.
- [ ] Les jeux AquaSave/Olist restent séparés et la lecture des 24 références depuis Catalog réel est démontrée ; pas d’écrasement des données ni des photos.
- [ ] Les parcours accepté/refusé et la reprise après paiement sont validés avec vraies API via l’architecture sécurisée retenue ; PUT et protections concurrentes inchangés.
- [ ] Les suites A/I/D pertinentes passent sur l’assemblage final, sans test de base/contrat ignoré présenté comme réussi ; CI par service et tests interservices actifs.
- [ ] L’UI réellement livrée consomme les réponses réelles ; la Data ne promet ni recommandations ni revenu réel sur la seule base de fixtures/générateurs.
- [ ] Readiness, métriques et traces couvrent le périmètre annoncé ; charge, reprise et restauration fournissent des preuves si elles entrent dans le merge de livraison.
- [ ] Le diff final préserve les fichiers d’Ameni, secrets, droits SQL, transactions, locks, idempotence, contraintes et données existantes ; les changements des autres membres ont leur revue.
- [ ] Les nouveaux SHA et les risques restants sont validés par Ameni et les propriétaires. **Autorisation explicite avant modification des implémentations et avant merge final.**

## Références de code figées

Les liens suivants pointent vers les commits audités. Les lignes détaillées sont indiquées dans chaque constat ; la première ligne utile est ancrée dans le lien.

[A-inv-controller]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/inventory/src/main/java/fr/aquasave/inventory/controller/InventoryController.java#L30
[A-inv-api]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/inventory/openapi.yaml#L50
[A-stock-dto]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/inventory/src/main/java/fr/aquasave/inventory/dto/StockResponse.java#L5
[A-inv-service]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/inventory/src/main/java/fr/aquasave/inventory/service/InventoryService.java#L36
[A-res-controller]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/inventory/src/main/java/fr/aquasave/inventory/controller/ReservationController.java#L37
[A-pay-router]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/payments/payments/routers/payment.py#L17
[A-pay-schema]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/payments/payments/schemas/payment.py#L19
[A-order-schema]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/orders/orders/schemas/order.py#L9
[A-order-router]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/orders/orders/routers/order.py#L55
[A-order-urls]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/orders/orders/routers/urls.py#L4
[A-order-repo]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/orders/orders/repositories/order.py#L7
[A-order-http]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/orders/orders/clients/http.py#L36
[A-order-config]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/orders/orders/config.py#L26
[A-saga]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/services/orders/orders/services/checkout.py#L28
[A-roles]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/database/postgres/03_create_roles.sql#L37
[A-snapshot]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/database/postgres/00_schema_snapshot.sql#L1
[A-partition]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/database/postgres/05_partitioning.sql#L1
[A-currency]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/database/postgres/06_payments_currency.sql#L8
[A-checkout-sql]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/database/postgres/07_orders_checkout.sql#L1
[A-compose]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/docker-compose.yml#L2
[A-seed]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/data/seed/aquasave_catalog.json#L5
[A-seed-script]: https://github.com/IKRAMELHADI/Ecomapp/blob/44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8/scripts/seed/seed_catalog.py#L1
[I-doc]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/docs/integration-equipe.md#L1
[I-gw]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/services/gateway/app.py#L23
[I-security]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/services/security.py#L17
[I-catalog]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/services/catalog/schema.py#L20
[I-storage]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/services/catalog/storage.py#L7
[I-sdl]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/contracts/graphql/catalog.graphql#L12
[I-compose]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/docker-compose.yml#L2
[I-sql]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/databases/postgres/001_init.sql#L4
[I-ui]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/frontend/src/main.jsx#L8
[I-reco-client]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/frontend/src/recommendations-api.js#L5
[I-vite]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/frontend/vite.config.js#L4
[I-telemetry]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/services/telemetry.py#L27
[I-observe]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/services/gateway/observability.py#L13
[I-prom]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/observability/prometheus/prometheus.yml#L8
[I-tests-gw]: https://github.com/IKRAMELHADI/Ecomapp/blob/b738d33f4f7abde0ee1e2840dafe01cf46b2c016/tests/test_gateway.py#L20
[D-auth]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/api/app/security/auth.py#L19
[D-openapi]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/api/openapi.yaml#L1
[D-compose]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/docker-compose.yml#L342
[D-reco-router]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/api/app/routers/recommendations.py#L10
[D-reco-schema]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/api/app/schemas/recommendations.py#L8
[D-reco-service]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/api/app/services/recommendations.py#L8
[D-config]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/api/app/core/config.py#L3
[D-lake]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/api/app/repositories/lake.py#L60
[D-features]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/features_olist.py#L11
[D-reco-olist]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/reco_olist.py#L14
[D-producer]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/produce_orders.py#L13
[D-events]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/events.py#L8
[D-stream]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/stream_orders.py#L55
[D-summary]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/api/app/services/summary.py#L9
[D-metrics]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/api/app/core/metrics.py#L5
[D-prom]: https://github.com/IKRAMELHADI/Ecomapp/blob/7eb6cb892fd20449a19844667da447ba67b2ab3f/data/prometheus/prometheus.yml#L12
