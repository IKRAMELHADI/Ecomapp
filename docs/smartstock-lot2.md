# SmartStock — Lot 2

Ce lot complète le moteur d'allocation du Lot 1 avec des permissions par route, un scoring à six critères, une route de recommandation en lecture seule et la réservation automatique sans `warehouse_id`. Les contrats Kafka, la Saga Orders/Payments, l'idempotence, le Correlation ID et l'Outbox ne changent pas.

## 1. Permissions Inventory

`ServiceFilter` reconnaît le claim JWT singulier `role` et/ou la liste `roles`, ce qui couvre le contrat actuel du Dashboard et les jetons multi-rôles. Un jeton valide sans aucun rôle connu reçoit `401`; un rôle connu mais non autorisé reçoit `403`.

| Route et méthode | Rôles autorisés |
| --- | --- |
| `GET /v1/warehouses`, `GET /v1/inventory`, toutes les lectures `/v1/**` | `logistics_operator`, `orders_service`, `order_operator`, `analyst` |
| `POST /v1/inventory/allocation/recommend` | mêmes rôles que la lecture (`inventory:read`) |
| `POST /v1/warehouses`, `POST /v1/inventory`, `PUT /v1/inventory/{product_id}` | `logistics_operator` |
| `POST /v1/reservations`, `POST /v1/reservations/{id}/confirm`, `POST /v1/reservations/{id}/release` | `logistics_operator`, `orders_service` |

`customer`, `viewer`, `payment_operator`, `catalog_manager` et `data_service` sont refusés (`403`). `data_service` n'apparaît dans aucun contrat ou code Gateway existant : son accès reste volontairement fermé jusqu'à validation d'équipe. Toute autre route ou méthode est refusée par défaut.

Le scope OpenAPI de la recommandation est explicitement `inventory:read` malgré la méthode POST. `services/api_contract.py` conserve désormais un `x-required-scope` déjà déclaré au lieu de l'écraser par `service:write`.

## 2. Scoring SmartStock à six critères

Poids par défaut (`inventory.smartstock.weights.*`) :

| Critère | Poids | Justification |
| --- | ---: | --- |
| `availability` | `0.30` | Critère principal : privilégier l'entrepôt qui couvre le mieux la demande. |
| `capacity_headroom` | `0.15` | Éviter de saturer un entrepôt déjà proche de sa capacité. |
| `unreserved_ratio` | `0.15` | Préférer un stock largement disponible plutôt que fortement réservé. |
| `remaining_after_reservation` | `0.15` | Mesurer la marge restante après la quantité demandée. |
| `inter_warehouse_balance` | `0.10` | Répartir la pression entre entrepôts plutôt que concentrer les réservations. |
| `stockout_resilience` | `0.15` | Pénaliser un entrepôt qui passerait sous le seuil critique après allocation. |

Les poids sont normalisés (somme ramenée à 1) et doivent être finis, positifs ou nuls, avec une somme strictement positive. Le constructeur historique à trois paramètres reste disponible pour compatibilité et place les nouveaux poids à zéro.

Pour une quantité demandée `q`, un candidat `i` :

- `available_i = quantity_i - reserved_quantity_i`
- `remaining_i = available_i - q`
- `maxAvailable = max(available_i)` sur les candidats éligibles
- `maxRemaining = max(remaining_i)` sur les candidats éligibles
- `totalAvailable = Σ available_i` et `activeWarehouses = |{i : available_i > 0}|` sur toutes les lignes candidates d'entrée, y compris les exclues
- `criticalQuantity = criticalThreshold × q`, avec `criticalThreshold = inventory.smartstock.critical-threshold = 0.20` (doit être dans `[0, 1[`)

Scores élémentaires dans `[0, 1]` :

- `availability = available_i / maxAvailable`
- `capacity_headroom = clamp(freeCapacity_i / capacity_i)`
- `unreserved_ratio = clamp(available_i / q)`
- `remaining_after_reservation = remaining_i / maxRemaining`, ou `0` si `maxRemaining <= 0`
- `inter_warehouse_balance = clamp(1 - |available_i / totalAvailable - 1 / activeWarehouses|)`
- `stockout_resilience = clamp((remaining_i - criticalQuantity) / max(1, q - criticalQuantity))`

Le score final est la somme pondérée des six critères. `score_breakdown` expose la contribution `poids × score` de chacun ; `criteria` expose les scores normalisés.

Niveaux de risque d'un candidat éligible, pour le ratio `remaining_i / q` :

