# AquaSave — recette d’intégration du 16 décembre 2026

**Résultat.** Sur un broker vierge, trois commandes distinctes, dont un refus et une reprise après panne, ont donné deux ventes et 7 500 centimes EUR. Le rejeu de la première commande n’a ajouté aucune vente. Les 21 messages lus dans Kafka ont les mêmes identifiants que les 21 lignes publiées des Outbox. Le périmètre fonctionnel testé passe. L’autorisation par client reste à définir avant une exposition de la liste à des clients.

## Versions et périmètre

Répertoire Ecomapp, branche feature/olist-etl. Contrôle du statut avant édition, fetch de tous les remotes puis comparaison avec ls-remote. Les références locales distantes étaient déjà aux SHA publiés. HEAD égale origin/feature/olist-etl. La branche locale main (52906501685aeb5346cac56ed99756f4b3697b96) a deux commits de retard. Les deux branches feature locales suivent leur origine sans écart. Aucune autre branche d’intégration publiée.

| origin | SHA |
|---|---|
| feature/olist-etl | 9fd61fdf16810487f32313581b8941c73f3f340a |
| feat/data-platform | 2b7beb9cabe6d20deac1aa681c96650eccfd74c3 |
| ikram-feature | b738d33f4f7abde0ee1e2840dafe01cf46b2c016 |
| main | 6177892145f0e87d3a05564558fe22e2577b91ab |
| feature/postgresql-setup | f85ec1a7cecba75a0cf128bf4ef562625b61423f |
| chore/structure-depot | 43cc8241ff2f13939cfc99f4d36ad16ef954caae |

Idriss a 52 commits supplémentaires depuis fca5a07, ancêtre vérifié. Les derniers travaux concernent notamment la réplication et les délais de reprise Kafka. Ikram a intégré les recommandations, un assistant et sa documentation. Les deux branches ont été extraites par git archive hors du dépôt. Le contrat Data pertinent est docs/data/integration/ameni.md, complété par events.py et les jobs effectifs. Les anciens comptes rendus locaux ne servent pas de preuves. Pas de validation-lot4.md local, le rapport du lot 4 est validation-kafka.md.

## Défauts et corrections

* **Orders.** Le client Django a renvoyé 405 avant correction. Le premier des deux chemins masquait le GET. La vue unique délègue aux vues décorées et retourne Allow GET, POST sur les autres méthodes. La liste emprunte une connexion au pool, sélectionne aussi c.stage et pagine par id décroissant strictement inférieur au curseur. Deux assertions du 405 ont été remplacées, dans Orders et les tests de contrat.
* **Saga.** Le test de panne Payments exécuté sur Orders extrait du HEAD a échoué avec deux corrélations, 2c84010f-01a0-4efa-b751-ac514d9bfc05 puis 21d0a85a-595b-4468-9aa7-f8310237d634. Le test utilisait le JAR corrigé et sa migration Inventory. La migration 11 récupère la corrélation de order_created si disponible, sinon attribue un UUID aux anciennes lignes. Elle ne répare pas les messages déjà diffusés. La création et les transitions terminales sont atomiques avec leur Outbox. Les appels HTTP restent hors transaction. Le refus en attente de libération reprend désormais la compensation et le rejeu terminé restitue le résultat. Les clients transmettent X-Correlation-ID.
* **Inventory.** Avant correction, la réservation retranchait sa propre quantité, la confirmation émettait une libération à zéro et changeait deux fois le statut. Le PUT n’émettait rien. Ces causes sont établies par lecture du code. Les tests de régression mesurent après correction le stock réel sous verrou. Sur 20 physiques et 0 réservé, réserver 5 donne (20,5,15), confirmer donne (15,0,15), libérer à la place donne (20,0,20). L’ajustement à 4 produit 4 disponibles. Le PUT avec ancienne quantité périmée ne produit rien. Un premier essai concurrent a donné 3 succès sur 8 attendus. La relecture FOR NO KEY UPDATE évite une montée de verrou incompatible avec les clés étrangères. L’entrepôt est verrouillé avant toute variation physique, puis son total est relu dans la transaction.
* **Logistics.** Les deux anciens relays retournaient pour un type inconnu puis l’appelant tentait tout de même le marquage. Un seul moteur traite les deux modes. La migration 12 élargit la contrainte, ajoute un ordre d’insertion et rejected_at, et date après verrou par clock_timestamp(). Le total SUM(quantity), réservations comprises, est publié sous stock_units et sous stock_quantity, champ lu par le dernier Spark. La capacité du jeu HTTP vaut 1 000. Ni delivery_updated ni stock_low ne sont produits. Aucune saturation n’a été validée.
* **Livraison.** Deux processus Inventory ont tourné ensemble. Un verrou consultatif de transaction sérialise la sélection de la tête, l’envoi et le marquage après acquittement. Une erreur de contenu reconnue laisse published faux, renseigne rejected_at et last_error, et sort la ligne du polling. Une erreur Kafka transitoire conserve la tête pour réessai. Cette sérialisation limite le débit. Les anciennes lignes en attente n’ont pas d’ordre historique reconstituable avec certitude. La livraison reste au moins une fois en cas de crash après acquittement. Les relays Python vérifient aussi le callback de livraison et le résultat de flush. Le test de panne porte sur Inventory.

