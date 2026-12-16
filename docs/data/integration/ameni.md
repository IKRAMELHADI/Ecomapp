# Plateforme data et partie d'Ameni : ce qui est fait, ce dont j'ai besoin

## En bref

- **Mis à jour le 16/12 au soir**, après tes commits `8898bbf` et `9a932f5`, puis `e2c8e71` et `1dd0de0` : jeton commun, supervision, Olist dans PostgreSQL, et ta recette finale sur mon commit `3d4ba96`.
- **Le jeton commun marche entre nos deux parties.** On a pris tous les trois le format de l'énoncé : `roles` en liste, ses cinq rôles plus `customer`, une seule clé `AQUASAVE_JWT_SECRET`, et `service_account` pour les comptes techniques, avec des droits selon le `sub`. Ta recette finale le vérifie : ton Inventory accepte mon compte technique (`sub: dashboard`, `roles: ["service_account"]`), limité à `GET /v1/inventory`, et l'adaptateur a disparu de la pile. Comme tu l'as relevé, mon API n'exigeait pas `iat` sur les jetons entrants : c'est corrigé le même soir (`66b032e`), un jeton sans date d'émission y reçoit 401, comme chez toi.
- **Nouveau le 16/12 : ton catalogue est dans le lake.** `load-catalog` dépose `data/seed/aquasave_catalog.json` tel quel en zone raw, `stage-catalog` le contrôle (24 produits retenus, aucun en quarantaine), et les ventes se rangent par jour et catégorie dans `consumption/sales_daily_category`, par `product_id`. Si tu modifies ce fichier, relance ces deux jobs ou préviens-moi. Un produit commandé qui n'y figure pas est rangé en catégorie `unknown`, compté et jamais écarté. Tes lignes à un seul produit par commande suffisent pour ce KPI.
- **Ce qui est fait.** Le format des événements Kafka et la façon de les publier ; le staging Olist propre, avec son rapport de qualité, pour ton chargement PostgreSQL ; la route des recommandations, déjà écrite côté data.
- **Ce qui est réglé depuis le 16/12.** Tes trois services publient tous leurs événements au format du 1.1, et ta recette a fait passer une chaîne complète sur le compose data : deux ventes et 7 500 centimes dans `/v1/dashboard/summary`, 21 messages retrouvés un pour un dans le lake, aucun en quarantaine, et une alerte de rupture proche servie par l'API. C'était mon premier blocage, il est levé. Ta seconde recette (`8898bbf`), tout en conteneurs, ajoute le taux de rupture (50 %), le contrôle du jeton dans tes trois services, `/health`, `/ready` et `/metrics`, et Olist chargé dans PostgreSQL depuis mon staging : 451 464 lignes, aucune de plus au rejeu, et les mêmes écarts que mon rapport de qualité. Ta recette finale (`1dd0de0`) retrouve tes 23 messages publiés un pour un dans Kafka, en raw et en staging, Kafka arrêté puis relancé compris, et mon API y donne 2 ventes, 7 500 centimes, un produit en rupture sur deux, une alerte de rupture proche et l'entrepôt 1 à 0,4 % dans `/v1/dashboard/warehouses`. Ton script de recette signe maintenant pour mon API un jeton complet (`iss`, `aud`, `iat`, `roles`) avec `AQUASAVE_JWT_SECRET`.
- **Ce qui me manque encore :**
  1. ta réponse sur les règles de qualité Olist du 2.4. Ton chargement les applique de fait, mais le bilan de notre case commune (C2.3) a besoin de ton accord écrit ;
  2. la politique du compte MinIO `olist-read`, si on le garde : il n'existe que dans ta recette, et je l'ajoute à `minio-init` dès que tu me l'envoies (1.2).
- **Des écarts avec l'énoncé** restent sur la lecture de ses commandes par un client, la commande à plusieurs produits, les statuts de commande et le compose unique (section 3). Le jeton et les rôles sont réglés dans tes trois services ; l'observabilité aussi, sauf les traces. Je les signale parce que le jury vérifie ces points.
- **Un ordre en 5 étapes, avec une seule validation commune à la fin** (section 4).

---

## 1. Ce qui est fait

### 1.1 Le format des événements Kafka

Tes trois services suivent ce format depuis `dbd3a3a`. Il reste à le passer dans `contracts/` : pour l'instant, il n'est écrit que dans `data/events.py`, avec ses tests dans `data/tests/test_events.py`.

**L'enveloppe commune**, identique pour tous les événements :

