# AquaSave — Ecomapp

Projet de plateforme e-commerce et de préparation des données Olist. Le dépôt contient les scripts PostgreSQL, les contrôles des CSV, la configuration locale PostgreSQL/MongoDB, Inventory Spring Boot pour le stock, Payments FastAPI pour les paiements simulés et Orders Django pour le parcours de commande.

## Organisation

| Dossier | Contenu |
|---|---|
| `database/postgres/` | Snapshot, rôles techniques et partitionnement PostgreSQL |
| `services/inventory/` | API Spring Boot, contrat REST et tests HTTP/PostgreSQL |
| `services/payments/` | API FastAPI, contrat OpenAPI généré et tests PostgreSQL des paiements |
| `services/orders/` | API Django, Saga mono-produit et tests avec Inventory et Payments réels |
| `scripts/seed/` | Analyse des CSV Olist : valeurs manquantes, relations, doublons, montants et statuts |
| `data/raw/olist/` | Données source locales, exclues de Git |
| `data/generated/` | Données générées locales, exclues de Git |
| `docs/` | Architecture, rapport de préparation ETL et revue de code |
| `artifacts/validation/PG-T06/` | Guide, validateurs et preuves C1.1 / EC1 |
| `tests/` | Tests de régression des validateurs, sans base requise |

## Démarrage local

Docker Compose utilise un fichier `.env` local non versionné. Les variables attendues sont `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `MONGO_ROOT_USER` et `MONGO_ROOT_PASSWORD`. Les scripts de droits PostgreSQL attendent la base et le propriétaire `aquasave`.

```powershell
docker compose up -d
```

PostgreSQL est publié sur `localhost:5433` et MongoDB sur `localhost:27018`. Compose ne monte pas les scripts SQL d'initialisation : démarrer les conteneurs ne reconstruit pas automatiquement les schémas.

Pour reconstruire et vérifier PostgreSQL, suivre le [guide PG-T06](artifacts/validation/PG-T06/GUIDE_VALIDATION_MANUELLE.md). Le script de partitionnement `05` supprime et recrée deux tables ; la procédure de validation l'exécute uniquement sur une instance temporaire vide.

Le contrôle en lecture seule sur la base de développement utilise aussi `INVENTORY_DB_USER=inventory_service` et `INVENTORY_DB_PASSWORD` dans `.env` :

```powershell
python artifacts/validation/PG-T06/verify_development.py
```

## Inventory — stock et réservations REST

Choix retenus pour le périmètre Ameni : Inventory en **Spring Boot**, Payments en **FastAPI** et Orders en **Django**. Le contrat partagé utilise un `product_id` entier positif de 32 bits. Le service Inventory utilise Java 21, Spring Boot 4.1.0 et JDBC ; les versions des dépendances sont gérées par Spring Boot. Référence : [documentation Spring Boot](https://docs.spring.io/spring-boot/4.1/).

Chaque service dispose de son propre dossier sous `services/`, avec sa configuration, ses dépendances et ses tests. Inventory suit l'architecture suivante dans `src/main/java/fr/aquasave/inventory/` :

```text
InventoryApplication.java
config/
  JsonConfiguration.java
controller/
  InventoryController.java
  InventoryErrors.java
  ReservationController.java
service/
  InventoryService.java
  ReservationService.java
repository/
  InventoryRepository.java
  ReservationRepository.java
entity/
  Warehouse.java
  Stock.java
  Reservation.java
dto/
  CreateReservationRequest.java
  CreateStockRequest.java
  CreateWarehouseRequest.java
  ReservationResponse.java
  StockResponse.java
  WarehouseResponse.java