## Recette HTTP, Kafka et Delta

L’essai final aqua1612b dérive du Compose racine Data. Broker unique apache/kafka:3.9.1 en KRaft, listener interne kafka:9092, contrôleur 9093, listener externe 9094 non publié, auto-création désactivée. Le contrôle broker-api-versions précède kafka-init. Six topics orders, payments, inventory, logistics, catalog et web avec suffixe .events, trois partitions chacun, réplication 1. Réseau aqua1612b_default, volumes Kafka et MinIO propres au projet, identifiants temporaires. Spark et les trois relays ont utilisé kafka:9092. La lecture depuis le conteneur spark-orders a contrôlé chaque topic, clé, enveloppe et identifiant avec events.event_errors et TOPICS. Aucun producteur de démonstration.

Le montage était hybride. Compose hébergeait le broker, ses jobs d’initialisation, les relays, MinIO, Spark, Delta et Dashboard. PostgreSQL 16 et Mongo 8 étaient jetables, PostgreSQL connecté au même réseau sous sagadb. Les API métier, Catalog et Gateway d’Ikram tournaient en processus locaux sur ports libres. Le jeton order_operator a été signé par le module d’Ikram. L’API Data a été interrogée séparément avec un jeton analyst. L’API Data ne pouvait pas joindre Inventory à son adresse Docker pour le taux de rupture instantané. Le flux Kafka des alertes fonctionnait indépendamment.

| Appel par Gateway | Réponse observée |
|---|---|
| GET /v1/orders?limit=1 | 200, items vide, next_cursor nul, has_more faux |
| A, POST 5 × 750 centimes | 201, commande 1 paid/confirmed, paiement 1 |
| A, même clé | 200, mêmes identifiants et résultat |
| B, après PUT de 15 à 30, POST 27 × 750 | 201, commande 2 payment_failed/released, paiement 2, aucune confirmation de commande |
| D, Payments arrêté, POST 5 × 750 | 503, commande 3 reserved, retryable vrai |
| D, après arrêt et relance du processus Orders et rétablissement de Payments | 200, commande 3 paid/confirmed, paiement 3, une réservation et un paiement |
| GET /v1/orders?status=paid&limit=1 | 200, order_id 3, next_cursor 3, has_more vrai |

Le produit 101 actif à 750 centimes venait du Mongo temporaire interrogé via GraphQL. Seul le broker de recette a été arrêté après 19 publications. Le PUT direct de 25 à 4 a laissé deux lignes en attente. Après redémarrage, zéro en attente et les UUID c067ba3e-af1e-4fe7-892c-8a3515742e97 et 8875197e-4002-48bc-9cbf-c2ba7fe56194 sont présents dans Kafka.

| Contrôle | Résultat |
|---|---|
| Delta raw/kafka_events et staging/events | 21 dans chaque table, dont 8 Inventory, 6 Orders, 4 Logistics et 3 Payments |
| staging/quarantine_events | 0, journal Spark lus=21 valides_distincts=21 quarantaine=0 |
| GET /v1/dashboard/summary | 200, orders=2, revenue_cents=7500, table orders_per_minute version 2 |
| GET /v1/dashboard/alerts | 200, sources au pluriel, rupture_proche 101/1 avec minima 3 à 10 h 13 UTC et 4 à 10 h 14 UTC, seuil 5 |
| GET /v1/recommendations?product_id=101 | 503 sans tables AquaSave requises, démonstration Olist distincte |