| Champ | Type | Règle |
|---|---|---|
| `event_id` | UUID (forme canonique) | Unique par événement. **Généré une seule fois et gardé** : si tu republies le même événement, il garde son `event_id`. |
| `event_type` | texte | Une valeur de la liste ci-dessous |
| `schema_version` | entier | `1` |
| `event_time` | horodatage ISO 8601 en UTC | Moment où le fait a eu lieu, par exemple `2026-12-12T09:41:02.123Z` |
| `aggregate_id` | texte | L'identifiant de l'objet concerné (commande, paiement, entrepôt…). C'est aussi la **clé du message Kafka**, pour garder l'ordre d'une même commande. |
| `correlation_id` | UUID | Le même pour tous les événements d'une commande : création, réservation, paiement, confirmation. On suit ainsi la Saga de bout en bout. |
| `payload` | objet | Le contenu métier. Tout champ en `_cents` est un entier positif. |

**Les topics**, déjà créés par `kafka-init` avec 3 partitions :

| Topic | Événements | Publié par |
|---|---|---|
| `orders.events` | `order_created`, `order_confirmed`, `order_failed` | Orders |
| `payments.events` | `payment_succeeded`, `payment_failed` | Payments |
| `inventory.events` | `stock_reserved`, `stock_released`, `stock_confirmed`, `stock_adjusted` (et `stock_low`, calculé par Spark et publié par personne) | Inventory |
| `logistics.events` | `warehouse_stock_updated`, `delivery_updated` | Inventory (ou plus tard un service de livraison) |
| `catalog.events` | `product_created`, `product_updated` | Catalog (Ikram), facultatif |
| `web.events` | `product_clicked`, `cart_updated`, `checkout_started` | Interface, facultatif |

**Les contenus dont j'ai besoin.** Ce sont des propositions, à ajuster ensemble :

```json
{"event_id": "0b6f1c9e-5a4e-4a8b-9c1e-1f2d3c4b5a69", "event_type": "order_created", "schema_version": 1,
 "event_time": "2026-12-12T09:41:02.123Z", "aggregate_id": "50042",
 "correlation_id": "7d3e2a10-8f4b-4c6d-a1e2-3b4c5d6e7f80",
 "payload": {"order_id": 50042, "customer_id": 17, "currency": "EUR", "total_cents": 1580,
             "items": [{"product_id": 1001, "warehouse_id": 1, "quantity": 2, "unit_price_cents": 790}]}}
```

