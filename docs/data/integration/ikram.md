# Plateforme data et partie d'Ikram : ce qui est fait, ce dont j'ai besoin

## En bref

- **Accord du 16/12 sur le jeton.** On prend tous les trois le format de l'énoncé : `roles` en liste, ses cinq rôles plus `customer`, une seule clé `AQUASAVE_JWT_SECRET`, et `service_account` pour les comptes techniques, avec des droits selon le `sub`. Mon API y est déjà, et exige aussi `iat` depuis le 16/12 au soir, comme les services d'Ameni. Ameni a aligné ses trois services le même soir, et sa recette finale (`1dd0de0`) le vérifie : mon API lit le stock d'Inventory avec son compte technique, sans adaptateur. D'après cette recette, ta gateway (`b738d33`) répond encore 401 au jeton commun, et l'interface lit `role` au singulier. Le point 1 ci-dessous se règle avec ton alignement de la gateway et des comptes. Tu dis que les routes du point 2 sont déjà sur ta branche d'intégration : elle n'est pas sur `origin`, je ne peux pas le vérifier.
- **Nouveau le 16/12 : le catalogue est dans le lake, depuis le fichier de départ.** Faute de pouvoir joindre ton service depuis le compose, mon lake lit `data/seed/aquasave_catalog.json` (24 produits, 6 catégories), le fichier qu'Ameni charge dans Catalog et Inventory. Les ventes se rangent par jour et catégorie dans `consumption/sales_daily_category`. Pour lire ton service à la place, il me faut ce que demande le 2.6 : l'URL GraphQL joignable depuis le compose, et la requête `products` avec l'identifiant, la catégorie, le prix et le statut. Tant que ton seed et ce fichier n'ont pas les mêmes produits (2.10), les deux catalogues divergent.
- **Nouveau le 16/12 : les recommandations répondent sur AquaSave.** `GET /v1/recommendations?product_id=1011` renvoie 4 produits proches par leur fiche (nom, description, attributs), avec la raison `similaire`. C'est le bonus « produits similaires » de la répartition, branché dans la route existante. Sans `product_id`, la route répond encore 503 tant qu'aucune commande confirmée n'est dans le lake. Ton bloc n'envoie pas de produit : il tombe donc sur son repli (1.2 et 2.5).
- **Ce qui est fait.** L'API Dashboard pour Overview (`/v1/dashboard/summary` et `/alerts`) et pour l'onglet Logistique (`/v1/dashboard/warehouses`), la route des recommandations, les métriques Kafka et Spark pour l'onglet Observabilité, et les droits du lake, déjà en place et prouvés.
- **Trois points bloquent le branchement :**
  1. tes jetons ne passent ni mon API ni les services d'Ameni : `role` au lieu de `roles`, et d'autres noms de rôles. Les trois parties exigent aussi `iss`, `aud`, `iat` et `exp` ;
  2. la gateway ne route pas encore `/v1/dashboard/*` ni `/v1/recommendations` ;
  3. ton client de recommandations attend `{"product_ids": [...]}`, mais mon contrat renvoie une liste d'objets.
- **Des écarts avec l'énoncé** sur le JWT, la gateway, les conteneurs et le catalogue (section 3). Je les signale parce que le jury vérifie ces points, et plusieurs touchent aussi ma partie.
- **Un ordre en 5 étapes, avec une seule validation commune à la fin** (section 4).

---

## 1. Ce qui est fait

### 1.1 L'API Dashboard, pour les onglets Overview et Logistique

| | |
|---|---|
| Code | `data/api/` (FastAPI, lecture seule) |
| Contrat | `data/api/openapi.yaml`, avec `securitySchemes` |
| Service | `dashboard-api` dans le `docker-compose.yml` racine |
| Adresse | `http://dashboard-api:8000` sur le réseau du compose, `http://127.0.0.1:8010` depuis la machine |
| Sécurité | JWT HS256 dans `Authorization: Bearer`, avec la clé `AQUASAVE_JWT_SECRET` du `.env`, la même variable que ta gateway depuis le 16/12. L'API vérifie la signature, `exp`, `iat`, `iss` (`aquasave-gateway`), `aud` (`aquasave-api`) et `roles` |