Le calcul Data sélectionne order_confirmed en EUR, compte les devises absentes ou autres dans autre_devise et déduplique order_id dans la limite du watermark de dix minutes. Le résultat est mesuré globalement après les trois commandes. Les cas non EUR et la réémission artificielle d’une confirmation n’ont pas été injectés.

## Suites et limites de validation

| Suite finale | Nombre réussi | Nature |
|---|---:|---|
| Inventory, Maven package | 109 | Spring HTTP et PostgreSQL Testcontainers, 106 historiques et 3 nouveaux |
| Payments, pytest | 64 | FastAPI et PostgreSQL jetable |
| Orders, pytest | 48 | Django, PostgreSQL, Inventory, Payments, Catalog et Mongo jetables, dont pagination et reprises |
| tests locaux, unittest | 17 | contrôles locaux, dont chemins d’erreur des validateurs |
| contrats, unittest | 10 | export, dérive et sérialisation hors base |
| PG-T06 | 24 | deuxième exécution sur PostgreSQL 16, dont lecture Inventory et refus SQLSTATE 42501 |
| Data, tests/test_events.py | 45 | validateur du SHA Data, dans son image |

Aucun total ne mélange tests, messages et scénarios. Le premier PG-T06 comptait 22 succès, Windows bloquant psql.exe (4551). Le client du conteneur utilise désormais TCP avec le compte testé. Le fichier .env a seulement fait l’objet du contrôle d’intégrité prévu, sans impression ni modification. Le contrôle verify_development sur la base existante a été exclu pour respecter l’isolation. Une première initialisation sans les fichiers de mots de passe a échoué au script 99. Avec des secrets temporaires, l’initialisation SQL complète puis pg_dump -Fc et pg_restore --exit-on-error vers une autre base ont restitué 15 unités disponibles et 3 Outbox. Les scripts PowerShell de sauvegarde et restauration eux-mêmes n’ont pas été exécutés.

Windows a aussi bloqué le module Kafka natif Python. Les relays ont tourné sous Linux. Sur Alpine, Snappy échouait au chargement de ld-linux-x86-64.so.2. Le passage à gzip a permis l’envoi. Un premier montage avec deux bases temporaires concurrentes a donné une erreur d’authentification sur un relay. Le nouveau projet isolé a résolu ce conflit. Maven ne pouvait pas renommer le JAR sous Windows. Le classificateur app produit maintenant inventory-0.1.0-SNAPSHOT-app.jar, utilisé par Docker et les tests.

La recette Kafka a précédé les dernières retouches de pagination globale Inventory, de reprise après refus, de configuration des secrets et l’ajout de warehouse_id dans items de order_created. Les captures ci-dessous restent celles réellement reçues. L’ajout à items est vérifié ensuite en base dans la suite Orders. Aucun second parcours Spark complet après ces retouches. Le premier test 503 tenté pendant l’édition avait chargé des versions incompatibles et a été écarté au profit de la reproduction isolée sur HEAD. Pas de test injectant un message invalide dans le relay, ni de mesure de débit ou de test de tous les jobs Data.

## Exploitation et coordination