| Événement | Contenu (`payload`) | Ce que j'en fais |
|---|---|---|
| `order_created` | `order_id`, `customer_id`, `currency`, `total_cents`, `items[]` (`product_id`, `warehouse_id`, `quantity`, `unit_price_cents`) | Alerte de pic de commandes ; produits de la commande pour les co-achats des recommandations |
| `order_confirmed`, `order_failed` | `order_id`, `status`, `total_cents`, `currency`, et `reason` pour un échec | **Commandes, chiffre d'affaires et panier moyen d'Overview** : seules les `order_confirmed` comptent (décision du 12/12, demande d'Ikram), une fois par `order_id`. `order_failed` n'entre pas dans le KPI. |
| `payment_succeeded`, `payment_failed` | `payment_id`, `order_id`, `amount_cents`, `currency`, et `reason` pour un refus | Alertes « échec de paiement » et « pic de refus » d'Overview (faites le 13/12, sur ton format tel quel) |
| `stock_reserved`, `stock_released`, `stock_confirmed` (vente), `stock_adjusted` (`PUT`) | `product_id`, `warehouse_id`, `quantity`, `available_quantity` **après** l'opération (physique moins réservé), plus `reservation_id` et `order_id` pour une réservation. Pour `stock_adjusted`, `quantity` est la nouvelle quantité physique. Clé Kafka `produit-entrepôt` | Alerte de rupture proche (faite le 13/12 sur mon producteur de test) |
| `warehouse_stock_updated` | `warehouse_id`, `stock_quantity` (stock physique total de l'entrepôt **après** l'opération, réservé compris), `capacity_units` (entier strictement positif). Un événement par entrepôt, publié à chaque changement du stock physique : création d'une ligne de stock, vente confirmée, `PUT /v1/inventory/{id}`. Une réservation ou une libération ne change rien : la marchandise reste dans l'entrepôt. Clé Kafka `warehouse_id` | Taux de remplissage de l'onglet Logistique (`GET /v1/dashboard/warehouses`) et alerte « saturation proche » au-dessus de 90 % (faits le 13/12 sur mon producteur de test) |

**Ce que publie ton Outbox depuis `dbd3a3a` (16/12).** Les trois écarts du 13/12 sur le stock sont réglés, et les deux sur les entrepôts aussi. Relu dans ton code :

| Point | Avant | Depuis `dbd3a3a` |
|---|---|---|
| `available_quantity` | La quantité de la réservation | Le disponible de la ligne après l'opération (`ReservationService.java:102`) |
| Vente confirmée | Partait en `stock_released` | `stock_confirmed` |
| `PUT /v1/inventory/{id}` | Ne publiait rien | `stock_adjusted`, puis l'état de l'entrepôt (`InventoryService.java:75`) |
| `warehouse_stock_updated` | Par ligne produit, avec des zéros | Un par entrepôt, clé `warehouse_id`, avec `stock_quantity` et `capacity_units`, entrepôt verrouillé (`InventoryRepository.java:87`) |
| Relais | Écartait ce type puis le marquait publié | Le route vers `logistics.events` ; un événement non envoyé reste non publié |
| Heure de l'événement | Début de la transaction | Prise après le verrou (`clock_timestamp()`, migration 12) |
| `correlation_id` | Changeait après une reprise | Enregistré avec la commande (migration 11) |

Trois détails, sans urgence :
- l'état d'entrepôt porte `stock_units` en plus de `stock_quantity`, avec la même valeur. Je lis `stock_quantity` ; l'autre peut rester ;
- la création d'un stock initial (`POST /v1/inventory`) publie l'état de l'entrepôt, mais pas de mouvement pour la ligne. Le disponible d'une ligne neuve n'arrive donc dans Kafka qu'à son premier mouvement ;
- tes lignes de `order_created` portent maintenant `warehouse_id`, comme dans l'exemple ci-dessus.

Fait de mon côté le 16/12 : mes producteurs de test lisent ton `data/seed/aquasave_catalog.json`, que j'ai copié à l'identique sur ma branche, au même chemin. Ils publient tes 24 produits à tes prix, `warehouse_id` dans les lignes et `reason` à `payment_failed` sur un refus, et mes preuves sont rejouées dessus. Trois choses à savoir :
- si tu modifies ce fichier avant la fusion, dis-le-moi : git y verra un conflit, à régler en prenant ta version ;
- à tes prix, 9 % des commandes de mon producteur dépassent 200 €, contre la moitié avant ;
- ton service ne prend qu'un produit par commande, mon producteur garde des paniers de 1 à 3 produits. Sans panier à plusieurs produits, il n'y a pas de co-achat à compter sur AquaSave : les recommandations partent donc de la similarité des fiches (1.3).

Ce qu'il me reste : rejouer mes preuves d'alertes sur tes services eux-mêmes, à la fusion. Ta recette finale a lu `/v1/dashboard/warehouses` sur ton service (entrepôt 1 à 4 unités sur 1 000, soit 0,4 %) ; reste à y voir un entrepôt au-delà de 90 %, avec son alerte.

Aucune donnée personnelle dans les événements : pas d'email, de nom ni d'adresse. Un `customer_id` technique suffit.

**Comment publier**, en Python (Orders, Payments), avec `confluent-kafka` :

```python
producer = Producer({"bootstrap.servers": "kafka:9092", "enable.idempotence": True, "acks": "all"})
producer.produce("orders.events", key=event["aggregate_id"], value=json.dumps(event).encode("utf-8"))
producer.flush()
```

Pour Inventory, en Java, c'est la même configuration avec Spring for Apache Kafka : `enable.idempotence=true` et `acks=all`. Depuis un conteneur du compose, l'adresse est `kafka:9092` ; depuis la machine, `localhost:9094`.

**Ce qui se passe ensuite chez moi.** Chaque message est rangé tel quel dans le lake (zone raw), puis contrôlé :
- un message invalide (champ manquant, `event_id` qui n'est pas un UUID, montant non entier…) part en **quarantaine avec son motif**, sans bloquer les autres ;
- un même `event_id` reçu deux fois n'est **compté qu'une fois**. Republier un événement après une panne est donc sans risque, à condition de garder son `event_id`. C'est ce qui rend un pattern Outbox simple : l'événement est écrit dans ta transaction avec son `event_id`, puis publié, éventuellement plusieurs fois ;
- pour le KPI, une confirmation est en plus comptée **une fois par `order_id`** : même republiée avec un nouvel `event_id`, une commande n'est comptée qu'une fois.

Mon producteur de test (`data/produce_orders.py`) publie déjà ce format : chaque commande est suivie de sa confirmation, ou d'un refus au-dessus de 200 € comme ton service Payments. Tu peux le lire comme exemple.

**Puis les règles métier (zone curated, faite le 13/12).** `data/curate_events.py` recoupe les événements valides de staging : une ligne par commande, par ligne de commande, par paiement, par mouvement de stock et par état d'entrepôt, plus les ventes par jour. Ton format de paiement est repris tel quel, sans conversion. Un événement valide mais contraire à une règle métier part dans une quarantaine à part, avec son motif :
- une issue (`order_confirmed` ou `order_failed`) sans `order_created` ;
- une commande confirmée puis refusée : la commande entière sort, avec tous ses événements ;
- un `total_cents` de l'issue différent de celui de la création, ou une somme des lignes (`quantity × unit_price_cents`) différente du total ;
- un paiement d'une commande inconnue, d'une commande en quarantaine, ou d'un autre montant que la commande ;
- un état d'entrepôt dont le stock dépasse la capacité ;
- un événement de commande sans `order_id`, `total_cents` ou `currency`, ou une création sans ligne (`items` vide). Les trois champs sont donc à mettre aussi dans `order_confirmed` et `order_failed`, comme dans le tableau plus haut.

Le statut de la commande vient de son issue : `order_confirmed` donne `confirmee` ; `order_failed` donne `paiement_refuse` si son `status` vaut `payment_failed`, `echouee` sinon (`cancelled`, stock refusé) ; sans issue, `en_attente`.

**Puis les alertes de paiement (faites le 13/12).** Deux programmes lisent `payments.events` au format de ton service, sans rien changer : `payment_id`, `order_id`, `amount_cents`, `reason`. Depuis le 14/12, le service `payment-failures` écrit une alerte par `payment_failed`, servie en moins d'une seconde, et le job `spark-payments` compte les refus par minute, avec une alerte critique au-dessus de 20 refus. Un paiement est compté une fois par `payment_id` : même republié avec un nouvel `event_id`, il ne donne qu'une alerte. Garde quand même le même `event_id` quand ton relais republie : c'est ce qui garde la zone raw et le staging sans doublon. Deux points à regarder ensemble : le seuil de 20 refus par minute n'a pas de base métier, il faudra le régler sur ton trafic ; et l'heure de l'événement doit être celle du refus, car le pic se calcule par minute de `event_time`. En attendant que Payments tourne dans le compose, l'alerte est prouvée sur mon producteur de test, qui reprend ton format et ta règle des 200 €.

### 1.2 Olist : le staging propre et le rapport de qualité

Pour notre case commune (« Idriss prépare le staging et le flux batch, Ameni valide les règles métier et le chargement PostgreSQL »), le staging est fait.

- Les 9 CSV sont dans le lake (zone raw), avec un manifeste : empreinte, source, licence, devise et fuseau.
- En staging, les données sont typées, en UTC et en centavos. Les identifiants source, les dates historiques, les statuts d'origine et la devise BRL sont gardés tels quels, comme demandé dans la répartition.
- Les clients sont pseudonymisés dès le staging : leurs identifiants sont remplacés par un code HMAC-SHA256.
- Les lignes inutilisables partent en quarantaine avec leurs motifs. Les lignes suspectes mais réelles sont gardées et signalées.

**Le bilan des lignes** (rapport du 3 décembre, `consumption/olist_quality`) :

| Table | Lues | Copies écartées | Chargées | Quarantaine | Signalées |
|---|---|---|---|---|---|
| customers | 99 441 | 0 | 99 441 | 0 | 0 |
| orders | 99 441 | 0 | 99 441 | 0 | 203 |
| order_items | 112 650 | 0 | 112 650 | 0 | 0 |
| payments | 103 886 | 0 | 103 886 | 0 | 11 |
| products | 32 951 | 0 | 32 951 | 0 | 628 |
| sellers | 3 095 | 0 | 3 095 | 0 | 0 |
| categories | 71 | 0 | 71 | 0 | 0 |
| reviews | 99 224 | 0 | 99 224 | 0 | 0 |
| geolocation | 1 000 163 | 261 831 | 738 305 | 27 | 0 |

Les 63 contrôles du rapport passent : bilan exact, clés uniques, colonnes obligatoires remplies, au plus 1 % de quarantaine. Le rapport complet se rejoue avec `docker compose run --rm quality-olist`.

Les règles à valider sont dans le 2.4. Pour le chargement lui-même, ma proposition est au 2.5.

**Ton chargement PostgreSQL (16/12, `8898bbf`).** D'après ton document, que je n'ai pas rejoué : tu lis mon staging Delta avec un compte MinIO `olist-read`, et tu charges six tables dans un schéma `olist` à part, 451 464 lignes en tout. Ce sont les nombres de la colonne « Chargées » ci-dessus pour customers, orders, order_items, payments, products et sellers. Le rejeu n'ajoute aucune ligne. Tes totaux retrouvent ceux de mon rapport : 264 paiements au-dessus des articles, 39 au-dessous, 775 commandes sans articles, une sans paiement. C'est le bilan que demande notre case commune. Deux choses à régler ensemble : le compte `olist-read` n'existe que dans ta recette, et je peux l'ajouter à `minio-init` si tu me donnes sa politique ; il me manque ta réponse sur les règles du 2.4.

### 1.3 La route des recommandations

La répartition prévoyait que tu exposes les recommandations « avec Idriss ». Le découpage de l'enseignant place la lecture des données dans `data/`, et dit que Commandes est le seul service qui en appelle d'autres. J'ai donc mis la route dans l'API Dashboard : `GET /v1/recommendations`, en lecture seule, contrat écrit d'abord dans `data/api/openapi.yaml`.

Tu n'as rien à coder pour cette route. Il me faut ton accord sur cet emplacement, et une relecture du contrat si tu veux. La méthode est décrite dans l'ADR-006.

Sur AquaSave, une commande ne contient qu'un produit : il n'y a pas de co-achat. Depuis le 16/12, la première étape est donc la similarité des fiches de ton catalogue. Un petit modèle d'embedding, embarqué dans l'image, sans clé ni réseau, compare le nom, la description et les attributs, et propose les 4 fiches actives les plus proches ; viennent ensuite la même catégorie, puis les produits les plus vendus. C'est le bonus « produits similaires » de la répartition. Sur tes 24 produits, 35,4 % des voisins proposés sont de la même catégorie, alors que le modèle ne la voit pas, contre 13,0 % au hasard. Ta description et tes attributs vont pour cela jusqu'en zone curated. La route répond sur chaque fiche ; sans produit consulté, elle répond 503 tant qu'aucune commande confirmée n'est dans le lake, faute de produits populaires. Sur l'historique Olist (coupure de mars 2018, 4 produits proposés), la recommandation par co-achat retrouve un produit de la commande dans 10,2 % des cas, contre 5,3 % sans co-achat et 1,8 % pour la simple popularité.

---

## 2. Ce dont j'ai besoin de toi

| # | Besoin | Pourquoi | Ce que ça bloque |
|---|---|---|---|
| 2.1 | **Publier les événements** du 1.1 : d'abord `order_created` avec ses lignes, puis la confirmation ou l'échec, les paiements et les mouvements de stock | Le découpage : « les services publient leurs événements dans Kafka ; Spark les lit pour les chiffres et les alertes » | **Fait le 16/12** (`dbd3a3a`) : commandes, paiements, stock et entrepôts sont publiés, et ta recette les retrouve dans le lake. Ton catalogue est aussi dans le lake, et les recommandations AquaSave sont servies (1.3) |
| 2.2 | **Une lecture de tout le stock** : `GET /v1/inventory` sans `product_id` (liste paginée, avec `available_quantity`), et un seuil de stock bas par produit, ou ton accord pour que je fixe ce seuil côté data | L'énoncé : « le stock restant est lu via le service Stock ». Mon API a déjà le champ `stockout_rate_pct`, à `null` avec `sources.stock.status = "indisponible"` tant que je ne peux pas lire le stock. Aujourd'hui, `product_id` est obligatoire : il faudrait un appel par produit. Le taux de rupture et « produits bientôt en rupture » portent sur tout le catalogue. | Le taux de rupture et la liste des produits bientôt en rupture d'Overview. **Fait le 12/12** pour la lecture (sans pagination, ça suffit pour le catalogue de démo) ; mon API calcule le taux depuis le 13/12. Le seuil de stock bas est fixé côté data depuis le 13/12 (5, `LOW_STOCK_THRESHOLD`), et la liste des produits bientôt en rupture est vérifiée sur ton service. Le contrat a `product_id` facultatif depuis le 16/12. **Réglé.** Reste à voir le taux dans le compose commun |
| 2.3 | **Un compte technique** (`service_account`) pour que mon API appelle Stock, avec le rôle le plus limité | L'énoncé : appels entre services avec un compte technique au rôle limité | 2.2. **Réglé le 16/12 au soir.** Mon API signe elle-même un jeton de 60 s avec la clé partagée, comme ton Orders, avec `sub: dashboard` et `roles: ["service_account"]` (`233e5f5`). Ton Inventory accepte ce compte sur `GET /v1/inventory` seulement (`e2c8e71`, `1dd0de0`), et ta recette finale le vérifie, sans adaptateur |
| 2.4 | **La validation des règles de qualité Olist** (tableau ci-dessous) | La répartition : « Ameni valide les règles métier » | Le chargement PostgreSQL et le bilan des lignes chargées et rejetées. Ton chargement du 16/12 garde tout le staging tel quel : il me manque ta réponse écrite, cas par cas |
| 2.5 | **Notre accord sur le chargement Olist** (proposition ci-dessous) | Pour ne pas coder deux fois les mêmes règles | Notre case commune C2.3. **Fait autrement le 16/12** : tu lis directement le staging, sans export. Ça me va : les nombres sont les mêmes des deux côtés |
| 2.6 | **Ton accord sur le contenu de `order_confirmed`** : `order_id`, `status`, `total_cents`, `currency`, publié une fois la réservation confirmée après un paiement accepté | Le KPI ne compte plus que les commandes payées et confirmées (décision du 12/12) : sans `order_confirmed`, Overview reste à zéro sur les vraies commandes | **Fait** : ta recette donne 2 commandes et 7 500 centimes dans `/v1/dashboard/summary` |
| 2.7 | **Le panier à plusieurs produits**, déjà prévu dans tes tables (`order_items`) | L'énoncé parle de lignes de commande, et c'est la seule source de co-achat | Ne bloque plus les recommandations, qui partent de la similarité des fiches depuis le 16/12 (1.3). Reste la commande multi-lignes de l'énoncé (3.8) |
| 2.8 | **Ton accord sur la route des recommandations** dans `data/api` (1.3) | Ikram l'attend aussi pour brancher son bloc | Le bloc de recommandations |
| 2.9 | **Un seul catalogue de référence** | Ton jeu `data/seed/aquasave_catalog.json` compte 24 produits (1001 à 1024, 6 catégories en minuscules), et Inventory les connaît. Le seed d'Ikram (`services/catalog/seed.py`) compte d'autres produits (1, 2, 3…) avec d'autres catégories (« Detection », « Robinetterie », « Irrigation »). | Le lien entre catalogue, stock, événements et recommandations par `product_id` (étape 1 du plan d'équipe) |
| 2.10 | **Le bon endroit pour le seed** : `data/` est mon dossier, et le catalogue appartient à Catalog | Éviter que deux personnes modifient le même fichier | Rien d'urgent, à régler à la fusion |
| 2.11 | **Publier `warehouse_stock_updated` au format du 1.1**, un par entrepôt, dans `logistics.events`, et le router dans ton relais | L'énoncé, onglet Logistique : « Données de stock en continu par Kafka, rangées dans le Data Lake. Taux = stock ÷ capacité, alerte au-dessus de 90 % » | **Fait le 16/12** pour la publication et le routage, et ta recette finale lit l'entrepôt 1 à 0,4 % dans `/v1/dashboard/warehouses`. Reste à y voir un entrepôt au-dessus de 90 %, sur ton service |

**2.4 Les règles de qualité Olist à valider.** Pour chaque cas : la règle actuelle, et la question.

| Cas | Lignes | Règle actuelle | À décider |
|---|---|---|---|
| Ligne inutilisable : clé absente ou mal formée, valeur illisible, montant négatif, note hors de 1 à 5, référence inconnue, même clé avec deux contenus, point hors du Brésil | 27 (géolocalisation) | Quarantaine avec motif | D'accord ? |
| Commandes aux dates incohérentes : remise au transporteur avant l'achat (166), livrée avant la remise (23), livrée sans date (8), annulée avec une date de livraison (6) | 203 | Gardées et signalées | Les charger telles quelles, ou les écarter de PostgreSQL ? |
| Paiements suspects : type non défini (3), paiement à zéro (9), zéro mensualité (2) | 14 | Gardés et signalés | Mêmes options |
| Produits sans catégorie, ou de catégorie inconnue | 610 + 13 | Gardés, catégorie `unknown` | D'accord ? |
| Poids nul, ou poids et dimensions absents | 4 + 2 | Gardés et signalés | D'accord ? |
| Commandes sans articles (603 `unavailable`, 164 `canceled`, 8 autres) | 775 | Gardées, hors chiffre d'affaires | Les charger dans `orders.orders` sans lignes, ou les écarter ? |
| Paiement différent des articles plus le port (264 au-dessus, 39 au-dessous, écart médian 5,90 BRL) | 303 | Gardées et signalées | Acceptable (bons, intérêts des mensualités), ou anomalie ? |
| Commande sans paiement | 1 | Gardée et signalée | Même question |
| Chiffre d'affaires Olist | — | Prix des articles sans le port, hors `canceled` et `unavailable` (`NOT_SALES` dans `data/curate_olist.py`) | D'accord ? |

**2.5 Ma proposition pour le chargement Olist.** *Dépassée le 16/12 : tu as chargé directement depuis le staging (1.2). Je la garde pour mémoire. Les deux points à trancher sont réglés par ton schéma `olist`, qui garde les identifiants texte et les huit statuts d'origine.*
1. J'écris, depuis le lake, un export prêt à charger : clients pseudonymisés, commandes, lignes, paiements. Les règles validées au 2.4 y sont déjà appliquées.
2. Tu le lis avec un compte MinIO dédié, limité à cet export, et tu le charges avec ton script, tes rôles SQL et tes contraintes.
3. On compare ensuite les lignes chargées et rejetées des deux côtés, pour le bilan demandé dans la répartition.

Deux points à trancher ensemble :
- **Les identifiants produit.** Olist utilise des identifiants hexadécimaux, et `product_id` est un entier. Je propose un entier attribué dans l'export, avec l'identifiant Olist gardé à côté dans une table de correspondance. C'est ce que dit aussi ton README.
- **Les statuts.** Les statuts Olist (`delivered`, `shipped`, `canceled`, `unavailable`, `invoiced`, `processing`, `created`, `approved`) ne sont pas ceux de ton service. Je propose de garder le statut d'origine dans une colonne à part.

---

## 3. Écarts avec le sujet, à regarder de ton côté

L'énoncé l'emporte sur nos autres documents. Ces points sont ceux que le jury peut vérifier. Pour chacun, il faut soit corriger, soit justifier le choix dans un ADR ou le dossier.

Ce qui est déjà conforme, pour mémoire :
- la Saga avec libération du stock, et l'idempotence par clé ;
- le refus de paiement au-dessus de 200 € ;
- les délais, les nouvelles tentatives, le circuit breaker et le bulkhead, testés avec de vraies pannes ;
- l'absence de survente sous concurrence ;
- le partitionnement et l'`EXPLAIN` avant et après index ;
- un schéma et un rôle SQL par service ;
- les contraintes `CHECK` sur les montants et les quantités ;
- depuis le 16/12, le test de charge PostgreSQL (`pgbench`, de 1 à 50 clients) : aucune erreur, et aucun écart sur 1 224 546 écritures.

| # | Point | Ce que demande l'énoncé | Ce que fait ta branche | Impact |
|---|---|---|---|---|
| 3.1 | Prix de la commande | Découpage : « Commandes demande le prix au Catalogue » ; c'est la première étape de la Saga | **Réglé le 16/12** : Commandes demande le prix au Catalogue et refuse une demande dont le prix diffère | — |
| 3.2 | JWT et rôles | « Chaque service compare le rôle aux droits (403 sinon) » ; matrice des droits (par exemple `POST /v1/orders` : admin et service_account seulement) | **Réglé le 16/12 au soir** (`e2c8e71`, `1dd0de0`) : les trois services vérifient le jeton commun (signature, `iss`, `aud`, `iat`, 15 minutes au plus) et lisent `roles`, en liste, avec les rôles de l'énoncé et `customer` ; 401 ou 403 selon le rôle, refus journalisés. Ta recette finale montre `analyst` en 403 sur `POST /v1/orders` | Faible de ton côté. Reste la gateway d'Ikram, qui répond 401 au jeton commun : la démo Auth ne passe pas encore par elle |
| 3.3 | Événements | Découpage : « les services publient leurs événements dans Kafka » ; Overview et Logistique en dépendent | **Réglé le 16/12** : les trois services publient par Outbox | — |
| 3.4 | Conteneurs et démarrage | « Un Dockerfile par service, un seul docker-compose » ; « tout démarre avec une seule commande » | Les trois services ont leur Dockerfile, et `docker-compose.relays.yml` pose tes relais sur le compose data. Ta seconde recette du 16/12 lance tout en conteneurs (19, dont la gateway et le catalogue), mais sur une configuration générée par ton pilote dans un dossier temporaire : le `docker-compose.yml` racine commun reste à écrire | **Fort** : dans la checklist de soutenance |
| 3.5 | Contrat d'abord | « Contrat d'abord (OpenAPI), code ensuite », contrats à la racine dans `contracts/` | Depuis le 16/12, `contracts/openapi/` porte les trois contrats de ta branche, avec `securitySchemes` et un test (`contracts/test_openapi.py`). Ils sont publiés depuis le code par `scripts/export_openapi.py`. Les routes de la gateway d'Ikram restent à comparer à ces contrats | Moyen : le contrat suit le code plutôt que l'inverse, à dire dans le dossier ; et la gateway route mal si elle garde les anciennes routes |
| 3.6 | Liste des commandes | Matrice : `GET /v1/orders` ; onglet Commandes : « commandes récentes : référence, client, montant, date » | **Réglé le 16/12** : `GET /v1/orders`, paginé. Le filtre `customer_id` y est réservé aux opérateurs Orders depuis le 16/12 | Reste la règle de propriété pour un client : le rôle `customer` existe depuis `e2c8e71`, mais il est refusé partout, faute de lien entre le compte et `orders.customers`. Un client ne lit donc pas encore ses propres commandes |
| 3.7 | Statuts de commande | Onglet Commandes : payée, en préparation, paiement en échec, livrée | `paid`, `payment_failed`, `cancelled`, `pending` | Faible à moyen : « en préparation » et « livrée » manquent, ou l'écart est à justifier |
| 3.8 | Commande à plusieurs produits | Onglet Commandes : tables clients, commandes et lignes de commande ; « commande enregistrée en entier ou pas du tout » | Un produit et un entrepôt par commande | Moyen : simplification à justifier, et pas de co-achat (2.7) |
| 3.9 | Observabilité | Métriques Prometheus, traces OpenTelemetry ; santé de commandes et paiement dans l'onglet 5 | **Réglé le 16/12** (`8898bbf`) pour la santé et les métriques : `/health`, `/ready` et `/metrics` sur les trois services, avec `aquasave_http_requests_total`, `aquasave_http_request_duration_seconds`, `aquasave_service_ready` et `aquasave_outbox_events`, collectés par le Prometheus d'Ikram dans ta recette | Faible : restent les traces OpenTelemetry, que je n'ai pas trouvées dans `services/` |
| 3.10 | Sauvegarde PostgreSQL | « Sauvegardes et restauration testée » (à montrer) | Procédure et scripts présents depuis le 12/12 (`docs/postgresql-backup-restore.md`, `scripts/backup_postgres_integration.ps1` et `restore_postgres_integration.ps1`). Je n'y ai pas trouvé de durée de restauration mesurée | Moyen : la répartition demande de chronométrer la restauration |
| 3.11 | `PUT /v1/inventory/{id}` | Dans la matrice, sans préciser `{id}` | `{product_id}`, alors que la clé du stock est le couple produit et entrepôt | Faible : à préciser dans le contrat |
| 3.12 | Arborescence | Découpage : `services/orders-service/`, `stock-service/`, `payment-service/` | `services/orders/`, `inventory/`, `payments/`, `database/postgres/` (et `databases/postgres/` sur `main`) | Faible, à régler à la fusion |

À la fusion, ta branche et la mienne n'entrent en conflit que sur `.gitignore` et `docker-compose.yml`.

---

## 4. Ordre proposé et validation finale

**Au 16/12 au soir** : tes recettes, tout en conteneurs, ont joué les étapes 1 et 2, le taux de rupture, la rupture proche et l'état d'un entrepôt de l'étape 3, et l'étape 4 (Olist). Restent, sur le compose commun : l'alerte d'échec de paiement de l'étape 2, dont le job n'était pas lancé, l'entrepôt au-delà de 90 % de l'étape 3, et l'étape 5, où les recommandations sont servies sur ton catalogue mais attendent l'accord sur la route et le bloc d'Ikram.

Les étapes s'enchaînent sans validation intermédiaire. Une fois les cinq faites, on fait **une seule validation commune** : on rejoue ensemble tous les tests du tableau, d'un seul tenant, sur le `docker-compose.yml` racine, et on note les résultats pour le dossier.

| Étape | Contenu | Test de la validation finale | Résultat attendu |
|---|---|---|---|
| 1. Format des événements | Relire le 1.1, fixer les contenus (dont `order_confirmed`, 2.6), passer le format dans `contracts/` | Publier depuis Orders une commande payée, avec son `order_created` et son `order_confirmed` | Les événements arrivent en raw, passent le contrôle, et le KPI du jour augmente de 1 dans `/v1/dashboard/summary` |
| 2. Parcours complet | Tous les événements de la Saga (2.1) | Une commande payée, une commande refusée, puis la même demande rejouée | Seule la commande payée entre dans le KPI ; l'alerte d'échec de paiement apparaît ; le rejeu ne compte pas deux fois |
| 3. Stock | Lecture de tout le stock et compte technique (2.2, 2.3), plus les événements de stock et des entrepôts (2.11) | Réserver le stock d'un produit jusqu'au seuil ; puis un `PUT` qui porte un entrepôt au-delà de 90 % de sa capacité | Le taux de rupture s'affiche ; le produit apparaît dans « bientôt en rupture » ; l'alerte de rupture proche se déclenche ; l'entrepôt passe en « saturation proche » dans `/v1/dashboard/warehouses` et l'alerte apparaît |
| 4. Olist | Règles validées (2.4) et chargement (2.5) | Relancer ton chargement depuis le staging | Même nombre de commandes, de lignes et de paiements des deux côtés, avec le bilan des rejets |
| 5. Catalogue et recommandations | Catalogue de référence unique (2.9), accord sur la route (2.8), panier à plusieurs produits si on le garde (2.7) | Quelques commandes réelles, puis l'appel `/v1/recommendations` sur une fiche | Des produits actifs, avec leur raison, sur des identifiants communs au catalogue, au stock et aux événements |

De mon côté, il reste à ajouter `olist-read` à `minio-init` quand tu m'envoies sa politique, et à rejouer mes preuves d'alertes sur tes services, une fois le compose commun en place.