```

Le controller reçoit les requêtes HTTP et délègue au service. Le service calcule la disponibilité et construit les DTO de réponse. Le repository exécute les requêtes SQL et retourne les entités de persistance du package `entity`, sans dépendance au format JSON. Les DTO définissent les champs exposés par l'API. Les entités sont des records Java immuables, mappés explicitement par JDBC ; le service n'utilise pas JPA. Cette architecture concerne Spring Boot. Pour Python, Payments utilise `routers`, `schemas`, `services`, `clients`, `repositories` et `models` dans son propre dossier ; les prochains services Python suivront cette organisation.

### Rejouer les tests

Prérequis : JDK 21, Docker actif et accès aux dépôts Maven et aux images Docker lors du premier lancement. Le lanceur Maven est inclus : aucune installation globale de Maven n'est nécessaire.

Sous Windows, arrêter une instance lancée avec `java -jar target/...jar` avant de reconstruire ce même JAR : le processus Java garde le fichier ouvert. Le lancement de développement avec `spring-boot:run` ci-dessous évite de verrouiller le JAR.

```powershell
cd services/inventory
.\mvnw.cmd -B -ntp verify
```

Les tests lancent PostgreSQL 16 temporairement avec Testcontainers et appliquent les vrais scripts `00`, `03`, `05`. L'API est interrogée par HTTP sur un port libre avec le compte `inventory_service`. Les données de test sont insérées uniquement dans cette base temporaire, supprimée automatiquement. Aucun fichier `.env` n'est chargé par les tests. Les sorties de compilation et rapports de tests restent dans `target/`, exclu du versionnement.

Validation du 4 décembre 2026 : **34 tests Inventory réussis**, sans échec ni test ignoré. La génération du JAR a d'abord été bloquée par l'ancienne instance Java ; après son arrêt, `package -DskipTests` a généré le JAR avec succès, sans rejouer les tests déjà réussis. Cas couverts : consultation, disponibilité calculée, identifiants invalides, compte technique réel, refus d'écriture en transaction de lecture, isolation des paiements et réponse `503` après retrait temporaire du droit de lecture. Les créations valides, doublons, corps invalides, entrepôts absents, quantités nulles, refus des champs inconnus et créations simultanées sont aussi vérifiés : un seul stock créé en cas de doublon et capacité respectée pour deux produits concurrents. Les **11 tests Python existants** passent également.

### Lancer sur la base de développement

Revue complémentaire du 4 décembre 2026 : **43 tests Inventory réussis**. Les nouveaux cas ont révélé une conversion implicite des nombres JSON en texte et des chaînes en entiers. `config/JsonConfiguration.java` impose maintenant les types du contrat : un nom doit être une chaîne et les quantités/capacités des entiers JSON. Les corps absents, `null`, les tableaux, le JSON mal formé et la reprise après dépassement de capacité sont également vérifiés. Les deux tests concurrents restent des essais avec deux demandes ; ils ne constituent pas encore un test de charge.

La base PostgreSQL existante doit déjà contenir les schémas et le compte Inventory configuré, conformément au guide PG-T06. Depuis `services/inventory`, saisir le mot de passe de ce compte (valeur `INVENTORY_DB_PASSWORD` du `.env` local), puis lancer :

```powershell
$inventoryPassword = Read-Host 'Mot de passe inventory_service' -AsSecureString
$env:INVENTORY_DB_PASSWORD = [System.Net.NetworkCredential]::new('', $inventoryPassword).Password
.\mvnw.cmd spring-boot:run
```

Après arrêt par `Ctrl+C`, effacer la variable du terminal :

```powershell
Remove-Item Env:INVENTORY_DB_PASSWORD
Remove-Variable inventoryPassword
```

Par défaut : écoute locale `127.0.0.1:8081`, base `jdbc:postgresql://localhost:5433/aquasave`, compte `inventory_service`. Variables facultatives : `INVENTORY_DB_URL`, `INVENTORY_DB_USER`, `INVENTORY_HOST`, `INVENTORY_PORT`. Le service n'initialise et ne modifie pas le schéma. Les consultations utilisent des transactions en lecture seule et les créations des transactions en écriture. Le compte reste limité au schéma Inventory.

Dans un autre terminal :

```powershell
Invoke-RestMethod 'http://127.0.0.1:8081/v1/warehouses'
Invoke-RestMethod 'http://127.0.0.1:8081/v1/inventory?product_id=101'
```

Le [contrat OpenAPI](services/inventory/openapi.yaml) décrit les routes GET/POST et les réponses. Les stocks sont renvoyés par entrepôt avec `available_quantity = quantity - reserved_quantity`. Un produit sans stock enregistré renvoie `200 []` ; une quantité disponible nulle reste une ligne de stock. Un identifiant absent ou invalide renvoie `400`, une erreur de lecture PostgreSQL renvoie `503` sans détail SQL.

Les routes `POST /v1/warehouses` et `POST /v1/inventory` renvoient `201` après création. Les corps invalides renvoient `400`, un entrepôt absent `404`, les doublons ou un dépassement de capacité `409`. Le nom d'entrepôt est nettoyé des espaces périphériques ; son unicité est sensible à la casse. Le stock initial exige des identifiants positifs et une quantité entière positive ou nulle ; les champs inconnus sont refusés, notamment `reserved_quantity` qui vaut toujours zéro à la création. Un stock existant ne peut pas être écrasé par cette route. Un verrou sur l'entrepôt protège la capacité totale contre les créations concurrentes.

Exemple manuel de création, à exécuter volontairement sur la base de développement (ces commandes ajoutent des données) :