* **Testé.** GET Orders paginé, filtres, limites et pages disjointes. GET Inventory conserve le tableau complet sans paramètres attendu par Data. Pour la lecture globale, limit de 1 à 100 et cursor exclusif produit-entrepôt permettent de continuer après la dernière ligne. Contrats Inventory et Orders régénérés. Produit, prix et absence produit testés via Catalog. Comptes SQL distincts et refus interschéma testés. Les droits CRUD et privilèges par défaut de 03 restent larges, le moindre privilège intégral n’est pas démontré.
* **Déploiement proposé.** Appliquer 11 puis 12 après 10 sur une base déjà initialisée, avant de démarrer la nouvelle version. Ne jamais rejouer 05 sur la base existante. docker-compose.relays.yml complète le Compose racine Data avec trois relays sur le réseau par défaut. Définir AQUASAVE_ROOT vers cette branche, fournir les fichiers secrets des comptes correspondants, une base aquasave déjà provisionnée, et OUTBOX_ENABLED=false sur l’API Inventory si le relay autonome est retenu. La fusion de configuration Compose a été vérifiée. Le démarrage automatique du fichier proposé avec ses images définitives reste à tester. docker-compose.integration.yml reste autonome, avec ZooKeeper et Confluent 7.6, et requiert un Catalog accessible via CATALOG_URL. Ne pas le superposer à Data.
* **Absent ou incomplet.** Les trois services métier ne proposent pas le trio /health, /ready, /metrics ni une validation JWT autonome. Pour Ikram, maintenir le contrôle d’accès à la liste côté Gateway et définir les règles de propriété avant ouverture aux clients. customer_id est un filtre libre. Pas de rôle customer dans la matrice Gateway examinée. Pour Idriss et Ikram, le JWT Gateway utilise role au singulier, iss et aud, tandis que Dashboard exige roles sous forme de liste. Pas de spécification customer commune identifiée. L’intégration JWT de bout en bout n’est pas validée. /alerts fournit sources, aucun accès frontend obsolète à source n’a été établi. Ces points sont consignés ici, aucun message externe envoyé.
* **Protection.** Les cinq conteneurs initiaux sont toujours actifs. Les projets temporaires, leurs réseaux et leurs volumes ont été retirés. Les images et caches de build peuvent rester locaux. Aucun add, commit, push, merge, rebase, reset, clean, changement d’identité ou de configuration Git. Index vide et git diff --check sans erreur.

## Messages Kafka effectivement consommés

Une ligne par message, suivie de l’enveloppe JSON. Le premier champ indique le topic, le second la partition et l’offset, le troisième la clé. Données de test exclusivement.


