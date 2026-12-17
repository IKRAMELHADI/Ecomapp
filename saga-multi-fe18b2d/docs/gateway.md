# Gateway Kong

La gateway est un Kong 3.9 sans base de données : toute sa configuration est dans `gateway/kong.yml`. Le conteneur `market-gateway` injecte au démarrage la clé `AQUASAVE_JWT_SECRET` de `.env` (`gateway/entrypoint.sh`) ; l'interface (`market-ui`) lui transmet toutes les requêtes d'API. Choix et compromis : [ADR-004](adr/ADR-004-gateway-api-authentification.md).

## Contrôles

| Contrôle | Où | Réponse |
|---|---|---|
| Jeton absent, mal signé ou expiré | Kong, plugin `jwt` (émetteur `aquasave-auth`, durée maximale 900 s) | 401 |
| Rôle insuffisant | chaque service | 403 |
| Quota dépassé | Kong, plugin `rate-limiting`, compté par adresse IP | 429 avec `Retry-After` |

## Routes

| Chemins | Service | Jeton | Quota par minute |
|---|---|---|---|
| `POST /v1/auth/login`, `/refresh`, `/logout` | Auth | non | 10 |
| `GET /v1/auth/me`, `POST /v1/admin/users`, `/v1/admin/roles` | Auth | oui | 120 |
| `POST /v1/customers` (inscription) | Commandes | non | 10 |
| `/v1/orders`, `/v1/orders/{id}`, `/v1/orders/{id}/status` | Commandes | oui | 120 |
| `/v1/warehouses`, `/v1/inventory`, `/v1/reservations` | Stock | oui | 120 |
| `/v1/payments` | Paiement | oui | 120 |
| `/v1/dashboard/summary`, `alerts`, `warehouses`, `services` | API Dashboard | oui | 120 |
| `GET /v1/recommendations` | API Dashboard | non | 120 |
| `POST /v1/events/web` | Collecteur de clics | non | 60 |
| `/graphql`, `/v1/graphql` | Catalogue (le service refuse les mutations sans `catalog_manager` ou `admin`) | non | 120 |
| `POST /assistant/shopping` | Catalogue | non | 12 |

Toute autre route répond 404 : Kong ne transmet que les chemins déclarés.

## Vérifier

```bash
bash ci/config.sh                                    # la configuration est valide (kong config parse)
curl -i http://127.0.0.1:5190/v1/orders              # 401 sans jeton
for i in $(seq 11); do curl -s -o /dev/null -w "%{http_code} " -X POST http://127.0.0.1:5190/v1/auth/login \
  -H 'Content-Type: application/json' -d '{"username":"x","password":"y"}'; done   # 401 x10 puis 429
python ci/parcours.py                                # 401, 403 et parcours de commande complet
```

Kong publie ses métriques sur son port d'état (`gateway:8100/metrics`, collecté par Prometheus) et envoie ses traces au collecteur OpenTelemetry, visibles dans Jaeger sous `aquasave-gateway`.
