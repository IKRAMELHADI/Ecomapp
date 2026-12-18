# AquaSave Paiement (FastAPI)

Simulateur de paiement en EUR, appelé par Commandes. Montants entiers en centimes : **jusqu'à 20 000 inclus acceptés, au-dessus refusés** (précision de l'enseignant : refus au-dessus de 200 €), y compris avec la carte de test acceptée. Aucun fournisseur bancaire n'est appelé. Le service utilise uniquement le rôle PostgreSQL `payments_service`.

## Organisation

```text
payments/
  main.py           application FastAPI et cycle de vie du pool PostgreSQL
  config.py         configuration lue dans l'environnement
  routers/          routes HTTP et réponses d'erreur
  schemas/          corps et réponses Pydantic stricts
  services/         simulation, idempotence, remboursement
  clients/          pool PostgreSQL
  repositories/     SQL paramétré, outbox
  models/           paiement persisté
  outbox_relay.py   publie l'outbox dans payments.events
  supervision.py    /health, /ready, /metrics
tests/              pytest sur un PostgreSQL temporaire
```

## Routes

Derrière Kong (`http://127.0.0.1:5190`), jeton obligatoire. Commandes appelle ces routes avec un compte technique (`service_account`) ; parmi les personnes, seul `admin` lit un paiement ([matrice des droits](../../docs/matrice-droits.md)).

| Route / situation | Réponse |
|---|---|
| `POST /v1/payments` avec `Idempotency-Key` | `201`, `status` à `succeeded` ou `failed` |
| Même clé, mêmes champs | `200`, même paiement, aucun nouvel effet |
| Même clé, montant ou commande différents | `409` |
| Second paiement accepté pour une commande déjà payée | `409` |
| `POST /v1/payments/{id}/refund` | remboursement d'un paiement accepté (annulation de commande) ; rejouable |
| `GET /v1/payments/{id}` | `200`, ou `404` |
| Corps, identifiant, devise ou clé invalide | `422` |
| PostgreSQL indisponible ou pool saturé | `503` |

Un refus est un résultat métier : `201` avec `status=failed` et `decline_reason` à `amount_exceeds_limit` (au-dessus de 200 €) ou `demo_declined` (carte de test `demo_card_declined`). Les erreurs suivent `application/problem+json`, sans SQL, trace, mot de passe ni valeur de clé.

Un seul paiement EUR accepté par commande, garanti par un index unique dans PostgreSQL. Chaque paiement écrit son événement (`payment_succeeded`, `payment_failed`, `payment_refunded`) dans l'outbox, dans la même transaction ; `payments-relay` le publie dans `payments.events`. Pool : 5 connexions, 3 s d'attente, 20 demandes en file ; délai de 3 s sur les requêtes et les verrous.

## Tests

```bash
docker pull postgres:16
pip install -r requirements-dev.txt
python -m pytest -q
```

Les tests créent un PostgreSQL 16 temporaire en mémoire, appliquent les scripts `00`, `03`, `05`, `06` et `09` de `database/postgres/` et se connectent avec le rôle technique. Ils couvrent les limites à 199,99 €, 200 € et 200,01 €, la carte de refus, les types JSON stricts, les doublons, les demandes concurrentes, l'isolation du rôle, les erreurs SQL et la reprise après saturation du pool. Aucun `.env` du projet n'est lu. Le remboursement est testé dans le parcours de Commandes (`services/orders-service/tests/test_checkout_saga.py`).
