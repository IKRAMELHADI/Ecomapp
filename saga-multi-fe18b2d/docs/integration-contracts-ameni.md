# Contrats d’intégration — périmètre Ameni

Lot 1, 12 décembre 2026. Référence métier : `feature/olist-etl`, commit `44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8`. Publication **locale**, sans modification de l’exécution des services. Lire aussi le [rapport d’audit](audit-integration-pre-merge.md) et la [validation du lot 1](validation-contracts-ameni.md).

## Sources et publication reproductible

| Contrat à consommer | Source réelle | Compléments de documentation uniquement |
|---|---|---|
| [Inventory](../contracts/openapi/inventory.yaml), OpenAPI 3.0.3 | `services/inventory/openapi.yaml`, contrôleurs, DTO Java/JDBC | Bornes des IDs de réponse, ProblemDetail métier, provenance et port |
| [Payments](../contracts/openapi/payments.yaml), OpenAPI 3.1 | `payments.main.create_app().openapi()` et schémas Pydantic | Format int32 des IDs issus de PostgreSQL, port, erreurs 405 ; schéma d’erreur existant factorisé |
| [Orders](../contracts/openapi/orders.yaml), OpenAPI 3.1 | Fonction `orders.routers.order.openapi()`, modèles Pydantic, contrôleurs et SQL | Réponses 200/rejeu, erreurs manquantes 404/405/413/415, schéma Problem, headers, bornes et états SQL |

Les exports ne sont **pas des copies à maintenir à la main**. Modifier la source locale appropriée puis régénérer les trois documents avec [l’exporteur](../scripts/export_openapi.py). Celui-ci complète les lacunes documentaires des générateurs actuels, sans modifier `/openapi.json`, les validateurs ni les comportements métier. Les états Orders viennent des contraintes SQL ; une modification des types SQL contrôlés arrête l’export pour revue. Les tests comparent routes/DTO Inventory et exports, vérifient les références OpenAPI et rejettent les exports absents/périmés. Cela ne remplace pas la vérification des comportements HTTP avec PostgreSQL.

Depuis la racine, sous PowerShell :

```powershell
python -m venv contracts/.venv
contracts/.venv/Scripts/python.exe -m pip install -r contracts/requirements-dev.txt
# Prérequis : environnements services/payments/.venv et services/orders/.venv
# installés séparément selon leurs guides, sans charger .env pour cet export.
contracts/.venv/Scripts/python.exe -B scripts/export_openapi.py
contracts/.venv/Scripts/python.exe -B scripts/export_openapi.py --check
contracts/.venv/Scripts/python.exe -B -m unittest discover -s contracts -p test_openapi.py -v
```

Avec d’autres environnements, passer `--payments-python <interpréteur>` et `--orders-python <interpréteur>` à l’exporteur. Sous Linux, utiliser `.venv/bin/python`. Les tests utilisent les environnements `.venv` des services. L’export démarre des interpréteurs isolés, sans serveur, sans lifespan/pool PostgreSQL ; les connexions réseau sont interdites pendant la génération. Aucun `.env` n’est lu. L’environnement `contracts/.venv` est ignoré par Git. `--check` ne réécrit rien et renvoie un code non nul en cas de divergence.

## Identifiants, montants et types JSON

- `product_id`, `order_id`, `payment_id`, IDs entrepôt/client : **entiers positifs int32, 1 à 2 147 483 647**, confirmés par les entrées API, types `Integer/int` Java, schémas Pydantic, colonnes `integer` et séquences PostgreSQL. L’ID d’un paiement est nommé `id` dans sa réponse ; Orders le référence comme `payment_id` nullable.
- Réservation : `id` UUID dans Inventory, `reservation_id` UUID ou `null` dans Orders. Ne pas appliquer cette forme UUID aux paiements.
- Corps JSON : des nombres entiers, pas des chaînes, booléens ou nombres fractionnaires. Les corps de création sont stricts et rejettent les champs inconnus. Les query/path HTTP sont décodés selon les validateurs des services.
- Quantités physiques/réservées/disponibles : entiers ≥ 0 ; quantité à réserver/commander : strictement positive. `available_quantity = quantity - reserved_quantity`.
- Montants : centimes entiers, pas d’euros flottants. Création Orders/Payments en EUR uniquement, montant strictement positif. Orders vérifie aussi `quantity * unit_price_cents <= 2147483647`. Les GET Payments peuvent lire des données historiques BRL ; aucune conversion implicite. Ne pas utiliser les prix synthétiques d’Idriss comme prix Catalog.
- GraphQL peut transmettre un ID en chaîne décimale, mais doit limiter les produits applicatifs partagés à int32 et convertir explicitement à la frontière REST. Les identifiants source Olist textuels restent séparés.

