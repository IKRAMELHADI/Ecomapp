# AquaSave — Contrats d’intégration à valider en équipe

La lecture des contrats et de la liste de routage a été effectuée dans Ecomapp. Le
catalogue et la supervision de Catalog et de la Gateway sont opérationnels. Les trois
fichiers OpenAPI décrivent des routes REST et des codes de réponse, avec des modèles de
corps encore à définir. Les champs et scénarios proposés ci-dessous sont des besoins
d’intégration. Ils ne représentent pas des réponses observées.

## Ameni, commandes, stock et paiements

### Routes déclarées et routage actuel

| Service | Méthode et route OpenAPI | Réponse documentée | Permission Gateway actuelle |
| --- | --- | --- | --- |
| Orders | `GET /v1/orders` | 200 | `orders:read` |
| Orders | `POST /v1/orders` | 201, 400 | `orders:write` |
| Orders | `GET /v1/orders/{id}` | 200, 404 | `orders:read` |
| Inventory | `GET /v1/warehouses` | 200 | `inventory:read` |
| Inventory | `GET /v1/inventory/{product_id}` | 200, 404 | `inventory:read` |
| Inventory | `POST /v1/reservations` | 201, 409 | `inventory:write` |
| Inventory | `POST /v1/reservations/{id}/release` | 200, 404 | `inventory:write` |
| Payments | `POST /v1/payments` | 201, 400, 409 | `payments:write` |
| Payments | `GET /v1/payments/{id}` | 200, 404 | `payments:read` |

La Gateway monte Orders, Inventory et Payments sur les ports locaux 8001, 8002 et
8003 respectivement, avec `ORDERS_API_URL`, `INVENTORY_API_URL` et
`PAYMENTS_API_URL` pour changer les destinations. Le routage a été testé avec des
services simulés. Le paramètre de consultation d’un paiement est **entier dans
OpenAPI** et **de forme UUID dans la Gateway**. Choisir le type déployé, puis
aligner les deux et tester un identifiant valide et un format refusé. La
répartition mentionne aussi `PUT /v1/inventory/{id}`, absente du contrat Inventory
et de la Gateway. Valider si cette route sert au stock initial, à un ajustement
ou si une autre interface est retenue.
[Orders](../contracts/openapi/orders.yaml) · [Inventory](../contracts/openapi/inventory.yaml) · [Payments](../contracts/openapi/payments.yaml) · [Routage](../services/gateway/app.py)

### Champs nécessaires aux interfaces

| Écran | Réponses à contractualiser avec Ameni |
| --- | --- |
| Orders, liste | Identifiant stable de commande, statut, date de création, total en centimes et devise ou convention de devise. Décider du tri, de la pagination, des filtres et de la représentation d’une liste vide. |
| Orders, détail | Même résumé, plus les lignes avec `product_id`, quantité et prix unitaire en centimes. Décider si l’état de paiement est inclus dans la synthèse Orders et quelles données client peuvent être affichées. |
| Orders, création | Corps de création, réponse 201, règles de calcul du total, statut initial, comportement de rejeu avec `Idempotency-Key` et erreurs que le client peut afficher. |
| Logistics, entrepôts | Identifiant, libellé et statut si pertinent. Convenir de l’enveloppe de liste et des éventuels filtres. |
| Logistics, stock | Par produit et entrepôt, définir disponibilité, quantité réservée et quantité physique ou sa règle de calcul. Décider comment distinguer stock zéro et ligne inconnue. Prévoir une liste filtrable et paginée si l’écran doit couvrir plusieurs produits ou entrepôts. `GET /v1/inventory/{product_id}` couvre aujourd’hui la consultation d’un produit. |
| Payments, liaison | Fixer le type de l’identifiant et le lien à `order_id`. Définir les statuts, le montant, la devise et le comportement de rejeu. Confirmer avec Ameni la règle de simulation au-delà de 200 € citée dans la répartition ou documenter l’écart. Le navigateur peut utiliser la synthèse Orders si le détail Payments reste réservé au rôle de paiement. |

Catalog conserve `product_id` comme chaîne décimale dans les réponses GraphQL et
Orders utilise `BIGINT` en SQL. Pour les réponses destinées à JavaScript, valider une
représentation sans perte de précision pour les identifiants et montants 64 bits.
Le contrat Inventory déclare actuellement un entier dans le chemin. Les valeurs de
statut du SQL Orders existant constituent une référence à confirmer avec Ameni
avant de figer les libellés, les transitions et le schéma HTTP.
[SQL Orders](../databases/postgres/001_init.sql) · [Contrat Catalog](../contracts/graphql/catalog.graphql)

### Autorisations et exploitation