- `CRITICAL` si `q <= 0` ou `remaining_i <= criticalQuantity`
- `HIGH` si le ratio est `<= min(1, 2 × criticalThreshold)`
- `MEDIUM` si le ratio est `<= 0.5`
- `LOW` sinon

Les stratégies `FIRST_FIT` et `MAX_AVAILABLE` conservent leur logique et utilisent le même contrôle de seuil critique pour la sélection.

## 3. API de recommandation

`POST /v1/inventory/allocation/recommend` ne modifie ni ne réserve aucun stock.

```json
{"product_id": 101, "quantity": 5, "strategy": "smartstock"}
```

- `product_id`, `quantity` : requis, entiers positifs.
- `strategy` : optionnel, `FIRST_FIT`, `MAX_AVAILABLE` ou `SMARTSTOCK` (défaut), insensible à la casse et aux espaces. Vide ou invalide -> `400`.
- Champs inconnus, valeurs non entières ou hors `int32` -> `400`.

Réponse `200` :

- `recommended_warehouse_id`, `score`, `available_before`, `available_after`, `risk_level`, `score_breakdown` : sélection courante, `null` si aucun entrepôt n'est éligible.
- `strategy` : stratégie effectivement utilisée.
- `candidates` : entrepôts éligibles classés avec `rank`, stocks, capacité, `criteria`, `score`, `risk_level`, `score_breakdown`.
- `excluded_candidates` : entrepôts exclus avec `exclusion_reason` (`NO_AVAILABLE_STOCK` ou `INSUFFICIENT_AVAILABLE`) ; leurs `criteria`, `score`, `risk_level` et `score_breakdown` peuvent être `null`.

## 4. Réservation automatique

`POST /v1/reservations` accepte désormais `warehouse_id` absent ou `null`. Les champs `order_id`, `product_id`, `quantity` et l'en-tête `Idempotency-Key` restent obligatoires.

### Fonctionnement

1. Sans `warehouse_id`, la transaction verrouille toutes les lignes du produit avec `SELECT ... FROM inventory.stock WHERE product_id = ? ORDER BY warehouse_id FOR UPDATE`.
2. Aucune ligne -> `404`.
3. La stratégie `SMARTSTOCK` choisit un entrepôt éligible. Aucun entrepôt ne couvre la quantité -> `409` avec le message `Stock disponible insuffisant.`.
4. La réservation met à jour `reserved_quantity` dans la même transaction ; un échec annule aussi la clé d'idempotence, qui peut être rejouée.
5. Avec un `warehouse_id` explicite, le comportement existant est conservé.

Le verrouillage ordonné par `warehouse_id` sérialise les demandes concurrentes d'un même produit et évite toute survente : la somme des réservations ne dépasse jamais le stock disponible.

### Idempotence

- Même clé et mêmes champs, `warehouse_id` absent/null -> renvoie la réservation existante (`200`) sans nouvel effet, même si l'entrepôt auto-sélectionné est désormais différent.
- `warehouse_id` explicite identique à la réservation existante -> `200`.
- `warehouse_id` explicite différent, ou tout autre champ modifié -> `409`.

### Proposition de contrat Orders/Gateway

Inventory est compatible sans changement : Orders peut continuer à envoyer `warehouse_id`. Pour bénéficier de la sélection automatique, le schéma `POST /v1/orders` côté Orders/Gateway pourrait rendre `warehouse_id` optionnel :

```json
{"customer_id": 1, "product_id": 101, "quantity": 2, "unit_price_cents": 790, "currency": "EUR"}
```

Orders transmettrait alors la réservation sans `warehouse_id` (ou avec `null`). La réponse `OrderResponse` continue d'exposer la réservation créée, donc l'entrepôt réellement choisi reste lisible via Inventory. Cette évolution de contrat Orders/Gateway n'est pas appliquée dans ce lot et nécessite la validation des équipes concernées.

## 5. Vérification

Exécuté avec succès :

- `cd services/inventory; $env:OUTBOX_ENABLED="false"; .\mvnw.cmd -B -ntp verify` : 142 tests, 0 échec (dont 14 tests unitaires et 128 tests d'intégration Testcontainers PostgreSQL).
- `contracts/.venv/Scripts/python.exe scripts/export_openapi.py` : 3 contrats OpenAPI valides publiés.
- `contracts/.venv/Scripts/python.exe -m unittest contracts.test_openapi -v` : 11 tests OK.

Les tests d'intégration couvrent la matrice permissions, la recommandation (classement, breakdown, stratégies, aucune sélection, validation sans écriture), la réservation automatique (sélection, replay, rollback de clé, concurrence sans survente) et les cas d'erreur existants.