## Inventory : huit opérations existantes

| Méthode / chemin | Corps / résultat | Succès et erreurs attendus |
|---|---|---|
| GET `/v1/warehouses` | Tableau `{id,name,capacity_units}` trié par ID, `[]` si vide | 200 ; 503 |
| POST `/v1/warehouses` | `{name,capacity_units}` ; nom nettoyé, unicité sensible à la casse | 201 ; 400, 409, 503 |
| GET `/v1/inventory?product_id=1001` | Tableau de stocks triés par entrepôt | 200 ; 400, 503 ; produit sans stock : **200 `[]`** |
| POST `/v1/inventory` | `{product_id,warehouse_id,quantity}` ; réservé initial = 0 | 201 ; 400, 404, 409, 503 |
| PUT `/v1/inventory/{product_id}` | `{warehouse_id,quantity,expected_quantity}` ; remplace la quantité totale | 200 ; 400, 404, 409, 503 |
| POST `/v1/reservations` | `{order_id,product_id,warehouse_id,quantity}` + `Idempotency-Key` | 201 création, 200 rejeu ; 400, 404, 409, 503 |
| POST `/v1/reservations/{id}/confirm` | Aucun corps nécessaire ; réservé → confirmé, physique et réservé décrémentés | 200, même si déjà confirmé ; 400, 404, 409, 503 |
| POST `/v1/reservations/{id}/release` | Aucun corps nécessaire ; réservé → libéré, physique conservé | 200, même si déjà libéré ; 400, 404, 409, 503 |

Un GET `/v1/inventory/{product_id}` n’est **pas** la lecture du stock : ce chemin est réservé au PUT. Aucun stock n’est créé par PUT. Un POST sur un stock existant reçoit 409 sans écrasement. Une ligne avec disponible 0 existe et doit rester visible, contrairement à une liste sans ligne.

Exemple de stock et de PUT associé. Les valeurs sont illustratives ; cette lecture de référence précède une mise à jour à 25 unités.

<!-- schema: inventory.Stock -->
```json
{"product_id":1001,"warehouse_id":1,"quantity":20,"reserved_quantity":2,"available_quantity":18}
```

<!-- schema: inventory.UpdateStock -->
```json
{"warehouse_id":1,"quantity":25,"expected_quantity":20}
```

Création de réservation, avec par exemple `Idempotency-Key: demo-order-900-reserve` :

<!-- schema: inventory.CreateReservation -->
```json
{"order_id":900,"product_id":1001,"warehouse_id":1,"quantity":2}
```

<!-- schema: inventory.Reservation -->
```json
{"id":"12345678-1234-4234-8234-123456789012","order_id":900,"product_id":1001,"warehouse_id":1,"quantity":2,"status":"reserved"}
```

Concurrence : transactions et verrou d’entrepôt pour capacité/création/ajustement ; PUT compare `expected_quantity`, couvre les réservations et conserve leur compteur. Une ancienne valeur attendue après changement provoque 409. Ce champ compare une quantité, ce n’est pas un numéro de version : un retour ultérieur à la même quantité n’est pas détecté comme un historique différent. Pour les réservations, mise à jour conditionnelle du disponible et verrou de transition ; compteur et état sont atomiques. Confirm après release, ou release après confirm : 409. Aucune expiration automatique ni remboursement de réservation confirmée.

## Payments : simulation persistée

POST `/v1/payments`, clé obligatoire, corps ci-dessous. GET `/v1/payments/{payment_id}` utilise un **entier**, retourne 200 ou 404, et 422 si l’ID est invalide.

<!-- schema: payments.CreatePaymentRequest -->
```json
{"order_id":900,"amount_cents":20001,"currency":"EUR"}
```

Réponse de refus métier : **201 à la création**, 200 au rejeu. Ce montant de 200,01 € est choisi pour illustrer le refus ; ce n’est pas le paiement de l’exemple Orders à 15,80 € plus bas.

<!-- schema: payments.PaymentResponse -->
```json
{"id":42,"order_id":900,"amount_cents":20001,"currency":"EUR","status":"failed","created_at":"2026-12-12T12:00:00Z","decline_reason":"amount_exceeds_limit"}
```