| Rôle Gateway existant | Périmètre actuel |
| --- | --- |
| `order_operator` | Lecture et création Orders |
| `logistics_operator` | Lecture Inventory et écriture des réservations |
| `payment_operator` | Lecture et écriture Payments |
| `orders_service` | Lecture Inventory, écriture des réservations et soumission d’un paiement |
| `catalog_manager` | Mutations du catalogue |
| `viewer` | Lecture publique du catalogue |

Valider les droits en lecture seule et leur éventuelle restriction par client,
commande ou entrepôt, ainsi que l’accès aux futurs KPI. La Gateway transmet le jeton
et `Idempotency-Key`. Harmoniser avec Ameni la vérification à l’entrée des services,
l’émetteur, l’audience, les scopes, l’isolement des rôles SQL et les réponses 401, 403
et 429 dans les contrats. Le JWT actuel utilise HS256 et expire après 15 minutes.
Convenir de la distribution ou d’un changement du mécanisme de validation avant de
partager des clés avec d’autres services. [Matrice et paramètres actuels](gateway.md)

Pour chaque service, convenir d’un `GET /health` de disponibilité avec HTTP 200 ou
503 et d’un `GET /metrics` accessible à Prometheus sur le réseau de supervision. La
readiness doit couvrir les dépendances réellement nécessaires au service. Réutiliser
les familles `aquasave_http_requests_total` par classe HTTP,
`aquasave_http_request_duration_seconds` et `aquasave_service_ready`, ou documenter
leur correspondance. Ajouter les cibles au scrape, étendre les sélecteurs du résumé
Gateway, du tableau de bord et de l’alerte, et propager `traceparent` pour les traces
HTTP. Garder les identifiants produit et commande hors des labels de métriques.
[Supervision actuelle](observability.md) · [Résumé Gateway](../services/gateway/observability.py)

### Stock initial lors de la création d’un produit

`createProduct` écrit actuellement dans MongoDB. Aucun endpoint de provisionnement
du stock n’est déclaré dans le contrat Inventory présent. Choisir ensemble un appel
REST idempotent vers Inventory ou un événement après création. Dans les deux cas,
définir le `product_id`, l’entrepôt de référence, la quantité initiale métier, la clé
de déduplication et la reprise après indisponibilité. Une écriture MongoDB et une
écriture Inventory constituent deux étapes distinctes. Décider ce que l’interface
affiche entre ces étapes et comment identifier puis rattraper un produit sans stock.
En cas de REST, définir une permission technique dédiée au provisionnement plutôt
que réutiliser celle des réservations. En cas d’événement, confier le transport et la
consommation à leurs propriétaires. Définir le comportement de l’archivage pour
préserver les réservations et l’historique.

**Tests à réaliser ensemble.**

1. Vérifier les corps OpenAPI réels pour liste vide, détail, pagination, erreurs
   métier, identifiant 64 bits et paiement selon le type d’identifiant retenu.
2. Exécuter un parcours de commande nominal et un paiement refusé. Vérifier la
   réservation, la libération, le statut exposé à Orders et le rejeu sans doublon.
3. Vérifier les rôles depuis le navigateur, la Gateway et directement sur chaque
   service. Tester un compte technique utilisant une route qui lui est interdite.
4. Créer un produit et retrouver une seule ligne Inventory après rejeu. Simuler
   Inventory indisponible, puis vérifier le rattrapage et le comportement lors
   de l’archivage.
5. Vérifier les cibles Prometheus, un 503 de readiness, le rétablissement et la
   continuité des traces après ajout de chaque service.

## Idriss, Overview, recommandations et plateforme data

| Sujet | Interface attendue et décision à valider |
| --- | --- |
| KPI d’Overview | `GET /v1/dashboard/summary` est la route proposée dans la répartition des tâches. Aucune route Gateway ni réponse effective correspondante n’est disponible dans ce dépôt. Décider des KPI et unités, de la période et du fuseau, des filtres, de l’instant de calcul et de la fraîcheur ou de l’absence de données. Associer une devise aux montants et distinguer un zéro mesuré d’une donnée indisponible. Valider le rôle de consultation et l’URL amont avec Idriss et Ameni avant d’ajouter la route. |
| Recommandations | Le client propose `GET` avec un corps JSON de réponse contenant `product_ids`, tableau ordonné de chaînes décimales positives 64 bits. Il déduplique, limite à six candidats puis vérifie leurs fiches et leur statut actif via Catalog. Valider avec Ameni et Idriss la route, le contexte de recommandation et son éventuelle personnalisation, les droits et la sémantique d’un classement vide. Le client actuel demande une liste générale. [Contrat proposé](recommendations.md) |
| Kafka | Convenir de l’exporter et des noms des séries pour le lag par groupe consommateur et topic, le débit d’entrée et de consommation, ainsi que les erreurs ou indisponibilités. Documenter les unités, les labels, la fréquence et les seuils d’alerte. |
| Spark | Exposer le débit d’entrée et traité, la durée des micro-lots, la fraîcheur entre l’événement et le KPI et les échecs du traitement. Préciser le calcul et la source des mesures de retard, le checkpoint utilisé pour la reprise et la cible de scrape. |
| Lakehouse | Établir la matrice des permissions par identité et zone `raw`, `staging`, `curated` et `consumption`. Décider des lectures, écritures et listings autorisés par préfixe, des données exposables, de la rétention et de la traçabilité. Minimiser les données en zone de consommation et utiliser des comptes distincts pour ingestion, traitements et lecture. |