```powershell
$warehouseBody = @{ name = 'Entrepot demo'; capacity_units = 100 } | ConvertTo-Json
$warehouse = Invoke-RestMethod 'http://127.0.0.1:8081/v1/warehouses' -Method Post -ContentType 'application/json' -Body $warehouseBody
$stockBody = @{ product_id = 101; warehouse_id = $warehouse.id; quantity = 10 } | ConvertTo-Json
Invoke-RestMethod 'http://127.0.0.1:8081/v1/inventory' -Method Post -ContentType 'application/json' -Body $stockBody
Invoke-RestMethod 'http://127.0.0.1:8081/v1/inventory?product_id=101'
```

Un second envoi pour le même nom d'entrepôt ou couple produit/entrepôt reçoit `409` et conserve les données initiales. Lors de la vérification locale de cette version, seuls des POST avec un corps vide ont été envoyés à la base de développement : `400` confirmé pour les deux routes, sans création.

La mise à jour du stock (`PUT`), l'authentification Gateway et l'instrumentation restent à intégrer. La validation de l'existence du produit dans Catalog reste aussi à brancher avec Ikram. L'API est destinée au développement local à ce stade.

### Réservations, confirmation et libération

| Route | Effet | Réponse |
|---|---|---|
| `POST /v1/reservations` | Réserver la quantité disponible, sans diminuer le stock physique | `201` pour une création, `200` pour une demande rejouée |
| `POST /v1/reservations/{id}/confirm` | Décrémenter le stock physique et le compteur réservé | `200`, y compris si déjà confirmée |
| `POST /v1/reservations/{id}/release` | Décrémenter uniquement le compteur réservé | `200`, y compris si déjà libérée |

Le corps de création exige `order_id`, `product_id`, `warehouse_id`, `quantity` (entiers positifs) et l'en-tête `Idempotency-Key` (1 à 200 caractères ASCII imprimables, sans espace). Les clés sont sensibles à la casse et uniques pour toutes les réservations. Elles sont conservées dans PostgreSQL sans expiration automatique : l'idempotence ne dépend pas de la mémoire du service. Rejouer la même clé et les mêmes champs renvoie la réservation dans son état courant, même après confirmation ou libération. Changer un champ avec cette clé renvoie `409`.

Les transactions rendent indissociables le compteur de stock et la réservation. Une mise à jour SQL conditionnelle empêche de réserver au-delà du disponible ; un verrou sur la réservation sérialise ses confirmations et libérations. Après `confirmed`, une libération renvoie `409` ; après `released`, une confirmation renvoie `409`. Une erreur annule la transaction : un échec de réservation ne conserve ni ligne ni clé ; la même demande peut être retentée.

Une quantité insuffisante renvoie `409`, un stock ou une réservation inexistant `404`, les corps, UUID et clés invalides `400`. Les erreurs d'accès aux données renvoient `503` sans détail SQL. `order_id` est une référence applicative : l'existence de la commande sera contrôlée par le futur service Orders, sans accès direct au schéma Orders depuis Inventory.

Exemple manuel après création du stock (ajoute puis libère une réservation) :

```powershell
$reservationBody = @{ order_id = 900; product_id = 101; warehouse_id = $warehouse.id; quantity = 2 } | ConvertTo-Json
$headers = @{ 'Idempotency-Key' = 'demo-order-900-line-1' }
$reservation = Invoke-RestMethod 'http://127.0.0.1:8081/v1/reservations' -Method Post -ContentType 'application/json' -Headers $headers -Body $reservationBody
# Même demande : même réservation, sans nouveau prélèvement du disponible.
Invoke-RestMethod 'http://127.0.0.1:8081/v1/reservations' -Method Post -ContentType 'application/json' -Headers $headers -Body $reservationBody
Invoke-RestMethod "http://127.0.0.1:8081/v1/reservations/$($reservation.id)/release" -Method Post
```

Validation de ce lot le 4 décembre 2026 : **76 tests Inventory réussis, aucun échec ni test ignoré**, et JAR produit par `verify`. Parmi les nouveaux cas : 16 demandes sur 8 unités disponibles (8 créations et 8 refus), 12 demandes avec une même clé (une seule création), clé réutilisée avec un champ différent, clé concurrente entre produits, confirmation/libération répétée ou concurrente et annulation de la modification du stock si l'enregistrement de l'état final échoue. Les **11 tests Python existants** passent également. Les créations et transitions valides ont été exercées uniquement sur PostgreSQL temporaire. Ces essais de concurrence ne remplacent pas le test de charge chiffré prévu dans le plan de travail.

