# AquaSave Orders — Django

Premier parcours **EUR, un produit et un entrepôt par commande**. Orders réserve le stock, demande un paiement, puis confirme la réservation si le paiement est accepté ou la libère s'il est refusé. Chaque étape est persistée pour permettre une reprise sans double effet.

Le prix `unit_price_cents` est fourni par l'appelant pour cette démonstration. La validation du prix et de l'état du produit auprès de Catalog reste à intégrer avant un usage réel. L'authentification Gateway reste aussi à brancher.

## Organisation

```text
orders/
  routers/        # Routes Django, contrat OpenAPI et erreurs HTTP
  schemas/        # Validation Pydantic stricte des entrées/sorties
  services/       # Saga et erreurs métier
  clients/        # PostgreSQL et clients HTTP Inventory/Payments
  repositories/   # SQL paramétré et transactions locales
  models/         # Modèle immuable du parcours persisté
  config.py       # Paramètres des connexions
  settings.py     # Configuration Django
manage.py
tests/            # Tests avec les vrais services et PostgreSQL temporaire
```

Django gère HTTP. L'accès aux tables existantes utilise psycopg, afin de conserver explicitement la clé composée `(order_id, order_created_at)` et le partitionnement. Aucune migration Django ne reconstruit ces tables.

## Installer et tester

Prérequis : Python 3.14, JDK 21, Docker actif, image `postgres:16` disponible, JAR Inventory construit et à jour. Les tests échouent explicitement si le JAR est absent ou plus ancien que ses sources.

Depuis `services/orders` :

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
docker pull postgres:16
.\.venv\Scripts\python.exe -B manage.py check
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short
```

Pour reconstruire Inventory, utiliser son lanceur Maven depuis `services/inventory` (`.\mvnw.cmd -B -ntp verify`). Sous Windows, arrêter d'abord l'instance lancée sur ce JAR pour libérer le fichier.

Les tests créent un PostgreSQL 16 unique en mémoire, avec port temporaire lié à localhost. Ils appliquent les vrais scripts `00 → 03 → 05 → 06 → 07`, créent des identifiants techniques temporaires et lancent de vrais processus Inventory et Payments sur des ports libres. Les requêtes Django de test appellent ces deux services par HTTP ; les écritures sont vérifiées dans PostgreSQL. Ni les instances de développement, ni leurs volumes, ni le `.env` du projet ne sont utilisés par les tests.

**Validation du 4 décembre 2026 : 47 tests réussis, aucun avertissement ; contrôle Django sans problème et `pip check` sans conflit.** Cas couverts :

- Achat accepté : une commande, une ligne, une réservation confirmée, un paiement accepté.
- Paiement refusé : réservation libérée, stock physique conservé, commande `payment_failed`.
- Demandes rejouées, paramètres modifiés, redémarrage du contexte Orders et concurrence sur les clés.
- Dix commandes concurrentes pour 20 unités, à raison de 3 par commande : six acceptées, quatre annulées pour stock indisponible, aucune survente.
- Pertes de checkpoint après les effets distants, réponse de paiement perdue, échec au commit de la création locale.
- Arrêt réel de Payments et d'Inventory, circuit ouvert, reprise après redémarrage, y compris si le paiement est déjà accepté.
- Validation, taille maximale du corps, erreurs génériques, isolation du rôle et saturation du pool.

Ces essais ne remplacent pas un test de charge chiffré ni une mesure des objectifs de reprise. Les processus et le conteneur temporaires sont supprimés à la fin.

## Migration et lancement local

La [migration 07](../../database/postgres/07_orders_checkout.sql) ajoute uniquement `orders.checkout_requests` et ses droits, sans modifier les commandes existantes. Elle exige le partitionnement `05` déjà appliqué. Elle a été appliquée sur la base de développement le 4 décembre 2026 ; commandes, lignes, paiements et compteurs de stock ont été comparés avant/après et sont inchangés.

Pour la rejouer sur une installation reconstruite, depuis la racine `Ecomapp` :

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new()
Get-Content database/postgres/07_orders_checkout.sql -Raw -Encoding UTF8 |
  docker exec -i aquasave-postgres psql -X -U aquasave -d aquasave -v ON_ERROR_STOP=1
```

Lancer Inventory sur 8081 et Payments sur 8082 selon leurs guides. Puis, depuis `services/orders`, avec le mot de passe déjà configuré pour `orders_service` (`ORDERS_DB_PASSWORD` du `.env` local) :

```powershell
$ordersPassword = Read-Host 'Mot de passe orders_service' -AsSecureString
$env:ORDERS_DB_PASSWORD = [System.Net.NetworkCredential]::new('', $ordersPassword).Password
.\.venv\Scripts\python.exe -B manage.py runserver 127.0.0.1:8083 --noreload
```

Après arrêt par `Ctrl+C`, effacer les variables du terminal :

