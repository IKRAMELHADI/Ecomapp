# Matrice des droits

Rôles de l'énoncé, plus `customer` (précision de l'enseignant : un client se connecte pour commander et lire ses propres commandes). Codes relevés le 17/12 à travers la gateway, plateforme démarrée, un jeton par rôle.

Lecture : 200 ou 422 = accès autorisé (422 : la requête de test avait un corps vide, refusé par la validation après le contrôle du rôle) ; 403 = rôle refusé par le service ; 401 = jeton absent, refusé par Kong.

| Route | admin | catalog_manager | analyst | logistics | customer | sans jeton |
|---|---|---|---|---|---|---|
| `GET /v1/orders` | 200 | 403 | 200 | 200 | 200, ses commandes seulement | 401 |
| `POST /v1/orders` | 422 | 403 | 403 | 403 | 422 | 401 |
| `POST /v1/orders/{id}/status` | 200 | 403 | 403 | 403 | 403 | 401 |
| `GET /v1/warehouses` | 200 | 403 | 200 | 200 | 403 | 401 |
| `GET /v1/inventory` | 200 | 200 | 200 | 200 | 403 | 401 |
| `GET /v1/payments/{id}` | 200 | 403 | 403 | 403 | 403 | 401 |
| `GET /v1/dashboard/summary` | 200 | 200 | 200 | 200 | 403 | 401 |
| `GET /v1/dashboard/alerts` | 200 | 200 | 200 | 200 | 403 | 401 |
| `GET /v1/dashboard/warehouses` | 200 | 403 | 200 | 200 | 403 | 401 |
| `GET /v1/dashboard/services` | 200 | 403 | 403 | 403 | 403 | 401 |
| `POST /v1/admin/users` | 422 | 403 | 403 | 403 | 403 | 401 |
| GraphQL, mutation `updateProduct` | 200 | 200 | 403 | 403 | 403 | 401 |

Routes ouvertes à tous, sans jeton : lecture GraphQL du catalogue, `GET /v1/recommendations`, connexion, inscription (`POST /v1/customers`), assistant d'achat, clics (`POST /v1/events/web`, le client est pris dans le jeton s'il y en a un, jamais dans le corps).

Comptes techniques (`service_account`) : Commandes appelle Stock (réservation, confirmation, libération), Paiement et Auth (création du compte client) avec un jeton de service à droits limités ; ces routes ne sont pas proposées aux personnes.

Rejouer : `python ci/parcours.py` vérifie les cas 401 et 403 du parcours ; la matrice complète se relève route par route avec un jeton par compte de démonstration (mot de passe `AQUASAVE_DEMO_PASSWORD` dans `.env`).
