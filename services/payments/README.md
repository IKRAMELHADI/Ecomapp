# AquaSave Payments — FastAPI

Simulateur de paiement en EUR. Montants entiers en centimes : **1 à 20 000 inclus acceptés**, au-dessus refusés. Aucun fournisseur bancaire n'est appelé. Le service utilise exclusivement le rôle PostgreSQL `payments_service`.

## Organisation

```text
payments/
  main.py                 # Fabrique FastAPI et cycle de vie du pool PostgreSQL
  config.py               # Configuration explicite par variables d'environnement
  routers/                # Routes HTTP et réponses d'erreur
  schemas/                # Corps, réponses et validation Pydantic stricte
  services/               # Simulation, transactions et idempotence
  clients/                # Configuration du client et pool PostgreSQL
  repositories/           # Requêtes SQL paramétrées, conversion vers les modèles
  models/                 # Modèle Payment persisté, indépendant de HTTP
tests/                    # Tests avec PostgreSQL temporaire
```

Le repository retourne des objets `Payment` immuables définis dans `models`, plutôt que des dictionnaires SQL exposés aux autres couches. Les `schemas` définissent séparément le contrat HTTP. `clients/postgres.py` centralise les connexions, délais et limites du pool ; aucune requête métier n'y est exécutée. Le cycle de vie du client est géré par `main.py`.

## Installer et tester

Depuis `services/payments`, avec Python 3.14 (version utilisée pour la validation) :

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
docker pull postgres:16
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider
```

Les tests nécessitent Docker actif et son image `postgres:16` locale. Ils créent un conteneur PostgreSQL 16 unique, en mémoire, avec port temporaire lié à `127.0.0.1`. Ils appliquent les vrais scripts `00 → 03 → 05 → 06` et se connectent à l'API avec le rôle technique. Les données de test, y compris les pannes et modifications de droits, concernent seulement ce conteneur. Le nettoyage est vérifié à la fin. Aucun `.env` du projet n'est lu par les tests.

Validation du 4 décembre 2026 : **64 tests réussis**, aucun ignoré, aucun avertissement. Ils couvrent les limites à 199,99 €, 200 € et 200,01 €, les types JSON stricts, les doublons, les demandes concurrentes, l'isolation du rôle, les erreurs SQL, l'échec au commit, les indisponibilités et la reprise après saturation du pool. Les essais concurrents utilisent jusqu'à 12 appels ; le test de charge chiffré du plan reste distinct. `pip check` ne signale aucun conflit de dépendances.

## Préparer PostgreSQL

La [migration 06](../../database/postgres/06_payments_currency.sql) ajoute une devise obligatoire, sans valeur par défaut. Elle s'arrête et annule ses changements si des paiements existants n'ont pas de devise renseignée : qualifier d'abord chaque ligne avec sa devise réelle. Elle conserve les paiements historiques BRL et autorise plusieurs paiements BRL pour une commande Olist. Le simulateur crée uniquement de l'EUR ; aucune conversion BRL/EUR n'est effectuée.

La migration impose au maximum un paiement EUR `succeeded` par commande, même avec des clés d'idempotence différentes. Un refus peut être suivi d'un nouvel essai avec une nouvelle clé ; les refus ne sont pas des débits.

Sur la base de développement déjà reconstruite, depuis la racine `Ecomapp` et avec son propriétaire `aquasave` :

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new()
Get-Content database/postgres/06_payments_currency.sql -Raw -Encoding UTF8 |
  docker exec -i aquasave-postgres psql -X -U aquasave -d aquasave -v ON_ERROR_STOP=1
```

Cette migration a été appliquée à la table de développement vide le 4 décembre 2026. Aucune ligne de paiement n'a été créée ou modifiée. Les scripts `00`, `03`, `05`, le fichier `.env` et les mots de passe existants n'ont pas été modifiés.

## Lancer le service

Depuis `services/payments`, saisir le mot de passe déjà configuré pour `payments_service` (valeur `PAYMENTS_DB_PASSWORD` du `.env` local) :

