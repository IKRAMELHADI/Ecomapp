# AquaSave Commandes (Django)

Seul service qui en appelle d'autres. Pour chaque commande, il vérifie le prix et l'état du produit auprès du Catalogue, réserve le stock auprès de Stock, fait encaisser Paiement, puis confirme la réservation ou la rend (Saga). Montants en centimes, EUR uniquement.

## Organisation

```text
orders/
  routers/        routes Django, contrat OpenAPI, format d'erreur problem+json
  schemas/        entrées et sorties validées par Pydantic
  services/       checkout.py (Saga, idempotence, reprise), cart.py (panier multi-produits)
  clients/        appels à Catalogue, Stock, Paiement et Auth (délais, circuit breaker, bulkhead), pool PostgreSQL
  repositories/   SQL paramétré sur le schéma orders
  models/         état persisté du parcours
  expiry.py       rend le stock des commandes restées sans paiement
  outbox_relay.py publie l'outbox dans orders.events
  supervision.py  /health, /ready, /metrics
tests/            pytest avec PostgreSQL, MongoDB, Stock, Paiement et Catalogue réels
```

Django gère HTTP ; l'accès aux tables passe par psycopg pour garder la clé composée `(order_id, order_created_at)` et le partitionnement. Le schéma vient des scripts `database/postgres/`, appliqués au premier démarrage de `market-postgres` ; aucune migration Django.

## Routes

Derrière Kong (`http://127.0.0.1:5190`). Les droits par rôle, relevés route par route, sont dans la [matrice des droits](../../docs/matrice-droits.md).

| Route | Rôle |
|---|---|
| `POST /v1/customers` | inscription d'un client (crée aussi son compte dans Auth) |
| `POST /v1/orders` avec `Idempotency-Key` | créer une commande ou un panier ; `X-Checkout-Mode: deferred` laisse la commande en attente de paiement |
| `POST /v1/orders/{id}/pay`, `/cancel` | payer une commande en attente, annuler (remboursement et stock rendu) |
| `GET /v1/orders`, `GET /v1/orders/{id}` | liste paginée par curseur et détail ; un client ne voit que les siennes |
| `POST /v1/orders/{id}/status` | `admin` : préparation, expédition, en livraison, livrée |
| `GET /v1/orders/{id}/timeline` | `admin` : étapes de la Saga |
| `GET /v1/availability/{product_id}` | disponibilité affichée en boutique (en stock, stock faible, rupture) |

| Situation | Réponse |
|---|---|
| Nouvelle commande | `201`, `status` à `paid` ou `payment_failed` |
| Même clé, même corps | `200`, même commande, aucun nouvel effet |
| Même clé, corps différent | `409` |
| Prix différent de celui du Catalogue, stock insuffisant | `409` ; aucun paiement |
| Dépendance indisponible ou circuit ouvert | `503` avec `Retry-After` ; rejouer avec la même clé |

## Saga et résilience

Étapes persistées : `created → reserved → payment_succeeded → confirmed`, ou `created → reserved → payment_failed → released`. Si le paiement est refusé (au-dessus de 200 € ou carte de refus), la réservation est rendue et la commande passe en `payment_failed`. Tant qu'un paiement peut avoir été accepté, le stock n'est pas libéré : la demande rejouée récupère le résultat par la même clé de paiement. `orders-expiry` rend le stock des commandes sans paiement après 15 minutes (`ORDERS_PAYMENT_TIMEOUT_MINUTES`).

Appels sortants : délais de 1 s à la connexion et de 3 s en lecture, deux tentatives au plus (les écritures portent une clé d'idempotence), bulkhead de 5 appels par dépendance. Le circuit s'ouvre après 3 échecs consécutifs, pour 5 s, puis laisse passer une sonde. Chaque ouverture est journalisée et visible dans Prometheus (`aquasave_circuit_breaker_open`) et dans le panneau Grafana « Circuit breaker de Commandes ». Pool PostgreSQL : 5 connexions, 20 demandes en attente, 3 s.

Chaque étape écrit son événement dans l'outbox, dans la même transaction ; `orders-relay` le publie dans `orders.events`.

## Tests

Prérequis : Docker (images `postgres:16` et `mongo:8`), JDK 21 et le JAR de Stock construit (`services/stock-service`, `mvnw -B package`), l'environnement du Catalogue dans `../catalog-service/.venv` (ses versions de dépendances diffèrent de celles de Paiement).

```bash
python -m venv ../catalog-service/.venv
../catalog-service/.venv/bin/pip install -r ../catalog-service/requirements.txt
pip install -r requirements-dev.txt
python -m pytest -q
```

Les tests démarrent leurs propres PostgreSQL et MongoDB temporaires, appliquent les scripts `database/postgres/`, lancent Stock, Paiement et Catalogue sur des ports libres, puis vérifient les écritures en base : achat accepté, refus et stock rendu, demandes rejouées et concurrentes, panier multi-produits, expiration, pannes de Stock et de Paiement avec reprise.

Sur la plateforme démarrée, `python ci/parcours.py` (depuis la racine) rejoue le parcours de commande à travers Kong.