Les réservations n'expirent pas automatiquement. La libération après refus de paiement sera déclenchée par la Saga Orders ; les remboursements après confirmation et la publication d'événements restent à concevoir dans les lots suivants.

Vérification sur la base de développement le 4 décembre 2026 : connexion avec `inventory_service` en lecture seule, `GET /v1/warehouses` et `GET /v1/inventory?product_id=101` en `200` avec listes vides, conformes aux tables alors vides. Les identifiants absent, nul et texte renvoient `400`. Les entrepôts et stocks ont été comparés avant/après les appels : données inchangées. Ce contrôle confirme le branchement réel ; les calculs sur stocks non vides sont couverts par les tests d'intégration temporaires. Le client `psql` Windows étant bloqué par la stratégie d'exécution locale lors de ce contrôle, les lectures de comparaison ont été faites avec le client du conteneur PostgreSQL, en TCP avec le compte Inventory.

## Payments — FastAPI

Le [guide Payments](services/payments/README.md) décrit les dépendances, la migration SQL, les tests, le lancement et les erreurs. Le service expose `POST /v1/payments` avec une clé d'idempotence et `GET /v1/payments/{id}`. Il simule un paiement EUR accepté jusqu'à **20 000 centimes inclus**, refusé au-dessus. Un refus est persisté avec `status=failed`, et non annoncé comme un paiement accepté.

Validation du 4 décembre 2026 : **64 tests Payments réussis**, dont concurrence, absence de double paiement, limites, rollback et erreurs ; les **11 tests Python historiques** passent aussi. Les tests utilisent uniquement PostgreSQL temporaire. La migration `06_payments_currency.sql` a été appliquée sur la table de développement vide, sans créer ni modifier de paiement. Le compte existant `payments_service` a été vérifié et le `.env` conservé. API locale : `http://127.0.0.1:8082`, documentation interactive : `http://127.0.0.1:8082/docs`.

## Orders — Django

Le [guide Orders](services/orders/README.md) décrit le parcours EUR mono-produit, les prérequis, la migration `07`, le contrat et la reprise. Routes : `POST /v1/orders` avec une clé d'idempotence et `GET /v1/orders/{order_id}`. Orders réserve le stock, appelle Payments, puis confirme l'achat ou libère la réservation en cas de refus. Le prix est fourni pour la démonstration ; sa validation par Catalog reste à intégrer.

Validation du 4 décembre 2026 : **47 tests Orders réussis**, avec les vrais services Inventory et Payments reliés à PostgreSQL temporaire. Ils couvrent les parcours acceptés/refusés, la concurrence, les pertes de checkpoint, les pannes et la reprise après paiement sans double effet. Le contrôle Django ne signale aucun problème. La migration `07` a été appliquée sans modifier les commandes, paiements ou compteurs de stock existants ; aucune commande de démonstration n'a été créée sur la base de développement. API locale : `http://127.0.0.1:8083`, contrat : `http://127.0.0.1:8083/openapi.json`.

## Contrôles Olist et tests

Les scripts utilisent uniquement la bibliothèque standard Python et retrouvent les CSV depuis leur emplacement dans le dépôt.

```powershell
python scripts/seed/analyze_olist.py
python scripts/seed/validate_olist.py
python scripts/seed/check_duplicates.py
python scripts/seed/check_amounts.py
python scripts/seed/check_order_status.py
python -B -m unittest discover -s tests -v
```

Les scripts Olist produisent des diagnostics exploratoires : un lancement réussi ne signifie pas que toutes les données sont propres. Les règles de transformation et de chargement restent à développer.

## Avancement Ameni — PostgreSQL

### Preuve des performances : index et partitionnement

```powershell
python -B scripts/seed/benchmark_postgres.py
python -B -m unittest discover -s tests -v
```

Prérequis du benchmark : Docker actif et image `postgres:16` disponible localement. Le script reconstruit le schéma `00` puis le partitionnement `05` dans un conteneur jetable sans réseau, sans port publié et sans volume du projet. Il ne se connecte pas à la base de développement. Les données synthétiques sont générées directement en SQL : 10 000 clients et 240 000 commandes réparties sur les 24 mois de 2026–2027.

La requête retrouve une commande du client 42 en juin 2026. Le script retire l'index `idx_orders_customer_date` uniquement dans cette base temporaire, mesure la requête, puis recrée l'index existant dans le schéma et recommence. Chaque cas comporte un échauffement puis cinq `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`. Les plans, temps, résultats et contrôles sont conservés dans un seul [fichier de preuve](artifacts/validation/postgres_performance.json), remplacé à chaque exécution.

Résultat du 4 décembre 2026, PostgreSQL 16.14 :