Pour la recette Lakehouse, faire valider cette répartition de principe avant
d’écrire les politiques. Les droits de listing doivent être cadrés par préfixe.

| Identité proposée | Accès à vérifier |
| --- | --- |
| Ingestion | Écriture dans les préfixes assignés de `raw`. Vérifier le refus d’écriture dans `curated` et `consumption`. |
| Traitements | Lecture des entrées autorisées et écriture des sorties de leur étape dans `staging` ou `curated`. Vérifier le refus hors des préfixes du traitement. |
| Publication | Lecture des jeux approuvés en `curated` et écriture dans `consumption`. Vérifier l’exclusion des données non exposables. |
| API et lecture métier | Lecture des jeux approuvés dans `consumption`. Vérifier le refus de lecture et de listing de `raw` et d’écriture dans les zones. |

**Tests à réaliser ensemble.**

1. Charger la vraie API Overview depuis la Gateway et comparer les KPI d’une
   période avec les données de référence. Tester une période vide, une mesure
   périmée et le refus d’un rôle sans permission.
2. Tester un classement réel, une liste vide, un délai dépassé et l’exclusion
   d’un produit archivé après calcul du classement. Comparer les recommandations
   affichées avec l’ordre de la réponse.
3. Sur un environnement d’intégration dédié, vérifier le scrape, la montée du
   lag pendant un ralentissement contrôlé, la reprise depuis le checkpoint et
   l’actualisation de la fraîcheur après reprise.
4. Avec des objets de test dans les zones convenues, démontrer une lecture et une
   écriture autorisées selon la matrice. Vérifier le refus d’une identité de
   consommation sur les zones brutes et sur une écriture hors périmètre. Consigner
   le résultat d’audit sans clé ni donnée métier.

## Vérification de la partie Ikram

Le [guide Gateway](gateway.md) couvre les comptes locaux et le lancement. Le
[guide d’observabilité](observability.md) couvre Compose et les règles. Le
[guide de sauvegarde](catalog-backup.md) couvre la restauration isolée. Depuis la
racine, préparer un environnement Python et un fichier `.env` local à partir de
l’exemple, avec les identifiants approuvés pour l’instance MongoDB visée. Sur
une nouvelle installation uniquement, démarrer MongoDB AquaSave avec
`docker compose up -d mongodb`. Avec un volume existant, utiliser ses identifiants
en vigueur.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r services/gateway/requirements.txt
set -a
source .env
set +a
CATALOG_TEST_MONGO=1 python -m unittest discover -s tests -v
cd frontend
npm ci
npm test
npm run build
```

Démarrer Catalog, la Gateway et React dans des terminaux distincts selon les
guides. Pour vérifier le trajet React vers Catalog via la Gateway, ouvrir
`http://127.0.0.1:5173/#catalog` ou envoyer la requête suivante au proxy Vite.

```bash
curl -fsS http://127.0.0.1:5173/graphql -H 'Content-Type: application/json' \
  --data '{"query":"{ products(active: true) { product_id name } }"}'
```

Si le port 8080 est occupé, choisir le même port alternatif pour Uvicorn Gateway,
`GATEWAY_API_TARGET` côté Vite et `AQUASAVE_GATEWAY_PORT` côté Compose
d’observabilité. Ne pas démarrer un service métier de l’équipe pour cette
vérification. Le bloc de recommandations conserve son repli sans endpoint.

**Résultat de la vérification du 12 décembre 2026.** Une installation Python
3.14.2 neuve et un `npm ci` isolé sous Node 23.11.0 ont permis d’exécuter
16 tests Python et 9 tests frontend. La compilation React et `promtool` passent.
Un lancement de Catalog, de la Gateway et de Vite sur des ports libres avec une
base MongoDB temporaire a confirmé la lecture, le refus 401, la connexion JWT,
l’archivage autorisé et les exports `/metrics`. Ce parcours n’utilise aucun des
services métier ou data d’Ameni et d’Idriss.