```text
inventory.events 1/0 101-1 {"payload":{"order_id":1,"quantity":5,"product_id":101,"warehouse_id":1,"reservation_id":"8abeb1e3-bdf9-4a64-9a97-79ac5cdcbf89","available_quantity":15},"correlation_id":"9e1121a2-2675-456a-8d3f-011f7a407888","event_time":"2026-12-16T10:13:42.520325Z","event_type":"stock_reserved","event_id":"cdd73602-4534-4807-a002-1df1514e4ba8","aggregate_id":"101-1","schema_version":1}
inventory.events 1/1 101-1 {"payload":{"order_id":1,"quantity":5,"product_id":101,"warehouse_id":1,"reservation_id":"8abeb1e3-bdf9-4a64-9a97-79ac5cdcbf89","available_quantity":15},"correlation_id":"9e1121a2-2675-456a-8d3f-011f7a407888","event_time":"2026-12-16T10:13:42.735184Z","event_type":"stock_confirmed","event_id":"d1d14cf2-0cc3-4017-84cd-3965875f42e2","aggregate_id":"101-1","schema_version":1}
inventory.events 1/2 101-1 {"payload":{"quantity":30,"product_id":101,"warehouse_id":1,"available_quantity":30},"correlation_id":"06c56fd2-e0fc-4132-b675-5505f2101b87","event_time":"2026-12-16T10:13:42.868650Z","event_type":"stock_adjusted","event_id":"597b8614-7ab8-4564-9e7f-02e31456c622","aggregate_id":"101-1","schema_version":1}
inventory.events 1/3 101-1 {"payload":{"order_id":2,"quantity":27,"product_id":101,"warehouse_id":1,"reservation_id":"f49e9174-16a8-4b7b-80d0-286addfbc216","available_quantity":3},"correlation_id":"6b008eb3-3e85-42d0-b733-011beb2d8eb0","event_time":"2026-12-16T10:13:43.000762Z","event_type":"stock_reserved","event_id":"aa35503f-c307-4d97-8074-be4b9e309c81","aggregate_id":"101-1","schema_version":1}
inventory.events 1/4 101-1 {"payload":{"order_id":2,"quantity":27,"product_id":101,"warehouse_id":1,"reservation_id":"f49e9174-16a8-4b7b-80d0-286addfbc216","available_quantity":30},"correlation_id":"6b008eb3-3e85-42d0-b733-011beb2d8eb0","event_time":"2026-12-16T10:13:43.082869Z","event_type":"stock_released","event_id":"c1b46e2d-9d20-4d4c-a604-5f914c4d8095","aggregate_id":"101-1","schema_version":1}
inventory.events 1/5 101-1 {"payload":{"order_id":3,"quantity":5,"product_id":101,"warehouse_id":1,"reservation_id":"8483bf07-a0c8-4263-bddb-f4c2d613642e","available_quantity":25},"correlation_id":"fa315c30-ec15-4f10-83ec-0e6e7f2ed0bb","event_time":"2026-12-16T10:13:43.197747Z","event_type":"stock_reserved","event_id":"37060b85-a9c4-4b19-a045-22e2060ee7d5","aggregate_id":"101-1","schema_version":1}
inventory.events 1/6 101-1 {"payload":{"order_id":3,"quantity":5,"product_id":101,"warehouse_id":1,"reservation_id":"8483bf07-a0c8-4263-bddb-f4c2d613642e","available_quantity":25},"correlation_id":"fa315c30-ec15-4f10-83ec-0e6e7f2ed0bb","event_time":"2026-12-16T10:13:50.768964Z","event_type":"stock_confirmed","event_id":"951f602a-07c3-4567-9076-8c47012ffe6c","aggregate_id":"101-1","schema_version":1}
inventory.events 1/7 101-1 {"payload":{"quantity":4,"product_id":101,"warehouse_id":1,"available_quantity":4},"correlation_id":"93fa4a84-b4c9-41f5-9393-e9cc9cfcf50b","event_time":"2026-12-16T10:14:17.717194Z","event_type":"stock_adjusted","event_id":"c067ba3e-af1e-4fe7-892c-8a3515742e97","aggregate_id":"101-1","schema_version":1}
logistics.events 0/0 1 {"payload":{"stock_units":15,"warehouse_id":1,"capacity_units":1000,"stock_quantity":15},"correlation_id":"9e1121a2-2675-456a-8d3f-011f7a407888","event_time":"2026-12-16T10:13:42.749488Z","event_type":"warehouse_stock_updated","event_id":"806ce71e-62d9-4a7c-8296-53248edf04e0","aggregate_id":"1","schema_version":1}
logistics.events 0/1 1 {"payload":{"stock_units":30,"warehouse_id":1,"capacity_units":1000,"stock_quantity":30},"correlation_id":"06c56fd2-e0fc-4132-b675-5505f2101b87","event_time":"2026-12-16T10:13:42.877589Z","event_type":"warehouse_stock_updated","event_id":"0091dae7-268a-41f1-b4a1-bfadf6b99b80","aggregate_id":"1","schema_version":1}
logistics.events 0/2 1 {"payload":{"stock_units":25,"warehouse_id":1,"capacity_units":1000,"stock_quantity":25},"correlation_id":"fa315c30-ec15-4f10-83ec-0e6e7f2ed0bb","event_time":"2026-12-16T10:13:50.781698Z","event_type":"warehouse_stock_updated","event_id":"564a52b2-1b63-4472-aac6-da557802a38d","aggregate_id":"1","schema_version":1}
logistics.events 0/3 1 {"payload":{"stock_units":4,"warehouse_id":1,"capacity_units":1000,"stock_quantity":4},"correlation_id":"93fa4a84-b4c9-41f5-9393-e9cc9cfcf50b","event_time":"2026-12-16T10:14:17.729153Z","event_type":"warehouse_stock_updated","event_id":"8875197e-4002-48bc-9cbf-c2ba7fe56194","aggregate_id":"1","schema_version":1}
orders.events 1/0 2 {"event_id":"c398e184-0883-4c2d-b141-6c6d805b1337","event_type":"order_created","schema_version":1,"event_time":"2026-12-16T10:13:42.928Z","aggregate_id":"2","correlation_id":"6b008eb3-3e85-42d0-b733-011beb2d8eb0","payload":{"items":[{"quantity":27,"product_id":101,"unit_price_cents":750}],"currency":"EUR","order_id":2,"customer_id":1,"total_cents":20250}}
orders.events 1/1 2 {"event_id":"bc25eb6c-ef7c-4b03-8e10-20f082e7e512","event_type":"order_failed","schema_version":1,"event_time":"2026-12-16T10:13:43.091Z","aggregate_id":"2","correlation_id":"6b008eb3-3e85-42d0-b733-011beb2d8eb0","payload":{"reason":"payment_failed","status":"payment_failed","currency":"EUR","order_id":2,"total_cents":20250}}
orders.events 1/2 3 {"event_id":"7ccd8f5b-666f-489d-85ca-466cfd0c2c63","event_type":"order_created","schema_version":1,"event_time":"2026-12-16T10:13:43.154Z","aggregate_id":"3","correlation_id":"fa315c30-ec15-4f10-83ec-0e6e7f2ed0bb","payload":{"items":[{"quantity":5,"product_id":101,"unit_price_cents":750}],"currency":"EUR","order_id":3,"customer_id":1,"total_cents":3750}}
orders.events 1/3 3 {"event_id":"e627d151-818d-46a7-8327-8faf4588ed31","event_type":"order_confirmed","schema_version":1,"event_time":"2026-12-16T10:13:50.801Z","aggregate_id":"3","correlation_id":"fa315c30-ec15-4f10-83ec-0e6e7f2ed0bb","payload":{"status":"paid","currency":"EUR","order_id":3,"total_cents":3750}}
orders.events 2/0 1 {"event_id":"522d012f-43e2-4333-a0ce-4065dba82600","event_type":"order_created","schema_version":1,"event_time":"2026-12-16T10:13:42.098Z","aggregate_id":"1","correlation_id":"9e1121a2-2675-456a-8d3f-011f7a407888","payload":{"items":[{"quantity":5,"product_id":101,"unit_price_cents":750}],"currency":"EUR","order_id":1,"customer_id":1,"total_cents":3750}}
orders.events 2/1 1 {"event_id":"d6c0e6c3-a3eb-49fb-91d3-bd24f5e07ec6","event_type":"order_confirmed","schema_version":1,"event_time":"2026-12-16T10:13:42.756Z","aggregate_id":"1","correlation_id":"9e1121a2-2675-456a-8d3f-011f7a407888","payload":{"status":"paid","currency":"EUR","order_id":1,"total_cents":3750}}
payments.events 1/0 2 {"event_id":"a00c89dc-7a02-4b84-bebb-017d867d7fb9","event_type":"payment_failed","schema_version":1,"event_time":"2026-12-16T10:13:43.038Z","aggregate_id":"2","correlation_id":"6b008eb3-3e85-42d0-b733-011beb2d8eb0","payload":{"reason":"amount_exceeds_limit","status":"failed","currency":"EUR","order_id":2,"payment_id":2,"amount_cents":20250}}
payments.events 1/1 3 {"event_id":"00dd2b04-eb8d-4201-8f9d-900496d6cc65","event_type":"payment_succeeded","schema_version":1,"event_time":"2026-12-16T10:13:50.642Z","aggregate_id":"3","correlation_id":"fa315c30-ec15-4f10-83ec-0e6e7f2ed0bb","payload":{"reason":null,"status":"succeeded","currency":"EUR","order_id":3,"payment_id":3,"amount_cents":3750}}
payments.events 2/0 1 {"event_id":"a8b61360-f00a-4df0-ac1e-e0eab37dcfab","event_type":"payment_succeeded","schema_version":1,"event_time":"2026-12-16T10:13:42.654Z","aggregate_id":"1","correlation_id":"9e1121a2-2675-456a-8d3f-011f7a407888","payload":{"reason":null,"status":"succeeded","currency":"EUR","order_id":1,"payment_id":1,"amount_cents":3750}}
```