Règle existante : ≤ 20 000 centimes → `succeeded` ; au-dessus → `failed`. Le modèle de lecture accepte `pending,succeeded,failed,refunded` pour la persistance/historique ; aucun endpoint de remboursement n’existe. Le simulateur crée seulement `succeeded` ou `failed`. `decline_reason` est calculé et vaut `null` hors du refus EUR au-dessus du seuil.

POST : 200/201, 409 pour clé incompatible ou autre paiement EUR déjà accepté pour la commande, 422 pour corps/clé invalide, 500/503 pour erreur. Les clés et l’index unique partiel `uq_payments_success_eur_order` empêchent un double succès EUR, même avec deux clés différentes. Les paiements multiples de l’historique BRL sont préservés. Un refus ne bloque pas une nouvelle tentative valide avec une nouvelle clé ; **Orders, lui, conserve le résultat terminal de sa propre clé**.

## Orders : Saga mono-produit durable

POST `/v1/orders`, clé obligatoire. GET `/v1/orders/{order_id}` lit l’avancement. **GET `/v1/orders` n’est pas implémenté et renvoie 405** ; aucune pagination, ligne détaillée ou donnée client n’est actuellement exposée dans la réponse. Le client doit déjà exister en PostgreSQL ; aucun endpoint de création client dans ce lot.

<!-- schema: orders.CreateOrderRequest -->
```json
{"customer_id":1,"product_id":1001,"warehouse_id":1,"quantity":2,"unit_price_cents":790,"currency":"EUR"}
```

<!-- schema: orders.OrderResponse -->
```json
{"order_id":900,"created_at":"2026-12-12T12:00:00Z","status":"paid","stage":"confirmed","total_cents":1580,"currency":"EUR","reservation_id":"12345678-1234-4234-8234-123456789012","payment_id":42,"retryable":false}
```

Les exemples à valeurs fixes suivent les DTO réels et sont validés contre les schémas publiés ; les sérialiseurs Python sont exercés sans DB. Ils ne constituent pas une commande réellement persistée ni une preuve HTTP/PostgreSQL du 12 décembre. La représentation Inventory est vérifiée contre ses records Java ; sa sérialisation HTTP attend encore Docker.

| Checkpoint `stage` | Sens / transition | État `status` du parcours actuel |
|---|---|---|
| `created` | Commande, ligne et requête durable créées atomiquement ; réserver ensuite | `pending` |
| `reserved` | Réservation enregistrée ; payer ensuite | `pending` |
| `payment_succeeded` | Paiement accepté connu ; confirmer ensuite | `pending` jusqu’à confirmation |
| `payment_failed` | Refus connu ; libérer ensuite | `pending` jusqu’à libération |
| `confirmed` | Stock consommé, achat terminé | `paid`, non rejouable pour nouvel effet |
| `released` | Réservation libérée après refus | `payment_failed`, terminal |
| `stock_rejected` | Réservation refusée, aucun paiement lancé | `cancelled`, réponse 409, terminal |

`retryable` vaut faux pour `confirmed/released/stock_rejected`, vrai autrement. Les statuts SQL autorisent aussi `preparing/shipped/delivered`, mais la Saga présente ne les produit pas. Ne pas confondre `stage=payment_failed` avec l’état terminal `status=payment_failed,stage=released`.

Le POST renvoie 201 pour une nouvelle commande ou 200 pour un rejeu/reprise terminé. Lire toujours les champs métier : 201 peut contenir un refus de paiement terminal. Erreurs : 404 client absent ; 409 clé incompatible ou stock refusé ; 413 corps >16 Kio ; 415 mauvais Content-Type ; 422 JSON/types/champs/clé/ID invalides ; 500 inattendu ; 503 interruption ou dépendance indisponible. GET : 200/404/422/500/503. Méthode invalide : 405 avec `Allow`.

## Clés d’idempotence, reprise et erreurs

Sur POST réservation, paiement et commande : header `Idempotency-Key`, 1–200 caractères ASCII imprimables **sans espace**, sensible à la casse, persisté sans TTL automatique. Une même clé exige les mêmes champs, sinon 409. L’unicité est propre à chaque service, pas à tout le système. Les clés de réservation et paiement appelées par Orders sont dérivées de son ID : `orders-reserve-{order_id}`, `orders-payment-{order_id}`.