| Contrôle | Résultat observé |
|---|---|
| Volume chargé | 240 000 commandes |
| Avant index | `Seq Scan`, médiane d'exécution 0,978 ms |
| Après index | `Index Scan`, médiane d'exécution 0,036 ms |
| Résultat métier | Même ligne avant et après : commande 50042, montant 1 500 centimes |
| Élagage des partitions | Seule `orders_2026_06` est consultée dans les deux cas |
| Nettoyage | Conteneur temporaire supprimé |
| Tests automatisés | 11 tests réussis, dont rejet d'un résultat vide, d'un index absent et d'une partition supplémentaire ; nettoyage après délai dépassé |

Ces durées concernent l'exécution SQL avec cache chaud, un client et des données synthétiques. Elles varient selon la machine et ne mesurent pas la latence HTTP. Aucun seuil de rapidité n'est imposé au test ; celui-ci vérifie les résultats, les plans et le nettoyage. La tâche de performances complète reste ouverte : charge simultanée, latence, erreurs, absence de survente et de double paiement restent à vérifier avec les API métier.

### Rôle des tables et contraintes (C1.1)

| Tables | Besoin métier et justification |
|---|---|
| `auth.users`, `auth.roles`, `auth.user_roles` | Séparer les comptes et les rôles permet plusieurs rôles par compte. Email et nom de rôle uniques ; clé composée de l'association et clés étrangères pour éviter doublons et références inexistantes. |
| `inventory.warehouses`, `inventory.stock` | Un produit peut être présent dans plusieurs entrepôts : stock identifié par `(product_id, warehouse_id)`. Quantités positives ou nulles et réservation inférieure ou égale au stock. La capacité est positive ; son respect cumulé est contrôlé sous verrou par l'API d'initialisation. Les écritures SQL directes ne sont pas couvertes par ce contrôle applicatif. |
| `inventory.stock_reservations` | Conserver le suivi des réservations séparément du stock. Quantité strictement positive, statuts contrôlés et clé d'idempotence unique. La FK composée impose un stock existant ; les transactions Inventory assurent la cohérence entre le compteur et les transitions de réservation. Les écritures SQL directes restent hors de ce contrôle applicatif. |
| `orders.customers`, `orders.orders`, `orders.order_items` | Séparer le client, l'en-tête et les lignes évite de répéter les informations client à chaque article. Montants en centimes et quantités contrôlés. Après `05`, la FK `(order_id, order_created_at)` rattache chaque ligne à la bonne commande partitionnée. La somme des lignes doit encore être contrôlée par le service. |
| `payments.payments` | Isoler l'état des paiements et leur clé d'idempotence du cycle de commande. L'API exige une clé et un montant strictement positif ; PostgreSQL en garantit l'unicité. Après `06`, la devise est obligatoire (EUR/BRL) et un index unique interdit deux paiements EUR acceptés pour une commande, même avec des clés différentes. Les paiements multiples de l'historique BRL restent possibles. |

Les schémas séparent les responsabilités et permettent les droits par service. Les produits restent dans MongoDB : aucun lien PostgreSQL ne peut en vérifier directement l'existence. Le format partagé de `product_id` reste à convenir avec Ikram avant les API (entier SQL actuel, identifiant source Olist textuel). Les dates Olist historiques utilisent actuellement la partition `DEFAULT`, les partitions mensuelles couvrant 2026–2027.

Le format entier de `product_id` est confirmé. Inventory, le paiement simulé EUR et la Saga Orders mono-produit sont implémentés et testés. Le contrat reste à partager avec Ikram pour intégrer Catalog et vérifier les prix. La mise à jour du stock (`PUT`), le chargement Olist avec Idriss, la sauvegarde/restauration, les événements, l'instrumentation et les mesures de charge/reprise restent à réaliser et à tester séparément.

## Documentation et preuves

- [Architecture existante et cible](docs/architecture/architecture.mmd)
- [Rapport de préparation ETL Olist](docs/reports/AquaSave_Rapport_Preparation_ETL_Olist.pdf)
- [Revue de code et nettoyage](docs/REVUE_CODE.md)
- [Reconstruction isolée PG-T06](artifacts/validation/PG-T06/run-20261113T203403Z/rapport.md)
- [Connexion Inventory à la base de développement](artifacts/validation/PG-T06/development-20261113T203907Z/rapport.md)

Ne pas versionner `.env`, les CSV source, les données générées ni les sauvegardes locales.

Les preuves PG-T06 conservent un `rapport.md` lisible et un `results.json` complet par exécution. Les journaux individuels, dont le contenu était entièrement dupliqué dans le JSON, ont été supprimés ; le validateur ne les recrée plus.