| Route | Rôles autorisés | Codes |
|---|---|---|
| `GET /v1/dashboard/summary?date=AAAA-MM-JJ` | admin, catalog_manager, analyst, logistics (matrice de l'énoncé) | 200, 401, 403, 422, 503 |
| `GET /v1/dashboard/alerts?since=…&limit=…` | les mêmes : c'est le même écran | 200, 401, 403, 422, 503 |
| `GET /v1/recommendations?product_id=…&limit=…` | aucun : ouverte sans jeton depuis le 16/12, comme la lecture du catalogue | 200, 401, 422, 503 |
| `GET /v1/dashboard/warehouses` | admin, analyst, logistics (ceux de `GET /v1/warehouses` dans la matrice) | 200, 401, 403, 503 |

`service_account` reçoit 403 sur les trois routes du tableau de bord, comme dans la matrice pour `/summary`, et `customer` aussi. `catalog_manager` reçoit aussi 403 sur `/warehouses`, comme pour `GET /v1/warehouses`. Sur les recommandations, un visiteur sans jeton et tout jeton valide reçoivent la réponse ; un jeton invalide ou expiré reçoit 401, même si la route est ouverte : ton client peut donc l'appeler sans en-tête `Authorization`, comme aujourd'hui.

**Réponse de `/summary`** (forme abrégée) :

```json
{
  "date": "2026-12-12",
  "orders": 42,
  "revenue_cents": 183600,
  "average_basket_cents": 4371,
  "currency": "EUR",
  "orders_by_hour": [{"hour": "2026-12-12T09:00:00Z", "orders": 7, "revenue_cents": 30100}],
  "stockout_rate_pct": 12.5,
  "low_stock": [{"product_id": 1004, "warehouse_id": 2, "available_quantity": 0},
                {"product_id": 1001, "warehouse_id": 1, "available_quantity": 3}],
  "abandoned_carts": 14,
  "cart_abandonment_rate_pct": 27.5,
  "sources": {
    "orders": {"table": "s3://consumption/orders_per_minute", "version": 812, "last_update": "2026-12-12T09:41:02Z", "age_seconds": 3, "status": "ok"},
    "stock": {"status": "ok", "read_at": "2026-12-12T09:41:05Z", "products": 24, "out_of_stock": 3, "low_stock_lines": 2},
    "paniers": {"table": "s3://consumption/cart_sessions", "version": 37, "last_update": "2026-12-12T09:40:30Z", "age_seconds": 35, "status": "ok"}
  }
}
```

Les valeurs ci-dessus sont des exemples de format. Les vraies viennent du lake, calculées par Spark à partir de Kafka.

**Réponse de `/alerts`** (forme abrégée), des minutes les plus récentes aux plus anciennes :

```json
{
  "since": "2026-12-12T09:41:05Z",
  "alerts": [
    {"alert_id": "pic_echecs_paiement:2026-12-13T09:44Z", "type": "pic_echecs_paiement", "severity": "critique",
     "product_id": null, "warehouse_id": null, "window_start": "2026-12-13T09:44:00Z", "window_end": "2026-12-13T09:45:00Z",
     "value": 27, "threshold": 20, "message": "27 paiements refusés en une minute sur 61, seuil 20",
     "detected_at": "2026-12-13T09:44:21Z", "updated_at": "2026-12-13T09:45:02Z"},
    {"alert_id": "echec_paiement:1004211", "type": "echec_paiement", "severity": "attention",
     "product_id": null, "warehouse_id": null, "window_start": "2026-12-13T09:44:00Z", "window_end": "2026-12-13T09:45:00Z",
     "value": 31800, "threshold": null, "message": "Paiement 1004211 refusé pour la commande 100421 : 31800 centimes (amount_exceeds_limit)",
     "detected_at": "2026-12-13T09:44:03Z", "updated_at": "2026-12-13T09:44:03Z"},
    {"alert_id": "saturation_proche:3:2026-12-13T09:42Z", "type": "saturation_proche", "severity": "attention",
     "product_id": null, "warehouse_id": 3, "window_start": "2026-12-13T09:42:00Z", "window_end": "2026-12-13T09:43:00Z",
     "value": 92, "threshold": 90, "message": "Entrepôt 3 : rempli à 92 %, seuil 90 %",
     "detected_at": "2026-12-13T09:42:05Z", "updated_at": "2026-12-13T09:42:47Z"},
    {"alert_id": "rupture_proche:1004:2:2026-12-13T09:40Z", "type": "rupture_proche", "severity": "critique",
     "product_id": 1004, "warehouse_id": 2, "window_start": "2026-12-13T09:40:00Z", "window_end": "2026-12-13T09:41:00Z",
     "value": 0, "threshold": 5, "message": "Produit 1004, entrepôt 2 : 0 disponibles, seuil 5",
     "detected_at": "2026-12-13T09:40:12Z", "updated_at": "2026-12-13T09:40:31Z"},
    {"alert_id": "pic_commandes:2026-12-13T09:15Z", "type": "pic_commandes", "severity": "attention",
     "product_id": null, "warehouse_id": null, "window_start": "2026-12-13T09:15:00Z", "window_end": "2026-12-13T09:16:00Z",
     "value": 1469, "threshold": 900, "message": "1469 commandes en une minute, seuil 900",
     "detected_at": "2026-12-13T09:15:44Z", "updated_at": "2026-12-13T09:16:05Z"}
  ],
  "sources": {
    "pics": {"table": "s3://consumption/alerts", "version": 5, "last_update": "2026-12-13T09:16:05Z", "age_seconds": 1500, "status": "ok"},
    "stock": {"table": "s3://consumption/alerts_stock", "version": 10, "last_update": "2026-12-13T09:40:31Z", "age_seconds": 34, "status": "ok"},
    "entrepots": {"table": "s3://consumption/warehouse_fill", "version": 268, "last_update": "2026-12-13T09:42:47Z", "age_seconds": 2, "status": "ok"},
    "paiements": {"table": "s3://consumption/payment_failures", "version": 41, "last_update": "2026-12-13T09:44:03Z", "age_seconds": 1, "status": "ok"},
    "pics_paiement": {"table": "s3://consumption/payment_peaks", "version": 87, "last_update": "2026-12-13T09:45:02Z", "age_seconds": 1, "status": "ok"}
  }
}
```

**Changements du 13/12, à reprendre dans ton client :**
- `source` est devenu `sources`, avec une source par table (`pics`, `stock` et `entrepots`). Si une table manque, les autres alertes restent servies, et le `status` de sa source vaut `indisponible` (avec `version` à `null`) ;
- `type` vaut `pic_commandes`, `rupture_proche` ou `saturation_proche`, et `severity` vaut `attention` ou `critique` (disponible à 0, ou entrepôt plein à 100 %) ;
- pour une rupture proche, `value` est le disponible le plus bas de la minute, et `product_id` et `warehouse_id` désignent la ligne de stock. Ils valent `null` pour un pic ;
- pour une saturation proche, `value` est le remplissage le plus haut de la minute, en % entier arrondi au-dessus, `warehouse_id` désigne l'entrepôt et `product_id` vaut `null` ;
- depuis le soir du 13/12, deux types de plus, avec les sources `paiements` et `pics_paiement` : `echec_paiement` (`attention`), une alerte par paiement refusé, avec le montant en centimes dans `value` ; `pic_echecs_paiement` (`critique`), quand les refus d'une minute dépassent le seuil (20 par défaut), avec le nombre de refus dans `value`. `product_id` et `warehouse_id` valent `null` pour les deux, et le numéro de commande est dans `message` ;
- `threshold` peut valoir `null` : un refus de paiement n'a pas de seuil ;
- depuis le 14/12, le type `panier_abandonne` (`attention`), avec la source `paniers` : une alerte par session de panier sans passage en caisse, 30 min après son dernier événement de panier. `value` est la valeur du dernier panier en centimes, `threshold` vaut `null`, et la fenêtre est la session : du premier événement de panier à 30 min après le dernier ;
- dans `/summary`, depuis le 14/12, `abandoned_carts` et `cart_abandonment_rate_pct` : les sessions abandonnées closes ce jour-là (UTC), et leur part parmi toutes les sessions de panier closes ce jour-là, payées comprises, à une décimale. Une session compte le jour où elle se clôt. Les deux valent `null` si la table des sessions manque (`sources.paniers.status = "indisponible"`), le taux aussi sans session close ;
- dans `/summary`, `low_stock` liste les lignes produit/entrepôt au seuil ou en dessous (5 par défaut), lignes à 0 comprises, des plus basses aux plus hautes, 20 au plus ; le total est dans `sources.stock.low_stock_lines`. Les deux valent `null` dans les mêmes cas que le taux de rupture.

**Réponse de `/warehouses`**, pour l'onglet Logistique (extrait de la réponse servie pendant la preuve du 13/12, entrepôts 3 et 5 sur 5) :

```json
{
  "threshold_pct": 90,
  "warehouses": [
    {"warehouse_id": 3, "stock_quantity": 734, "capacity_units": 800, "fill_rate_pct": 91.8,
     "status": "saturation_proche", "last_event_at": "2026-12-13T18:35:00.927000Z"},
    {"warehouse_id": 5, "stock_quantity": 1797, "capacity_units": 2000, "fill_rate_pct": 89.9,
     "status": "normal", "last_event_at": "2026-12-13T18:34:58.260000Z"}
  ],
  "source": {"table": "s3://consumption/preuve-entrepots/20261213T182618Z/warehouse_fill", "version": 266,
             "last_update": "2026-12-13T18:35:02.899881Z", "age_seconds": 9, "status": "ok"}
}
```

- une ligne par entrepôt, son dernier état connu ; `fill_rate_pct` = stock ÷ capacité, arrondi au dixième supérieur : « 90,0 % » reste `normal`, et 90,1 % passe en `saturation_proche` ;
- `status` suit le taux courant. Un entrepôt qui vient d'expédier repasse `normal`, alors que l'alerte de la minute reste dans `/alerts` ;
- les entrepôts n'ont que leur identifiant : les noms sont dans `GET /v1/warehouses` d'Ameni ;
- table absente : **503** ; l'âge de la donnée est dans `source.age_seconds`, comme pour `/summary`.

**Réponses aux questions de ton `integration-equipe.md` :**

| Ta question | Réponse |
|---|---|
| KPI et unités | Commandes payées et confirmées (nombre), leur chiffre d'affaires et leur panier moyen en centimes, devise dans `currency`, commandes heure par heure pour le graphique |
| Période et fuseau | Une journée UTC, aujourd'hui par défaut, ou `?date=` |
| Filtres | Aucun autre pour l'instant |
| Instant du calcul et fraîcheur | `sources.orders.last_update` et `age_seconds`. Un KPI ancien se voit donc à l'écran. |
| Zéro mesuré ou donnée absente | Une journée sans commande donne `orders: 0` avec une source `ok`. Une table absente donne **503**. Un champ dont la source manque vaut `null` : le taux de rupture si Stock ne répond pas en 2 s (`sources.stock.status = "indisponible"`), pendant les 10 s qui suivent un appel en échec, où l'API répond tout de suite sans rappeler Stock, ou pour un autre jour qu'aujourd'hui (`"autre_jour"`, le stock n'a pas d'historique). |
| Rôle de consultation | Ceux de la matrice de l'énoncé : admin, catalog_manager, analyst, logistics |

**Ce qui est disponible aujourd'hui, et ce qui ne l'est pas encore :**

| Élément de l'écran (énoncé) | État |
|---|---|
| Commandes, chiffre d'affaires, panier moyen, graphique par heure | Disponible, sur les seules commandes payées et confirmées (ta demande du 12/12). Calculé en streaming depuis les `order_confirmed` de `orders.events`, chaque commande comptée une fois. Orders publie depuis le 16/12, et la recette finale d'Ameni en tire 2 commandes et 7 500 centimes ; mes preuves tournent sur mon producteur de test, aligné sur son catalogue. Vérifié sur la pile : 600 commandes envoyées, dont 285 confirmées, font monter le résumé de 285 commandes, sans compter les refus, les doublons ni les confirmations republiées. |
| Alerte « pic de commandes » | Disponible, dans `/alerts` (`type: pic_commandes`) |
| Taux de rupture | Prêt côté API (13/12) : lu dans `GET /v1/inventory` d'Ameni, part des produits sans stock disponible dans aucun entrepôt. Vérifié le 13/12 sur le vrai service d'Ameni (taux exact à chaque mouvement de stock, `null` en 2 s si Inventory est arrêté, puis tout de suite pendant 10 s : depuis le 15/12, l'API ne le rappelle pas à chaque résumé). Servi aussi dans la recette finale d'Ameni du 16/12, avec le compte technique de mon API : un produit en rupture sur deux. S'affichera dans le compose commun quand Inventory y sera |
| Produits bientôt en rupture | Disponible (13/12), dans `/summary` (`low_stock`) : lu dans Stock au même appel que le taux, seuil de 5 réglable par `LOW_STOCK_THRESHOLD`. Vérifié sur le vrai service d'Ameni |
| Alerte « rupture proche » | Disponible (13/12), dans `/alerts` (`type: rupture_proche`), prouvée sur mon producteur de test : délai p95 de 3,6 s entre l'événement et l'API. Inventory publie ce format depuis le 16/12, et une alerte a été servie sur ses vrais mouvements pendant la recette d'Ameni |
| Alerte d'échec de paiement | Disponible (13/12), dans `/alerts` (`type: echec_paiement`, et `pic_echecs_paiement` pour un pic de refus), au format de paiement du service d'Ameni, prouvée sur mon producteur de test : chaque refus compté une fois. Depuis le 14/12, l'alerte par refus est écrite par un service dédié, `payment-failures` : elle est servie 0,3 s après l'événement en médiane (p99 0,43 s). Rien ne change dans `/alerts` |
| Alerte « panier abandonné » et taux d'abandon du jour | Disponible (14/12), dans `/alerts` (`type: panier_abandonne`) et dans `/summary` (`abandoned_carts`, `cart_abandonment_rate_pct`), prouvés sur mon producteur de test : sessions et taux identiques à Kafka, alerte servie 30,6 s au plus (p95) après l'événement qui clôt la session. Passeront sur les vrais paniers quand l'interface publiera `web.events` (2.12) |
| Logistique : entrepôts, taux de remplissage, statut normal ou saturation proche | Disponible (13/12), dans `/warehouses`, prouvé sur mon producteur de test : état identique à Kafka pour les 5 entrepôts. Inventory publie l'état de chaque entrepôt depuis le 16/12 : la recette finale d'Ameni lit l'entrepôt 1 à 0,4 % dans `/warehouses` |
| Alerte « saturation proche » (entrepôt au-dessus de 90 %) | Disponible (13/12), dans `/alerts` (`type: saturation_proche`) : délai p95 de 3,43 s entre l'événement et l'API, et les 14 saturations progressives de la preuve annoncées avant le plein |

### 1.2 Les recommandations

**Route :** `GET /v1/recommendations?product_id=1011&limit=4`. `product_id` est facultatif ; `limit` va de 1 à 10, avec 4 par défaut.

```json
{
  "product_id": 1011,
  "fallback": false,
  "model": "similarite",
  "window_days": 365,
  "as_of": "2026-12-17",
  "recommendations": [
    {"rank": 1, "product_id": 1019, "reason": "similaire", "category": "recuperation_eau",
     "avg_price_cents": 1290, "currency": "EUR", "orders_in_window": 0}
  ],
  "source": {"table": "…", "version": 3, "last_update": "…", "age_seconds": 3600, "status": "ok"}
}
```

Réponse du 16/12, réduite à son premier produit. Les règles du service :
- sans `product_id`, ou pour un produit inconnu, la route renvoie les produits populaires avec `fallback: true`. Tant qu'aucune commande confirmée n'est dans le lake, il n'y en a pas : elle répond alors 503 ;
- seuls des produits **actifs** du catalogue sont renvoyés, donc au plus `limit` produits ;
- chaque produit porte sa raison (`similaire`, `categorie` ou `populaire`) et les variables du feature store. C'est ce que demande le scénario « l'API utilise les variables du feature store » de la répartition.

**L'écart avec ton client** (`frontend/src/recommendations-api.js`) :

| | Ton client | Mon contrat |
|---|---|---|
| Corps | `{"product_ids": ["2", "1"]}` | `{"recommendations": [{"product_id": 2, …}], …}` |
| Type de l'identifiant | chaîne | entier, comme le `product_id` confirmé par Ameni |
| Contexte | liste générale | liste générale sans `product_id`, ou liste d'une fiche produit avec `product_id` |
| Nombre | 6 au plus | `limit`, de 1 à 10 |

**Ma proposition :** ton client lit `recommendations[].product_id` dans l'ordre, le convertit en chaîne pour GraphQL, et envoie `limit=6`. Sur une fiche produit, il ajoute `product_id`. Ton contrôle du statut actif par Catalog reste utile en double sécurité. Tu peux aussi afficher la raison (« produit similaire », « même catégorie », « populaire »).

**Depuis le 16/12, la route répond sur une fiche produit.** Le job `reco-aquasave` calcule les listes depuis le catalogue du lake : les 4 fiches actives les plus proches par le sens (un modèle d'embedding local compare le nom, la description et les attributs), puis les produits vendus de la même catégorie, puis les plus vendus. Les 24 produits du catalogue de départ ont chacun leurs 4 voisins. Sans `product_id`, elle répond 503 tant qu'aucune commande confirmée n'est dans le lake. Ton bloc gère ce cas avec son repli ; pour afficher des produits dès maintenant, il doit envoyer le produit consulté.

Il n'y a pas de co-achat sur AquaSave, puisqu'une commande ne contient qu'un produit : la similarité des fiches le remplace. La méthode par co-achat reste prouvée sur l'historique Olist (ADR-006).

### 1.3 Les métriques Kafka et Spark, pour l'onglet Observabilité

L'énoncé demande la santé du « pipeline Kafka » dans cet onglet, et au moins deux indicateurs par rôle dans Grafana. Tout est prêt dans `data/prometheus/` :
- `prometheus.yml` : les cibles, collectées toutes les 3 s, avec des règles évaluées toutes les 1 s et un délai de collecte par job (1 s pour Spark, 2 s pour l'exporteur, 3 s pour l'API) ;
- `alerts.yml` : trois règles, `DataServiceDown`, `KafkaUnreachable`, et `KafkaLagHigh` (lag > 1 000 pendant 15 s).

| Cible (réseau du compose) | Job | Ce qu'elle expose |
|---|---|---|
| `data-exporter:9108` | `data-exporter` | `aquasave_kafka_up`, `aquasave_kafka_lag_messages` (lag lu dans les checkpoints Spark, et dans les offsets du groupe Kafka pour `payment_failures`), `aquasave_kafka_messages_total`, `aquasave_stream_checkpoint_timestamp_seconds` (absente pour `payment_failures`, qui n'a pas de checkpoint) |
| `spark-orders:9108`, `spark-alerts:9108`, `spark-payments:9108`, `payment-failures:9108`, `ingest-raw:9108`, `stage-events:9108` | `spark` | `aquasave_stream_input_rows_total`, `aquasave_stream_rejected_events_total`, `aquasave_stream_late_events_total`, `aquasave_stream_batch_duration_seconds`, `aquasave_stream_last_batch_timestamp_seconds` (libellé `stream`) |
| `dashboard-api:8000` | `dashboard-api` | `aquasave_http_requests_total` (par `method`, `route`, `status_class`), `aquasave_http_request_duration_seconds` (tes paliers), `aquasave_service_ready`, `aquasave_kpi_age_seconds` |

Preuve : `python data/validation/metriques/validate.py`. Sur 11 pannes (job des KPI, exporteur, API, Kafka), l'alerte part en 5,7 s au plus.

**Le réglage qui tient la cible de 10 s.** Ton `observability/prometheus/prometheus.yml` collecte tout en un seul job `aquasave`, toutes les 5 s avec un délai de 4 s, et évalue les règles toutes les 5 s. Le pire cas vaut alors 14 s : un conteneur arrêté sort du DNS de Docker, et la collecte attend son délai en entier. Mesuré sur les mêmes pannes avec ce réglage : jusqu'à 12,8 s, la cible manquée 2 fois sur 11. Pour la tenir, il faut `evaluation_interval: 1s` et, pour mes cibles, un job par famille avec `scrape_interval: 3s` et le délai de mon fichier. Tes cibles peuvent garder leur réglage si tu veux ; je ne touche pas à `observability/`.

**Les noms.** Passés à `aquasave_*` comme convenu en équipe. Mon API reprend tes familles HTTP : `aquasave_http_requests_total` avec `status_class`, `aquasave_http_request_duration_seconds` avec tes paliers, et `aquasave_service_ready` (1 si l'API lit la table des KPI dans le lake). Tes requêtes de l'onglet Observabilité la voient donc sans changement : il suffit d'ajouter la cible `dashboard-api:8000` à ton job.

**Les indicateurs par rôle** que je peux alimenter :

| Rôle | Indicateurs |
|---|---|
| admin | lag Kafka, état de Kafka, cibles en panne, durée des lots |
| analyst | âge du KPI, temps de réponse de l'API |
| logistics | lag de `inventory.events` et `logistics.events` (libellés `alerts_stock` et `warehouse_fill`), débit et durée des lots de ces deux requêtes, âge du KPI |

### 1.4 Les droits du lake

Tu proposes 4 identités et une validation « avant d'écrire les politiques ». Les politiques existent déjà : 9 comptes MinIO, un par étape du pipeline, chacun limité à ses zones. Le compte root ne sert plus qu'à créer les comptes. Détail dans `docs/adr/ADR-003-lakehouse-minio-delta.md` ; politiques dans `data/minio/policies/`.

| Ton identité | Mes comptes | Lecture | Écriture |
|---|---|---|---|
| Ingestion | `lake-ingest` | raw | raw, checkpoints |
| Traitements | `lake-staging`, `lake-curated`, `lake-streaming` | leur zone d'entrée | leur zone de sortie (staging, curated, ou les tables de flux de consumption) |
| Publication | `lake-curated`, `lake-features` | curated | des préfixes précis de consumption |
| API et lecture métier | `lake-api`, `analyst` | consumption (plus curated pour `analyst`) | aucune |
| (en plus) | `lake-exporter`, `lake-maintenance` | checkpoints ; tout | aucune ; tout (compaction, catalogue, purge) |

**Preuve :** `python data/validation/lake-acces/validate.py` essaie 9 comptes sur 19 chemins, soit 558 tentatives, toutes conformes (rejouée le 13/12 avec les tables des entrepôts, de la zone curated, des paiements et des sessions de panier) : lectures et écritures autorisées, refus de `raw` pour `lake-api`, refus d'écrire hors de son préfixe. La contre-épreuve, avec une politique volontairement élargie, trouve 5 écarts. Chaque jeu de données a son exposition et sa durée de conservation dans le catalogue de données.

---

## 2. Ce dont j'ai besoin de toi

| # | Besoin | Pourquoi | Ce que ça bloque |
|---|---|---|---|
| 2.1 | **Un JWT conforme à l'énoncé** : `sub`, `roles` (liste) et `exp` ; les 5 rôles admin, catalog_manager, analyst, logistics et service_account, plus `customer`, ajouté par l'enseignant ; une seule variable pour la clé dans `.env.example` (réglé le 16/12 : mon API lit `AQUASAVE_JWT_SECRET`, comme ta gateway) | Mon API exige `roles` sous forme de liste, comme l'énoncé. Tes jetons portent `role`, donc mon API répond 401. | Tout appel de l'interface vers mon API |
| 2.2 | **Les valeurs de `iss` et `aud`** si tu les gardes (`aquasave-gateway`, `aquasave-api`) | Un jeton qui contient `aud` est refusé par PyJWT si le service ne la vérifie pas. **Fait le 16/12** : mon API vérifie `iss` et `aud`. Un jeton signé à la main doit donc les porter. | Même chose |
| 2.3 | **Quatre routes dans la gateway**, vers `dashboard-api:8000` : `GET /v1/dashboard/summary`, `GET /v1/dashboard/alerts`, `GET /v1/dashboard/warehouses` et `GET /v1/recommendations`, avec les rôles du 1.1 et la transmission des paramètres de requête | Aujourd'hui, `/v1/{route}` répond 404 pour tout ce qui n'est pas dans `ROUTES` | Overview, Logistique et le bloc de recommandations |
| 2.4 | **L'onglet Overview** branché sur `/summary` et `/alerts` : chiffres du jour, graphique par heure, alertes, et l'âge de la donnée | L'énoncé : le jury vérifie que l'écran affiche les vraies données | La démo de l'onglet 1 |
| 2.5 | **Ton client de recommandations aligné** sur mon contrat (proposition du 1.2), ou un autre format décidé ensemble | Le format actuel ne lit pas ma réponse | Le bloc de recommandations |
| 2.6 | **Le catalogue lisible par un job batch** : l'URL GraphQL joignable depuis le réseau du compose ; la lecture de `products { product_id name description category attributes price_cents active }`, publique ou avec un jeton `service_account` ; des codes de catégorie stables | Pour ranger le statut des produits dans le lake (`consumption/reco/aquasave_catalog`), afin que mon API ne serve que des produits actifs | Les recommandations AquaSave (mon étape E6) |
| 2.7 | **Mes cibles et mes règles** dans ton Prometheus, avec leur réglage (1.3, sinon la cible de 10 s n'est pas garantie), et des panneaux Grafana : lag, débit, durée des lots, âge du KPI. | La santé du pipeline Kafka dans l'onglet 5, et deux indicateurs par rôle | La démo de l'onglet 5 et la mesure du lag devant le jury |
| 2.8 | **La validation du tableau des droits** (1.4), et le nom de la personne qui reçoit le compte `analyst` | C'est notre case commune « Sécuriser le Lakehouse » (C1.3) | La recette C1.3 |
| 2.9 | **Tes services dans le `docker-compose.yml` racine**, avec Prometheus et Grafana | Sans réseau commun, la gateway ne joint pas `dashboard-api`, et ton Prometheus ne joint pas mes cibles | 2.3, 2.6 et 2.7 |
| 2.10 | **Un seul catalogue de référence** | Ton seed (`services/catalog/seed.py`) a ses propres produits (1, 2, 3…) et catégories (« Detection », « Robinetterie », « Irrigation »). Celui d'Ameni (`data/seed/aquasave_catalog.json`) compte 24 produits, de 1001 à 1024, en 6 catégories en minuscules, et c'est celui que connaît Inventory. | Le lien entre catalogue, stock, événements et recommandations par `product_id` (étape 1 du plan d'équipe) |
| 2.11 | **L'onglet Logistique** branché sur `/warehouses` (taux et statut de chaque entrepôt, noms lus dans `GET /v1/warehouses` d'Ameni) et sur les alertes `saturation_proche` de `/alerts` | L'énoncé, onglet 4 : « Entrepôts et taux de remplissage en %. Statut : normal ou saturation proche » | La démo de l'onglet 4 et le test de recette T10 (« entrepôt > 90 % ») |
| 2.12 | **Publier les événements de panier dans `web.events`**, depuis l'interface ou un petit service derrière la gateway : `cart_updated` à chaque changement du panier et `checkout_started` au passage en caisse. Enveloppe commune (`event_id` UUID, `event_type`, `schema_version`, `event_time` UTC, `aggregate_id` = `session_id`, `correlation_id`), clé Kafka `session_id`. Contenu : `session_id`, `customer_id` (entier, `null` pour un visiteur), `items_count` (articles du panier après l'opération, entier positif ou nul) et `cart_total_cents` (valeur du panier après l'opération, en centimes) | L'énoncé : panier abandonné, « fenêtre de session de 30 min ». Aujourd'hui, rien ne publie dans `web.events` : l'alerte est prouvée sur mon producteur de test (`data/produce_web.py`, qui suit ce format) | L'alerte « panier abandonné » et le taux d'abandon sur les vrais paniers |
| 2.13 | **Le compte technique de mon API dans ta table des droits** : lecture seule de `GET /v1/inventory`, rien d'autre | Depuis le 16/12, mon API signe elle-même un jeton de 60 s avec la clé partagée, comme Commandes chez Ameni, sans passer par `/auth/token` : `sub: dashboard`, `roles: ["service_account"]`, `iss`, `aud`, `iat`, `exp`. Inventory l'accepte depuis `1dd0de0`, sur cette seule route | Plus rien côté service : reste à l'écrire dans ta table des droits, pour que la matrice de l'équipe soit complète |

---

## 3. Écarts avec le sujet, à regarder de ton côté

L'énoncé l'emporte sur nos autres documents. Ces points sont ceux que le jury peut vérifier. Pour chacun, il faut soit corriger, soit justifier le choix dans un ADR ou le dossier.

Ce qui est déjà conforme, pour mémoire : les 5 onglets, un JWT HS256 de 15 minutes, les 401, 403 et 429, l'index texte sur le nom et la description, l'archivage, la sauvegarde testée de MongoDB, Prometheus, Grafana et OpenTelemetry.

| # | Point | Ce que demande l'énoncé | Ce que fait ta branche | Impact |
|---|---|---|---|---|
| 3.1 | Champs du JWT | « JWT avec `sub`, `roles`, `exp` » (Authentification) | `role`, une chaîne unique | **Bloquant** : mon API et les trois services d'Ameni lisent `roles` depuis le 16/12, et ta gateway répond 401 au jeton commun dans la recette d'Ameni |
| 3.2 | Rôles | 5 rôles : admin, catalog_manager, analyst, logistics, service_account, avec la matrice des droits | `viewer`, `catalog_manager`, `order_operator`, `logistics_operator`, `payment_operator`, `orders_service` ; pas d'`admin`, d'`analyst` ni de `service_account` | **Fort** : la démo Auth demande « analyst fait `POST /v1/orders` → 403 ». Les services d'Ameni et mon API ont pris les rôles de l'énoncé le 16/12, et sa recette montre ce 403 en appelant Orders directement |
| 3.3 | Login et renouvellement | `POST /v1/auth/login`, JWT de 15 min **plus un jeton de renouvellement**, mots de passe en bcrypt ou argon2 | `POST /auth/token`, pas de jeton de renouvellement (« se reconnecter »), scrypt, comptes dans une variable d'environnement | Moyen. Le découpage prévoit un service Auth avec le schéma PostgreSQL `auth` (`users`, `roles`, `user_roles`), qu'Ameni a déjà créé. |
| 3.4 | Gateway | « API gateway (Kong, Traefik ou NGINX) » | Gateway écrite en FastAPI | Moyen : à justifier dans un ADR, ou à faire passer par l'un des trois |
| 3.5 | Conteneurs et démarrage | « Un Dockerfile par service, un seul docker-compose » ; « tout démarre avec une seule commande » | Pas de Dockerfile pour Catalog, la gateway ni l'interface ; lancement par Uvicorn et Vite ; supervision dans un second compose (`observability/compose.yml`) | **Fort** : c'est dans la checklist de soutenance, et ça bloque 2.9 |
| 3.6 | Statut du produit | « Champ `status` : active ou inactive » | `active: Boolean` | Faible à corriger, mais visible. Ameni utilise aussi `status`. |
| 3.7 | CRUD du catalogue | « créer, lire, modifier, archiver, supprimer » ; un produit déjà commandé est archivé, jamais supprimé | Pas de mutation de suppression | Moyen : la suppression d'un produit jamais commandé manque |
| 3.8 | `product_id` | « attribué par l'application, unique » | Saisi dans le formulaire (`ProductInput.product_id`) | Faible : à justifier ou à générer côté Catalog |
| 3.9 | Création du stock | « Création du stock liée au produit » | Pas encore, et tu l'as noté avec Ameni | Moyen : à décider avec elle |
| 3.10 | Lecture du catalogue | « API avec identification » ; dans la matrice, la lecture GraphQL est ouverte aux 5 rôles | Lecture publique sans jeton | Faible : à justifier pour une vitrine. Ça m'arrange pour 2.6, mais c'est à décider ensemble. |
| 3.11 | Version dans l'URL | « Version dans l'URL (`/v1`) », pour REST et GraphQL | `/graphql` | Faible : `/v1/graphql` suffirait |
| 3.12 | Journal des refus | « Chaque refus 401/403 est journalisé avec date, utilisateur, action » | `access_denied status=… scope=…`, sans l'utilisateur | Faible : ajouter `sub` quand il est connu |
| 3.13 | Arborescence | Découpage : `gateway/`, `ui/`, `services/catalog-service/`, `services/auth-service/` | `services/gateway/`, `frontend/`, `services/catalog/`, plus `tests/` et `main.py` à la racine | Faible pour le jury, mais à régler au moment de la fusion. La PR `chore/structure-depot` propose l'arborescence du découpage. |
| 3.14 | Noms des métriques | « Mêmes noms de métriques pour Prometheus » (découpage) | réglé : `aquasave_*` partout depuis le 12/12 | Aucun |

À la fusion, ta branche et la mienne n'entrent en conflit que sur `.env.example` et `.gitignore`.

---

## 4. Ordre proposé et validation finale

Les étapes s'enchaînent sans validation intermédiaire. Une fois les cinq faites, on fait **une seule validation commune** : on rejoue ensemble tous les tests du tableau, d'un seul tenant, sur le `docker-compose.yml` racine, et on note les résultats pour le dossier.

| Étape | Contenu | Test de la validation finale | Résultat attendu |
|---|---|---|---|
| 1. JWT et rôles | Champs et rôles de l'énoncé, une seule clé, `iss` et `aud` vérifiés des deux côtés (2.1, 2.2, 3.1, 3.2) | Un jeton émis par ta gateway, envoyé à mon API | analyst : 200 ; service_account : 403 ; sans jeton ou expiré : 401 |
| 2. Gateway, Overview et Logistique | Les quatre routes dans la gateway, les onglets Overview et Logistique branchés (2.3, 2.4, 2.9, 2.11) | Envoyer des commandes avec le producteur de test, puis regarder Overview ; envoyer des états d'entrepôts (`produce_stock.py --warehouses`), puis regarder Logistique | Les chiffres changent à l'écran en quelques secondes ; une alerte `pic_commandes` apparaît ; l'âge de la donnée s'affiche ; un entrepôt au-dessus de 90 % passe en « saturation proche » et son alerte apparaît |
| 3. Observabilité | Mes cibles et règles dans ton Prometheus, panneaux Grafana (2.7) | Arrêter `spark-orders` | La cible passe en panne dans Grafana en moins de 10 s, puis revient après redémarrage |
| 4. Droits du lake | Validation du tableau, compte `analyst` attribué (2.8) | Rejouer `data/validation/lake-acces/validate.py` ensemble | 423 tentatives conformes, et un refus montré en direct |
| 5. Recommandations | Client aligné (2.5), route dans la gateway (2.3) et catalogue de référence unique (2.10) ; pour les produits populaires, des commandes confirmées dans le lake | Afficher le bloc sur une fiche, puis archiver un produit recommandé | Quatre produits similaires s'affichent sur la fiche ; le produit archivé disparaît du bloc après la mise à jour du catalogue dans le lake ; un visiteur sans produit consulté voit les produits populaires |

Le préfixe des métriques est fait, et la vérification de `iss` et `aud` aussi, depuis le 16/12.