```powershell
Remove-Item Env:ORDERS_DB_PASSWORD
Remove-Variable ordersPassword
```

Variables facultatives : `ORDERS_DB_HOST` (127.0.0.1), `ORDERS_DB_PORT` (5433), `ORDERS_DB_NAME` (aquasave), `ORDERS_DB_USER` (obligatoirement orders_service), `INVENTORY_URL` (http://127.0.0.1:8081), `PAYMENTS_URL` (http://127.0.0.1:8082). Le service ne lit pas `.env` implicitement, ne charge pas de données et n'applique pas de migration au démarrage.

## Contrat et reprise

Contrat généré depuis les schemas : [OpenAPI](http://127.0.0.1:8083/openapi.json).

| Route / situation | Résultat |
|---|---|
| `POST /v1/orders` avec `Idempotency-Key` | `201` pour une nouvelle commande terminée ; vérifier `status=paid` ou `payment_failed` |
| Même clé et mêmes champs | `200`, résultat existant ou reprise depuis le dernier checkpoint |
| Même clé et un champ différent | `409` |
| Stock absent ou insuffisant | `409`, commande `cancelled`, aucun paiement ; ce résultat est conservé |
| Client absent | `404`, aucune commande créée |
| Corps ou clé invalide | `422` ; aucun corps brut ni valeur de clé renvoyé |
| Mauvais type de contenu / corps dépassant 16 Kio | `415` / `413` |
| Dépendance ou PostgreSQL indisponible, circuit ouvert, demande déjà en cours | `503`, rejouer la même demande et la même clé |
| Erreur interne | `500`, message générique sans SQL ni trace |
| `GET /v1/orders/{order_id}` | `200`, avancement enregistré ; `404` si inconnu du parcours Orders |

Les clés comportent de 1 à 200 caractères ASCII imprimables, sans espace, et sont sensibles à la casse. Les montants sont entiers et strictement positifs, le total doit tenir dans un entier PostgreSQL 32 bits. Seule la devise EUR est acceptée. Le client et le stock doivent préexister : aucun client, produit ni stock n'est inventé par Orders.

Chaque commande reçoit des clés interservices stables dérivées de son identifiant. Un verrou PostgreSQL par clé sérialise ses orchestrateurs ; les transactions SQL locales sont terminées avant les appels HTTP. Les checkpoints sont `created → reserved → payment_succeeded → confirmed` ou `created → reserved → payment_failed → released`. La création de la commande, de sa ligne et du suivi est atomique.

Si le paiement est inconnu à cause d'une panne, la commande reste `pending` et la réservation reste protégée. Orders **ne libère pas le stock tant que ce paiement peut avoir été accepté** : la demande rejouée récupère le résultat via la même clé de paiement. Si le paiement est accepté mais Inventory indisponible, la confirmation sera retentée sans nouveau paiement. Un GET consulte uniquement ; la reprise est déclenchée par le POST identique. Il n'y a pas encore de reprise automatique en arrière-plan.

Les clients HTTP effectuent au maximum deux tentatives sur les appels idempotents, avec délais de connexion de 1 s et lecture/écriture de 3 s. Chaque dépendance dispose d'un bulkhead de 5 appels et d'un circuit ouvert après 3 échecs consécutifs ; après 5 s, une seule sonde est autorisée avant fermeture ou réouverture. Le pool PostgreSQL est limité à 5 connexions et 20 demandes en attente (délai de 3 s). Un verrou de parcours occupé est attendu au maximum 1 s.

## Exemple manuel

Cet exemple crée volontairement une commande. Choisir les identifiants d'un client existant et d'un stock initialisé via Inventory ; adapter les valeurs ci-dessous. Aucun client ni achat de démonstration n'a été créé par l'agent sur la base de développement.

```powershell
$body = @{ customer_id = 1; product_id = 101; warehouse_id = 1; quantity = 2; unit_price_cents = 750; currency = 'EUR' } | ConvertTo-Json
$headers = @{ 'Idempotency-Key' = 'demo-order-1' }
$order = Invoke-RestMethod 'http://127.0.0.1:8083/v1/orders' -Method Post -ContentType 'application/json' -Headers $headers -Body $body
Invoke-RestMethod "http://127.0.0.1:8083/v1/orders/$($order.order_id)"
# Rejouer le POST initial avec les mêmes variables ne crée aucun achat supplémentaire.
```

Pour tester un refus avec une nouvelle commande et une nouvelle clé, utiliser un total supérieur à 20 000 centimes, puis vérifier `payment_failed` et l'absence de stock encore réservé.

## À intégrer ensuite

Prix vérifié auprès de Catalog, JWT et droits Gateway, panier multi-produits, événements/outbox, métriques/traces et reprise automatique. Les remboursements après confirmation ne font pas partie de cette Saga initiale. Le serveur Django lancé ci-dessus est un serveur de développement local.
