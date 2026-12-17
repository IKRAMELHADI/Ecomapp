# Recette commune Kafka, Spark et KPI

## Versions comparées

- Intégration `accd399` : un seul dispatch Django pour GET et POST Orders,
  pagination par curseur. Le Compose métier intégré à ce commit ne lance
  aucun broker. Il précède les relais publiés par Ameni.
- Ameni `9fd61fd` : trois relais et migrations outbox. Son nouveau
  Compose métier ajoute un broker avec ZooKeeper et la création automatique
  des topics. Ces commits sont examinés depuis la référence distante.
- Idriss `fca5a07` intégré : Spark compte les seuls `order_confirmed` avec
  `payload.currency = EUR`; les montants sans devise sont exclus.
  La déduplication porte sur `order_id` dans le watermark de dix minutes.
  Le préfixe de métriques est désormais `aquasave_`. Les modifications
  Data publiées remplacent le prototype KPI. Le Dashboard expose `sources.pics`
  et `sources.stock` sur `GET /v1/dashboard/alerts`.

## Environnement isolé

Le [Compose de recette](../../compose.recette-kafka.yml) sélectionne le
broker KRaft du Compose racine, son initialiseur, MinIO et les consommateurs
Spark. Le Dashboard est sur ce réseau avec le même émetteur et la même audience JWT
que la Gateway. Le profil `metier` sélectionne PostgreSQL et les trois API
d'Ameni. Les profils `alertes` et `quarantaine` ajoutent respectivement
Spark Alerts et le staging des événements.
Le réseau et les volumes sont propres au nom de projet. Aucun port hôte
n'est publié. Le broker répond sur `kafka:9092`. Kafka initialise six topics
avec trois partitions chacun et un facteur de réplication de un dans la
configuration par défaut. La création automatique est désactivée.

```sh
# Utiliser un nom de projet neuf et un fichier d'environnement local de recette.
docker compose -p aquasave-recette-01 --env-file .env.integration \
  -f compose.recette-kafka.yml --profile metier config --quiet
docker compose -p aquasave-recette-01 --env-file .env.integration \
  -f compose.recette-kafka.yml up -d kafka-init
docker compose -p aquasave-recette-01 --env-file .env.integration \
  -f compose.recette-kafka.yml exec -T kafka \
  /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --describe
```

Pour la recette KPI seule, démarrer uniquement les services nécessaires :

```sh
docker compose -p aquasave-recette-01 --env-file .env.integration \
  -f compose.recette-kafka.yml up -d --build --wait spark-orders dashboard-api
```

Publier sur le broker de ce projet les sept événements de contrôle : une
confirmation EUR de 790 centimes, la même confirmation avec un autre
`event_id`, une confirmation BRL, une création, un échec, un ajustement
Inventory et un état d'entrepôt Logistics. Utiliser une date UTC de test
commune et un projet sans checkpoint utilisé par une autre recette.
Interroger ensuite `/v1/dashboard/summary?date=AAAA-MM-JJ` avec un JWT de
recette. La valeur attendue est une commande et 790 centimes EUR.

Démarrer les consommateurs et le métier avec le même fichier et le même
projet lors de la recette commune. Les relais seront rattachés au même
réseau, avec `KAFKA_BOOTSTRAP=kafka:9092` et une dépendance
`kafka-init: service_completed_successfully`. Réutiliser les secrets
PostgreSQL montés pour les DSN, à la place des valeurs statiques du Compose
candidat. Valider aussi le lancement du relais Java dans l'image Spring Boot.
Conserver les volumes et checkpoints existants. Utiliser un projet neuf
pour tester le schéma de checkpoint publié et garder les trois partitions
pour éviter un changement non contrôlé des offsets.

`spark-orders` lit `orders.events` pour le KPI. `ingest-raw` lit aussi
`inventory.events` et `logistics.events`. Une mutation de stock seule
ne doit donc produire aucune hausse du chiffre d'affaires.

## Routage et validation des événements

| Topic | Événements et clé |
|---|---|
| `orders.events` | `order_created`, `order_confirmed`, `order_failed`. Clé égale à l'identifiant de commande sous forme de texte. |
| `inventory.events` | `stock_reserved`, `stock_released`, `stock_confirmed`, `stock_adjusted`. Clé `{product_id}-{warehouse_id}`. |
| `logistics.events` | `warehouse_stock_updated` et `delivery_updated`. |