Le PUT n’utilise pas cette clé : son contrôle est `expected_quantity`. Confirm/release sont idempotents par ID de réservation et état. La Saga conserve ses checkpoints, sérialise un même orchestrateur par verrou consultatif PostgreSQL et ne garde pas une transaction SQL ouverte autour d’un appel réseau. Ses clients limitent connexions/retries et ont un circuit breaker. Un paiement dont le résultat est inconnu ne provoque **pas** une libération arbitraire.

Après 503 Orders, garder la clé **et le corps original**, suivre `Retry-After: 1`, puis rejouer le POST. GET ne reprend rien. Un 504 de Gateway n’atteste pas que la commande a échoué : réconcilier/rejouer avec la même clé. Le budget 5 s du Gateway audité est à revoir avec Ikram ; il peut être dépassé par les étapes et reprises d’Orders. Aucun worker de reprise automatique dans ce lot.

Payments et Orders : erreurs JSON `application/problem+json`, avec `type,title,status,detail,instance`. Payments ajoute parfois `errors:[{field,reason}]` sans contenu sensible. Orders peut ajouter `order_id,stage,retryable` pour une interruption ; ces champs ne sont pas garantis sur toutes les erreurs.

<!-- schema: payments.ProblemResponse -->
```json
{"type":"about:blank","title":"Données invalides","status":422,"detail":"Corriger les champs indiqués.","instance":"/v1/payments","errors":[{"field":"body.order_id","reason":"missing"}]}
```

<!-- schema: orders.Problem -->
```json
{"type":"about:blank","title":"Erreur de commande","status":503,"detail":"Parcours interrompu ; rejouer la même demande avec la même clé.","instance":"/v1/orders","order_id":900,"stage":"reserved","retryable":true}
```

Inventory : les exceptions métier contrôlées 404/409 et l’indisponibilité SQL 503 utilisent Spring `ProblemDetail`, `application/problem+json`. Le corps des erreurs de validation 400 générées par Spring n’est pas normalisé dans la source actuelle : **ne pas garantir qu’il suit le même schéma** ; se baser sur le statut et un message UI de repli. Aucun détail SQL à afficher. Le format HTTP exact des 400 reste à constater avec Docker. Les erreurs 401/403/429/502/504 produites par le Gateway ont leur propre enveloppe : le frontend doit les distinguer des problèmes métier. Aucun JWT métier ajouté par cette publication.

## Configuration et dépendances à respecter

| Service | Écoute et commande du guide | Variables / valeurs par défaut non sensibles |
|---|---|---|
| Inventory | `127.0.0.1:8081` ; `mvnw.cmd spring-boot:run` | `INVENTORY_HOST`, `INVENTORY_PORT` ; `INVENTORY_DB_URL=jdbc:postgresql://localhost:5433/aquasave`, `INVENTORY_DB_USER=inventory_service`, `INVENTORY_DB_PASSWORD` obligatoire |
| Payments | `uvicorn payments.main:create_app --factory --host 127.0.0.1 --port 8082` | `PAYMENTS_DB_HOST=127.0.0.1`, `PAYMENTS_DB_PORT=5433`, `PAYMENTS_DB_NAME=aquasave`, `PAYMENTS_DB_USER=payments_service`, `PAYMENTS_DB_PASSWORD` obligatoire ; port HTTP via CLI |
| Orders | `manage.py runserver 127.0.0.1:8083 --noreload` | `ORDERS_DB_HOST=127.0.0.1`, `ORDERS_DB_PORT=5433`, `ORDERS_DB_NAME=aquasave`, `ORDERS_DB_USER=orders_service`, `ORDERS_DB_PASSWORD` obligatoire ; `ORDERS_SECRET_KEY` facultative ; port HTTP via CLI |
| Clients Orders | REST directs, pas de token technique actuellement | `INVENTORY_URL=http://127.0.0.1:8081`, `PAYMENTS_URL=http://127.0.0.1:8082` |
| Gateway à configurer par Ikram | Ne pas garder les anciennes cibles 8001/8002/8003 | Sur l’hôte : `ORDERS_API_URL=http://127.0.0.1:8083`, `INVENTORY_API_URL=http://127.0.0.1:8081`, `PAYMENTS_API_URL=http://127.0.0.1:8082` |

Dans des conteneurs, utiliser les DNS et ports internes du réseau dédié, pas le loopback d’un autre conteneur. Chaque service garde ses dépendances et son compte SQL. Aucune lecture implicite du `.env` par les applications/exporteur. Aucune initialisation SQL au démarrage des API. Pour une base d’intégration **neuve et isolée** : `00 → 03 → 05 → 06 → 07` sous le propriétaire prévu par PG-T06. `05` reconstruit deux tables ; ne jamais l’appliquer comme mise à jour banale sur données existantes. L’ancien `databases/postgres/001_init.sql` des autres branches n’est pas compatible avec Orders actuel.

