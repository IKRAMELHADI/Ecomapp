# Gateway et sécurité AquaSave

## Démarrage local

Les ports par défaut sont 8080 pour la Gateway et 8000 pour Catalog. Lire le catalogue
reste public. Les mutations exigent un compte `catalog_manager`.

Depuis la racine d'Ecomapp, installer les dépendances dans le virtualenv existant.

```bash
source .venv/bin/activate
python -m pip install -r services/gateway/requirements.txt
openssl rand -hex 32
python -m services.gateway.password
```

La première commande de génération produit une clé de signature. La seconde demande le
mot de passe du compte et renvoie un vérificateur scrypt. Ajouter les valeurs générées
dans le fichier local `.env` ignoré par Git, en conservant la configuration MongoDB
existante. Utiliser un vérificateur distinct pour chaque compte humain ou technique.

```dotenv
AQUASAVE_JWT_SECRET='REMPLACER_PAR_LA_CLE_GENEREE'
AQUASAVE_ACCOUNTS='{"ikram":{"role":"catalog_manager","password":"REMPLACER_PAR_LE_VERIFICATEUR"}}'
```

Dans chacun des deux terminaux Python, charger l'environnement.

```bash
source .venv/bin/activate
set -a
source .env
set +a
```

```bash
# Terminal Catalog
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --no-proxy-headers

# Terminal Gateway
python -m uvicorn services.gateway.app:app --host 127.0.0.1 --port 8080 --no-proxy-headers

# Terminal frontend
cd frontend
npm ci
npm run dev
```

La lecture du catalogue se vérifie dans [AquaSave](http://127.0.0.1:5173/). Ouvrir
**Se connecter** pour tester la création, la modification et l'archivage. L'interface
conserve le jeton en mémoire. Après l'expiration ou un rechargement, se reconnecter.
En déploiement, utiliser HTTPS, une clé injectée par le déploiement et des services
amont accessibles uniquement sur le réseau interne. La clé HS256 est partagée entre
Catalog et la Gateway. Les services tiers doivent convenir séparément de leur
mécanisme de validation avant d'être exposés.

## Contrat HTTP et rôles

`POST /auth/token` accepte un objet JSON avec `username` et `password`. La réponse
contient `access_token`, `token_type`, `expires_in` et `role`. Envoyer le jeton via
`Authorization: Bearer <jeton>`. La Gateway et Catalog vérifient la signature HS256,
l'émetteur `aquasave-gateway`, l'audience `aquasave-api`, le sujet, le rôle et la
fenêtre de validité de 15 minutes. Le renouvellement passe par une nouvelle
authentification.

| Route | Autorisation | Destination |
| --- | --- | --- |
| `GET /health` | Publique, état du processus Gateway | Gateway |
| `GET /metrics` | Scrape Prometheus sur le réseau local de démonstration | Gateway |
| `GET /observability/summary` | Résumé agrégé public | Gateway, via Prometheus |
| `POST /assistant/shopping` | Lecture publique, quota assistant | Gateway, via Catalog |
| `POST /auth/token` | Identifiants du compte | Gateway |
| `GET /graphql`, requête `POST /graphql` | Lecture publique. Un jeton fourni doit être valide. | Catalog |
| Mutation `POST /graphql` | `catalog_manager` | Catalog |
| `GET /v1/orders`, `GET /v1/orders/{id}`, `POST /v1/orders` | `order_operator` | Orders |
| `GET /v1/warehouses`, `GET /v1/inventory/{product_id}` | `logistics_operator`, `orders_service` | Inventory |
| `POST /v1/reservations`, `POST /v1/reservations/{id}/release` | `logistics_operator`, `orders_service` | Inventory |
| `GET /v1/payments/{id}` | `payment_operator` | Payments |
| `POST /v1/payments` | `payment_operator`, `orders_service` | Payments |

Le rôle `viewer` sert à tester un compte authentifié avec accès en lecture publique.
Le compte technique `orders_service` peut consulter et réserver le stock et soumettre
un paiement. Il ne peut ni consulter les commandes ou les paiements, ni modifier le
catalogue. Les périmètres REST sont des contrats d'intégration à valider avec Ameni.
Les opérations de Catalog utilisent le même contrôle dans la Gateway et dans le service.
Les services REST devront vérifier leurs propres permissions à leur point d'entrée.
Les fichiers Orders, Inventory et Payments sont hors de ce lot.

La Gateway transmet les paramètres de requête, le corps et les en-têtes
`Authorization`, `Accept`, `Content-Type` et `Idempotency-Key` aux seules routes
déclarées. Configurer les destinations avec `CATALOG_API_URL`, `ORDERS_API_URL`,
`INVENTORY_API_URL` et `PAYMENTS_API_URL`. Par défaut, elles pointent vers
`127.0.0.1` sur les ports 8000 à 8003. Un service injoignable produit une réponse
502, un délai dépassé une réponse 504.

## Quotas et erreurs

Chaque adresse IP a deux compteurs indépendants dans la Gateway. Le quota API
partagé par `/graphql`, `/v1/*` et `/observability/summary` est de 120 requêtes par fenêtre de 60 secondes.
Le quota de `/auth/token` est de 10 tentatives par fenêtre de 60 secondes, succès
et échecs compris. Régler `GATEWAY_API_LIMIT`, `GATEWAY_LOGIN_LIMIT` et
`GATEWAY_WINDOW_SECONDS` dans l'environnement avant de démarrer. Les fenêtres sont
fixes et les compteurs sont en mémoire. Lancer un seul worker pour la démo. Avec un
proxy commun, le quota s'applique à l'IP vue par la Gateway. Configurer la confiance
dans un proxy frontal avant de déployer un quota par client derrière celui-ci.

| Statut | Situation |
| --- | --- |
| 401 | Jeton absent sur une route protégée, signature invalide, expiration ou identifiants incorrects |
| 403 | Jeton valide avec un rôle qui ne possède pas la permission |
| 429 | Quota dépassé, délai de reprise indiqué en secondes dans `Retry-After` |

Les refus et les erreurs amont sont journalisés sans enregistrer le contenu des
jetons ni des mots de passe. La Gateway et Catalog acceptent une seule opération
GraphQL HTTP par requête et les mutations uniquement via un POST JSON.

## Tests

```bash
python -m unittest discover -s tests -v
CATALOG_TEST_MONGO=1 python -m unittest discover -s tests -v
cd frontend
npm test
npm run build
```

Les tests couvrent les 401, 403 et 429, les signatures et expirations JWT, la sélection
de l'opération GraphQL, les permissions du compte technique et la transmission correcte
des routes REST à des services simulés. Le mode MongoDB lance Catalog sur un port local
libre et vérifie aussi qu'un appel direct sans droit ne crée aucun produit.

Le [guide Assistant d’achat](shopping-assistant.md) décrit le quota indépendant
de `/assistant/shopping` et la configuration serveur du modèle.