L'enveloppe v1 contient les UUID canoniques `event_id` et `correlation_id`,
un `event_time` UTC, un `aggregate_id` textuel non vide, `event_type` et un
`payload` objet. Les centimes et quantités sont des entiers non négatifs.
Dans Inventory, les payloads contiennent `product_id`, `warehouse_id`,
`quantity` et `available_quantity` après opération. Pour un mouvement de
réservation, inclure `reservation_id` et `order_id`. Pour un ajustement,
`quantity` est le nouveau stock physique. Pour un état d'entrepôt, envoyer
`warehouse_id`, `stock_units` et `capacity_units`.

Aucun producteur métier ne doit émettre `stock_low`. L'alerte de rupture
proche est calculée par Spark depuis `inventory.events`. L'alerte de
saturation des entrepôts reste à implémenter.

La quarantaine contrôle les erreurs d'enveloppe et les types inconnus. Le
staging de cette version ne compare pas le type au topic réellement reçu.
Le validateur d'enveloppe accepte aussi un `stock_reserved` avec seulement
`quantity` et un `warehouse_stock_updated` avec seulement `warehouse_id`.
Il reste à faire valider par Idriss le contrôle des champs requis par type,
des types JSON invalides, de la clé et du couple topic/type avant de présenter
la quarantaine comme couvrant ces écarts.

## Diagnostic à valider avec Ameni et Idriss

| Écart vérifié sur la version candidate | Correction attendue |
|---|---|
| Inventory construit la disponibilité de réservation à partir de la quantité réservée par cette opération. La libération renvoie la quantité de la réservation et la confirmation publie des zéros. | Publier, dans la transaction, la ligne de stock résultante issue de PostgreSQL, avec sa quantité physique, sa quantité réservée totale et leur différence. Tester des réservations concurrentes pour un même produit et entrepôt. |
| La confirmation publie `stock_released`; la contrainte SQL ne permet ni `stock_confirmed` ni `stock_adjusted`. Les relais connaissent la confirmation, mais pas les ajustements. | Publier `stock_confirmed` pour la confirmation et `stock_adjusted` pour les ajustements. Aligner la contrainte SQL et les deux relais sur les quatre types confirmés par Data. |
| `warehouse_stock_updated` n'est routé par aucun des deux relais Inventory. Le relais revient normalement pour un type inconnu et peut marquer la ligne publiée sans envoi. Le snapshot utilise aussi l'identifiant de réservation à la place de la corrélation propagée. | Router le snapshot sur `logistics.events` selon le registre Data, conserver la corrélation de la Saga et marquer publié seulement après acquittement Kafka. Un événement inconnu doit rester en échec visible. |
| Orders recrée un UUID lors de chaque reprise, y compris quand il vient de relire une commande existante. | Enregistrer la corrélation une seule fois avec le checkpoint d'idempotence, la relire au rejeu et la propager à chaque service. Écrire le checkpoint et son événement dans la même transaction pour éviter une confirmation payée sans événement après un arrêt entre les deux écritures. |

Le relais Orders sélectionne correctement `orders.events` pour ses trois
types. Il journalise l'erreur du callback Kafka sans l'utiliser pour bloquer
le marquage publié et ignore le nombre de messages non vidés donné par
`flush`. Tester un échec d'envoi et conserver l'événement en attente. L'événement
`order_confirmed` doit garder son montant, sa devise et le bon `order_id`.

Références : `9fd61fd`, `ReservationService.java` lignes 46–61 et
83–131, `OutboxRelayMain.java` lignes 135–144 et 162–173,
`checkout.py` lignes 38–60 et 79–107. Le correctif Orders HTTP de la
branche d'intégration doit être conservé lors de la reprise du commit d'Ameni.

## Critères de la recette commune après alignement

1. Vérifier les six topics du broker commun, leurs partitions et l'absence
   de ZooKeeper. Démarrer les relais après l'initialiseur et contrôler
   leurs connexions PostgreSQL avec les comptes de service.
2. Sur un catalogue et un entrepôt isolés, passer une commande payée,
   une commande avec paiement refusé, puis provoquer un 503 entre deux
   étapes et rejouer la même clé. Inspecter le JSON et les identifiants
   sur les trois topics métier et sur `logistics.events`.
3. Comparer les stocks exposés par Inventory aux quantités des événements
   après réservation, confirmation et libération. Vérifier qu'un relais
   en échec ne marque pas l'événement publié.
4. Comparer Kafka, le checkpoint Spark, la table Delta et le KPI Dashboard
   UTC. Une confirmation payée EUR doit ajouter une seule commande et son
   montant, même rejouée avec un nouvel identifiant d'événement dans le
   watermark. Une commande créée, échouée ou libellée hors EUR ne contribue
   pas au KPI.
5. Conserver le repli Recommendations de React quand le Dashboard renvoie
   503. Rejouer les scénarios JWT de `role-customer.md` une fois les
   contrats d'identité, de propriété et d'accès public validés.