## Inventaire des modifications et lignes finales

Les intervalles ci-dessous proviennent de git diff -U0 contre HEAD, y compris les travaux locaux anterieurs. Une ligne unique indique aussi le point de suppression. Les chemins marques * avaient deja des modifications avant intervention. Parmi eux 07_orders_checkout.sql, clients/business.py, config.py et services/errors.py sont restes tels que trouves. Les autres changements locaux ont ete conserves et completes.

- `docs/preuves/validation/PG-T06/validate.py` lignes 4, 25, 71-72, 75, 87-88
- `contracts/openapi/inventory.yaml` lignes 97, 104-117, 135
- `contracts/openapi/orders.yaml` * lignes 9, 80, 123-130, 183, 301-302, 337-339, 417-419
- `contracts/test_openapi.py` lignes 179-181
- `database/postgres/07_orders_checkout.sql` * lignes 9
- `docker-compose.integration.yml` lignes 74, 99, 173, 209, 210, 233, 234, 272, 300
- `scripts/export_openapi.py` lignes 141, 225
- `scripts/rebuild_postgres_integration.ps1` lignes 41
- `scripts/restore_postgres_integration.ps1` lignes 110
- `services/inventory/Dockerfile` lignes 12, 32
- `services/inventory/openapi.yaml` lignes 86, 93-100, 120
- `services/inventory/pom.xml` lignes 63-65
- `services/inventory/src/main/java/fr/aquasave/inventory/controller/InventoryController.java` lignes 56-58, 60, 73-83
- `services/inventory/src/main/java/fr/aquasave/inventory/outbox/OutboxRelay.java` lignes 9, 15, 18, 34, 39, 49, 54, 66, 70, 74, 118, 120-127, 130-153, 155-156, 158, 162-179, 181-183, 185-190, 193-201, 206-209, 214
- `services/inventory/src/main/java/fr/aquasave/inventory/outbox/OutboxRelayMain.java` lignes 2, 4, 5, 7, 10, 22-28, 30
- `services/inventory/src/main/java/fr/aquasave/inventory/repository/InventoryRepository.java` lignes 43, 78, 81-82, 84-91
- `services/inventory/src/main/java/fr/aquasave/inventory/service/InventoryService.java` lignes 37-38, 73-80, 93
- `services/inventory/src/main/java/fr/aquasave/inventory/service/ReservationService.java` lignes 50, 80-81, 86-89, 91-102
- `services/inventory/src/test/java/fr/aquasave/inventory/InventoryIntegrationTest.java` lignes 51, 74, 430-451, 612-624
- `services/orders/Dockerfile.relay` lignes 1, 3, 5
- `services/orders/orders/clients/business.py` * lignes 1, 3, 28-51, 95-141
- `services/orders/orders/clients/runtime.py` * lignes 7, 16, 19, 25
- `services/orders/orders/config.py` * lignes 15, 20, 33-34
- `services/orders/orders/models/checkout.py` lignes 17
- `services/orders/orders/outbox_relay.py` lignes 19, 111-116, 153-157, 158
- `services/orders/orders/repositories/order.py` * lignes 9, 13, 50-53, 54, 59-60, 63-67, 78-82
- `services/orders/orders/routers/order.py` lignes 15, 72-80, 96, 99, 103-104, 127, 136
- `services/orders/orders/routers/urls.py` lignes 4
- `services/orders/orders/schemas/order.py` lignes 40, 42, 57
- `services/orders/orders/services/checkout.py` * lignes 7, 11-14, 34-35, 43-48, 50-53, 55-110, 117-126, 128, 131-132, 134, 136-143, 145-153, 155-157, 159
- `services/orders/orders/services/errors.py` * lignes 15-26
- `services/orders/tests/conftest.py` * lignes 1, 42-43, 61, 69, 72, 84, 88-115, 118-149, 153-154, 160-165, 168, 170-172, 185
- `services/orders/tests/test_orders.py` * lignes 35, 45-49, 52-53, 58-59, 61-71, 87-92, 94, 96-103, 126-128, 153-156, 164, 166-168, 170-171, 234, 236-239, 312-326
- `services/payments/Dockerfile.relay` lignes 0, 1, 3, 5
- `services/payments/payments/outbox_relay.py` lignes 20, 104-109, 146-150, 151