```powershell
$paymentsPassword = Read-Host 'Mot de passe payments_service' -AsSecureString
$env:PAYMENTS_DB_PASSWORD = [System.Net.NetworkCredential]::new('', $paymentsPassword).Password
.\.venv\Scripts\python.exe -B -m uvicorn payments.main:create_app --factory --host 127.0.0.1 --port 8082
```

Après arrêt par `Ctrl+C` :

```powershell
Remove-Item Env:PAYMENTS_DB_PASSWORD
Remove-Variable paymentsPassword
```

Valeurs par défaut : `PAYMENTS_DB_HOST=127.0.0.1`, `PAYMENTS_DB_PORT=5433`, `PAYMENTS_DB_NAME=aquasave`, `PAYMENTS_DB_USER=payments_service`. Un mot de passe absent ou un autre rôle empêchent le démarrage. Aucun script SQL ni chargement de données n'est lancé au démarrage.

Le contrat OpenAPI est généré directement depuis le code : [Swagger](http://127.0.0.1:8082/docs), [OpenAPI JSON](http://127.0.0.1:8082/openapi.json). Aucun fichier de contrat en double n'est maintenu.

## Routes et erreurs

| Route / situation | Résultat |
|---|---|
| `POST /v1/payments` avec `Idempotency-Key` | `201`, paiement créé avec `status=succeeded` ou `failed` |
| Même clé et mêmes champs | `200`, même paiement et même identifiant, sans nouvel effet |
| Même clé, montant ou commande différent | `409` |
| Nouveau paiement EUR accepté pour une commande déjà payée | `409` |
| `GET /v1/payments/{id}` | `200`, consultation en transaction de lecture seule |
| Paiement inexistant | `404` |
| Corps, identifiant, devise ou clé invalide | `422`, champs et types d'erreurs indiqués |
| PostgreSQL indisponible, accès refusé ou délai d'attente du pool dépassé | `503` |
| Erreur SQL interne ou échec au commit | `500`, transaction annulée |

Un refus au-dessus de 200 € est un résultat métier : `201` avec `status=failed` et `decline_reason=amount_exceeds_limit`. Il ne doit pas être interprété comme un paiement accepté par Orders. Les clés sont sensibles à la casse, persistées en PostgreSQL sans expiration automatique, de 1 à 200 caractères ASCII imprimables sans espace. Leur protection survit au redémarrage du service. Le pool contient au maximum 5 connexions, attend au plus 3 secondes et limite sa file d'attente à 20 demandes ; les requêtes SQL et attentes de verrous ont également un délai de 3 secondes.

Les erreurs utilisent `application/problem+json`. Elles ne renvoient ni requête SQL, ni trace, ni mot de passe, ni valeur de clé ou corps brut. Exemple :

```json
{"type":"about:blank","title":"Conflit de paiement","status":409,"detail":"Cette clé d'idempotence correspond à une autre demande.","instance":"/v1/payments"}
```

Exemple manuel (crée volontairement un paiement de démonstration ; ne pas choisir une commande réelle pour cet essai) :

```powershell
$body = @{ order_id = 900; amount_cents = 1500; currency = 'EUR' } | ConvertTo-Json
$headers = @{ 'Idempotency-Key' = 'demo-payment-order-900' }
$payment = Invoke-RestMethod 'http://127.0.0.1:8082/v1/payments' -Method Post -ContentType 'application/json' -Headers $headers -Body $body
Invoke-RestMethod "http://127.0.0.1:8082/v1/payments/$($payment.id)"
# Rejouer le POST initial retourne le même paiement sans le recréer.
```

## Limites de ce lot

Le service est destiné au développement local : JWT, contrôle des rôles via Gateway, événements, remboursement et Saga Orders restent à intégrer. `order_id` est une référence applicative ; Orders devra contrôler l'existence de la commande et son montant. Le refus automatique à 200 € concerne seulement le simulateur EUR ; l'historique BRL reste consultable et sera chargé par le futur ETL avec ses dates et identifiants source.