## Critères d’acceptation par intégration

| Consommateur / propriétaire | Exigences à appliquer dans son prochain lot | Validation nécessaire |
|---|---|---|
| Gateway / Ikram | Paiement int32 ; GET stock en query ; ajouter PUT, POST stock/entrepôt et confirm ; préserver corps, clé, query, statuts, Content-Type, Retry-After et Allow ; permissions dédiées | Comparer chaque opération via GW et directement, IDs invalides, rejeux, erreurs et Saga avec vraies API ; les mocks 200 seuls ne suffisent pas |
| Catalog / Ikram + Ameni | IDs int32 partagés, prix centimes/devise, activité canonique ; lire les 24 produits existants (`status` côté seed, `active` côté I à adapter), préserver SKU/photos/provenance ; aucun écrasement de stock | Produit 1001, filtres/archives, prix modifié, Mongo temporaire ; création puis panne/reprise du futur provisionnement |
| Frontend / Ikram | Corps stricts, tableaux Inventory, IDs REST numériques, synthèse Orders réelle, statut refusé même en 201 ; même clé au retry ; vues liste/détail futures explicitement signalées | Nominal/refus/stock nul vs absent, double clic/rechargement, 503/504/réponse perdue, erreurs non JSON/du Gateway ; réseau réel en recette |
| Data / Idriss + Ameni | Aucune publication métier Kafka existante ; ne pas assimiler générateur synthétique à commandes réelles. Préparer IDs int32, devise, instant UTC, états et déduplication persistante | Une vente et un refus connus donnent les bons KPI ; pas de mélange BRL/EUR/Olist ; arrêt/reprise et doublons ; recommandations reliées aux vrais produits |
| Tous | JWT, auth directe, health/readiness/metrics/tracing sont **futurs** ; ne pas les déclarer disponibles dans les contrats actuels | Vérifier les nouvelles exigences seulement après implémentation et validation du lot concerné |

## Backlog technique des lots suivants — aucune implémentation autorisée ici