Fichiers nouveaux de la mission (contenu integral)

- `database/postgres/11_saga_correlation.sql`
- `database/postgres/12_inventory_delivery.sql`
- `docker-compose.relays.yml`
- `docs/validation-integration-finale-ameni.md`
- `docs/preuves/validation/PG-T06/run-20261216T101022993220Z/rapport.md`
- `docs/preuves/validation/PG-T06/run-20261216T101022993220Z/results.json`
- `docs/preuves/validation/PG-T06/run-20261216T101203454331Z/rapport.md`
- `docs/preuves/validation/PG-T06/run-20261216T101203454331Z/results.json`

Les autres chemins non suivis figuraient deja dans le statut initial. Les sorties de compilation ignorees sont hors inventaire.

## git status --short

```text
 M docs/preuves/validation/PG-T06/validate.py
 M contracts/openapi/inventory.yaml
 M contracts/openapi/orders.yaml
 M contracts/test_openapi.py
 M database/postgres/07_orders_checkout.sql
 M docker-compose.integration.yml
 M scripts/export_openapi.py
 M scripts/rebuild_postgres_integration.ps1
 M scripts/restore_postgres_integration.ps1
 M services/inventory/Dockerfile
 M services/inventory/openapi.yaml
 M services/inventory/pom.xml
 M services/inventory/src/main/java/fr/aquasave/inventory/controller/InventoryController.java
 M services/inventory/src/main/java/fr/aquasave/inventory/outbox/OutboxRelay.java
 M services/inventory/src/main/java/fr/aquasave/inventory/outbox/OutboxRelayMain.java
 M services/inventory/src/main/java/fr/aquasave/inventory/repository/InventoryRepository.java
 M services/inventory/src/main/java/fr/aquasave/inventory/service/InventoryService.java
 M services/inventory/src/main/java/fr/aquasave/inventory/service/ReservationService.java
 M services/inventory/src/test/java/fr/aquasave/inventory/InventoryIntegrationTest.java
 M services/orders/Dockerfile.relay
 M services/orders/orders/clients/business.py
 M services/orders/orders/clients/runtime.py
 M services/orders/orders/config.py
 M services/orders/orders/models/checkout.py
 M services/orders/orders/outbox_relay.py
 M services/orders/orders/repositories/order.py
 M services/orders/orders/routers/order.py
 M services/orders/orders/routers/urls.py
 M services/orders/orders/schemas/order.py
 M services/orders/orders/services/checkout.py
 M services/orders/orders/services/errors.py
 M services/orders/tests/conftest.py
 M services/orders/tests/test_orders.py
 M services/payments/Dockerfile.relay
 M services/payments/payments/outbox_relay.py
?? docs/preuves/validation/PG-T06/development-20261212T181605342693Z/
?? docs/preuves/validation/PG-T06/run-20261212T181557632467Z/
?? docs/preuves/validation/PG-T06/run-20261212T191629875040Z/
?? docs/preuves/validation/PG-T06/run-20261212T194609314638Z/
?? docs/preuves/validation/PG-T06/run-20261212T195911333030Z/
?? docs/preuves/validation/PG-T06/run-20261212T200257245827Z/
?? docs/preuves/validation/PG-T06/run-20261212T201824886556Z/
?? docs/preuves/validation/PG-T06/run-20261212T202652181442Z/
?? docs/preuves/validation/PG-T06/run-20261212T203512240618Z/
?? docs/preuves/validation/PG-T06/run-20261212T203755345290Z/
?? docs/preuves/validation/PG-T06/run-20261212T204058907898Z/
?? docs/preuves/validation/PG-T06/run-20261212T213234009428Z/
?? docs/preuves/validation/PG-T06/run-20261212T220626199211Z/
?? docs/preuves/validation/PG-T06/run-20261212T221601489482Z/
?? docs/preuves/validation/PG-T06/run-20261212T222153041653Z/
?? docs/preuves/validation/PG-T06/run-20261212T222639109166Z/
?? docs/preuves/validation/PG-T06/run-20261213T010544042561Z/
?? docs/preuves/validation/PG-T06/run-20261216T101022993220Z/
?? docs/preuves/validation/PG-T06/run-20261216T101203454331Z/
?? database/postgres/11_saga_correlation.sql
?? database/postgres/12_inventory_delivery.sql
?? docker-compose.relays.yml
?? docs/validation-integration-finale-ameni.md
?? seed_catalog.py
?? services/catalog/
?? services/security.py
?? services/telemetry.py
?? test_catalog.py
```