| Tâche / propriétaire proposé | Dépendances | Décisions à valider avec les collègues | Tests et critères de terminaison |
|---|---|---|---|
| AUTH-1 — Contrat JWT commun / Ikram + Idriss + Ameni | Contrats lot 1 ; matrice de rôles | `role` singulier vs `roles`, issuer/audience/TTL, lecteurs KPI et droits techniques ; faire adapter Data sans désactiver audience | Vrai jeton GW accepté par bons services, refus signature/algorithme/issuer/aud/expiry et 401/403 ; aucun secret dans preuves |
| AUTH-2 — Validation aux entrées métier / Ameni | AUTH-1, réseau d’intégration | Accès direct autorisé seulement avec identité appropriée ; droits de lecture/ajustement/provisionnement/confirm/release distincts ; stratégie identité client | Mêmes protections direct/GW, compte technique interdit hors scope, pas de contournement par port amont ; anciennes suites adaptées sans affaiblissement |
| AUTH-3 — Identité et renouvellement Orders / Ameni + Ikram | AUTH-1/2, accès aux réservations/paiements | Acquisition, rotation et renouvellement token technique ; appels directs internes ou GW ; ne pas relayer aveuglément une identité humaine | Expiry pendant Saga, rotation, 401 amont, reprise même clé sans double effet ; token absent des logs/BDD de demande |
| CAT-1 — Client Catalog borné / Ameni + Ikram | Statut/DB/ID Catalog alignés (F06/F11 audit) | Query GraphQL, EUR, timeout/circuit/bulkhead, erreurs inconnu/archivé/indisponible ; contrat prix non modifiable par le navigateur | Réponses invalides, panne/latence, inconnu/archivé, int64 refusé ; aucun accès Mongo direct depuis Orders |
| CAT-2 — Prix serveur et instantané durable / Ameni | CAT-1, idempotence Orders | Comparer ou retirer le prix client ? Gestion du prix changé entre affichage et achat ; instant de validation ; rejouer au prix initial | Fausse réduction refusée, total borné, changement de prix après paiement sans nouveau montant, Catalog indisponible au rejeu terminal |
| CAT-3 — Provisionnement/archivage / Ikram + Ameni, Idriss si événements | Permissions dédiées, contrat d’activité | REST avec reprise durable ou événement ; quantité/entrepôt initial ; archive pendant réservation | Produit sans stock en attente visible, panne entre systèmes, rejeu sans réinitialiser quantité/réservé, capacité dépassée |
| ORD-1 — Liste paginée / Ameni + Ikram | AUTH-2, besoins UI | Cursor ou offset, ordre stable avec ID/date, filtres et limite maximale ; périmètre client/opérateur | Liste vide, pages sans doublon sous créations concurrentes, refus interclient, index/plan et latence sur volume réaliste |
| ORD-2 — Détail avec lignes / Ameni + Ikram | ORD-1 pour conventions, AUTH-2 | Ajout compatible à la synthèse ou nouvelle représentation ; champs client autorisés, prix historique et commande partitionnée | Champs actuels conservés, lignes rattachées via `(id,created_at)`, bonne devise/prix historique, 404, contrôle d’accès |
| OBS-1 — Liveness/readiness / Ameni + Ikram + Idriss | Compose dédié, endpoints arrêtés en équipe | Paths, 200/503, dépendances obligatoires et checks bornés ; ne pas propager une panne Data à un service qui n’en dépend pas | DB/amont arrêté puis rétabli, probe rapide, pas d’écriture métier ; distinguer processus vivant et prêt |
| OBS-2 — Métriques et alertes / chaque propriétaire, coordination Ikram | OBS-1, réseau scrape | Familles `aquasave_*` vs `market_*`, jobs/labels, SLO et seuils ; accès interne à metrics | Scrape réel des trois API et Data, p95/p99/erreurs, alerte/rétablissement ; pas d’ID individuel ni secret en label |
| OBS-3 — Tracecontext / Ameni + Ikram + Idriss | Réseau OTLP, identité d’instances | Propagation W3C, sampling, logs corrélés et rétention ; éviter payload/clé/token | Trace checkout → Inventory/Payments, reprises liées sans données privées, absence collector ne bloque pas les transactions |
| EVT-1 — Contrat événements / Ameni + Idriss + Ikram | Prix/stats canoniques, états Saga | Created vs confirmed pour CA, devise UTC/schema_version, event_id stable, aggregate/correlation, PII minimales ; topics/partition key | Exemples validés et versionnés, refus/vente/BRL distincts, consommateurs compatibles ; ne pas publier avant accord |
| EVT-2 — Transactional Outbox / Ameni | EVT-1 ; migration additive isolée | Table par propriétaire de schéma, événement ajouté dans même transaction locale que l’état ; étape exacte de publication finale | Rollback n’émet rien ; commit + crash ne perd pas événement ; checkpoint/rejeu ne duplique pas l’événement métier |
| EVT-3 — Relay et consommation / Ameni + Idriss | EVT-2, Kafka/ACL, checkpoints Spark | At-least-once, retries/backoff, message invalide, rétention, déduplication au-delà du watermark, nettoyage outbox | Kafka arrêté/ack perdu/restart, même event_id réutilisé ; pas de double CA ; charge/lag et reprise mesurés ; ne pas annoncer exactly-once global |
| INF-1 — Compose d’intégration / équipe | Ports/RBAC/health convenus | Projet, DNS, volumes dédiés, secrets non versionnés, builds des trois API, séparation outil/frontend/Data, ordre de lancement | Démarrage à vide, ports/cibles réels, volumes dev non montés, services arrêtés/rétablis ; inspection de config avec valeurs factices |
| INF-2 — Reconstruction PostgreSQL jetable / Ameni | INF-1, PG-T06, source SQL A | 00/03/05/06/07 uniquement sur base vide ; sort de l’ancien 001 ; migrations non destructives pour toute base non vide | FK/contraintes/partitions/rôles, succès EUR unique et historique BRL, suites 105/64/47 à rejouer ; conteneurs supprimés |
| INF-3 — Baseline/reprise/restauration / Ameni + équipe | Docker actif, INF-2, procédures Mongo/Data | Sauvegarde/restauration indépendante et cohérence d’un checkout ; RPO/RTO et charge à mesurer | Restore dans instances dédiées, comparaison données/droits, replay Saga sans double paiement ; aucune restauration sur développement |

Ces tâches sont dépendantes : fixer JWT, activité Catalog/prix et schémas événementiels avant d’intégrer leurs consommateurs. Aucun de ces futurs endpoints, clients, workers ou mécanismes n’est créé par le lot 1. Le merge et toute correction des branches des collègues restent hors autorisation.
