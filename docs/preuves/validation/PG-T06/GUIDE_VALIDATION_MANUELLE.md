# PG-T06 — Reconstruction et validation manuelle de PostgreSQL

Ce guide décrit la validation préalable à Inventory et les preuves à conserver pour le critère C1.1 de la grille EC1. Le backend Spring Boot sera développé dans INV-01 et les tâches suivantes.

## 1. Repères et prérequis

- Exécuter les commandes depuis `C:\Users\User\Desktop\MS_Efrei\Data_Use_Case\Ecomapp`.
- Docker Desktop doit être démarré et le client `psql` installé.
- **PowerShell** affiche une invite comme `PS C:\...>` et reçoit les commandes `docker` et les lancements de programmes.
- **psql** affiche une invite comme `aquasave=#` ou `aquasave=>` et reçoit les requêtes SQL et les commandes commençant par `\`.
- Ne pas copier les invites ni les sorties attendues dans le terminal.
- Saisir chaque commande `\set`, `\password`, `\r` ou `\q` seule sur sa ligne, puis appuyer sur Entrée.

Le script `03_create_roles.sql` attend une base **aquasave** et un rôle propriétaire **aquasave**. Les privilèges par défaut concernent les objets créés par ce rôle. Le script crée les comptes techniques, mais ne définit pas leurs mots de passe.

Appliquer les scripts dans l'ordre **00 → 03 → 05**, avant toute insertion. Le script `05_partitioning.sql` supprime et recrée les tables de commandes et d'articles : il doit être exécuté uniquement sur l'instance temporaire de ce guide.

La base de développement existante reste sur le port **5433**. L'instance temporaire reçoit un autre port libre et utilise un stockage en mémoire indépendant. Aucune modification de `.env`, de Compose ou des scripts SQL n'est nécessaire.

## 2. Créer l'instance temporaire — PowerShell

Ce bloc se place dans le projet et prépare un nom unique pour le conteneur de validation.

```powershell
cd C:\Users\User\Desktop\MS_Efrei\Data_Use_Case\Ecomapp
$testContainer = "pg-t06-manual-" + (Get-Date -Format "yyyyMMddHHmmss")
```

Ce bloc crée PostgreSQL 16 avec la base et le propriétaire attendus, un port localhost libre et un stockage temporaire distinct des volumes existants.

```powershell
$previousPostgresPassword = $env:POSTGRES_PASSWORD
$env:POSTGRES_PASSWORD = [guid]::NewGuid().ToString("N")

docker run -d --name $testContainer `
  --mount "type=tmpfs,destination=/var/lib/postgresql/data" `
  -p "127.0.0.1::5432" `
  -e POSTGRES_DB=aquasave `
  -e POSTGRES_USER=aquasave `
  -e POSTGRES_PASSWORD `
  -e POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256 `
  postgres:16

if ($null -eq $previousPostgresPassword) {
    Remove-Item Env:POSTGRES_PASSWORD
} else {
    $env:POSTGRES_PASSWORD = $previousPostgresPassword
}
Remove-Variable previousPostgresPassword
```

Attendu : Docker affiche l'identifiant du nouveau conteneur. Le mot de passe administrateur temporaire n'est pas affiché.

Ce bloc affiche le port réellement attribué et vérifie que le serveur accepte les connexions TCP.

```powershell
docker port $testContainer 5432/tcp
docker exec $testContainer pg_isready -h 127.0.0.1 -U aquasave -d aquasave
```

Attendu : `127.0.0.1:<port>` et `accepting connections`. Si le serveur démarre encore, attendre quelques secondes et relancer la vérification.

Ce bloc mémorise automatiquement le port affiché pour éviter d'utiliser un numéro provenant d'une ancienne exécution.

```powershell
$testPort = [int]((docker port $testContainer 5432/tcp).Trim().Split(':')[-1])
Write-Host "Port de test : $testPort"
```

## 3. Reconstruire la base vide — PowerShell

Ce bloc transmet le snapshot SQL à l'instance temporaire et arrête l'exécution du script à la première erreur.

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new()

Get-Content database/postgres/00_schema_snapshot.sql -Raw -Encoding UTF8 |
  docker exec -i $testContainer psql -X -U aquasave -d aquasave -v ON_ERROR_STOP=1

$LASTEXITCODE
```

Attendu : code `0`, sans `ERROR`. Le client doit comprendre les commandes `\restrict` et `\unrestrict` présentes dans le snapshot.

Ce bloc crée les rôles techniques et leur attribue les droits sur les objets existants et futurs.

```powershell
Get-Content database/postgres/03_create_roles.sql -Raw -Encoding UTF8 |
  docker exec -i $testContainer psql -X -U aquasave -d aquasave -v ON_ERROR_STOP=1

$LASTEXITCODE
```

Attendu : code `0`, sans `ERROR`.

Ce bloc reconstruit les commandes et articles vides pour mettre en place les partitions et la clé étrangère composite.

```powershell
Get-Content database/postgres/05_partitioning.sql -Raw -Encoding UTF8 |
  docker exec -i $testContainer psql -X -U aquasave -d aquasave -v ON_ERROR_STOP=1

$LASTEXITCODE
```

Attendu : code `0` et `COMMIT`. Si un script échoue, arrêter la procédure et noter son nom, l'erreur exacte et la correction proposée ; ne pas poursuivre les insertions.

## 4. Vérifier la structure — psql administrateur

Ce bloc ouvre une session administrateur uniquement sur le conteneur temporaire.

```powershell
docker exec -it $testContainer psql -X -U aquasave -d aquasave
```

Les blocs suivants sont à saisir **dans psql**.

Cette commande désactive le défilement par pages pour faciliter la lecture des résultats.

```text
\pset pager off
```

Cette commande active les erreurs détaillées, notamment les codes SQLSTATE.

```text
\set VERBOSITY verbose
```

Cette requête vérifie la base, l'utilisateur courant et la version du serveur.

```sql
SELECT current_database(), current_user, version();
```

Attendu : base `aquasave`, utilisateur `aquasave` et serveur PostgreSQL `16.x`.

Cette requête liste les quatre schémas métier attendus.

```sql
SELECT nspname
FROM pg_namespace
WHERE nspname IN ('auth', 'inventory', 'orders', 'payments')
ORDER BY 1;
```

Attendu : `auth`, `inventory`, `orders`, `payments`, soit **4 lignes**.

Cette requête liste les tables métier en excluant les partitions physiques.

```sql
SELECT n.nspname AS schema, c.relname AS table_metier
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN ('auth', 'inventory', 'orders', 'payments')
  AND c.relkind IN ('r', 'p')
  AND NOT c.relispartition
ORDER BY 1, 2;
```

Attendu : **10 tables** :

| Schéma | Tables |
|---|---|
| auth | roles, user_roles, users |
| inventory | stock, stock_reservations, warehouses |
| orders | customers, order_items, orders |
| payments | payments |

## 5. Vérifier les contraintes de stock — même session psql

Ce bloc crée un entrepôt et une ligne de stock respectant les contraintes.

```sql
INSERT INTO inventory.warehouses(id, name, capacity_units)
VALUES (1, 'Entrepôt test manuel', 100);

INSERT INTO inventory.stock(
    product_id, warehouse_id, quantity, reserved_quantity
)
VALUES (101, 1, 10, 2);

SELECT * FROM inventory.stock;
```

Attendu : deux messages `INSERT 0 1`, puis une ligne `101 | 1 | 10 | 2`.

Exécuter les trois tests suivants **séparément et sans transaction commune** : les erreurs sont attendues.

Cette insertion vérifie qu'une quantité de stock négative est rejetée.

```sql
INSERT INTO inventory.stock(
    product_id, warehouse_id, quantity, reserved_quantity
)
VALUES (102, 1, -1, 0);
```

Attendu : erreur CHECK `23514`. Avec ces valeurs, `0 <= -1` est également faux : PostgreSQL signale `chk_reserved_quantity`. Cela valide le rejet de la ligne négative ; ce cas ne démontre pas à lui seul la contrainte nommée `stock_quantity_check`, qui a été vérifiée dans l'exécution automatisée conservée.

Cette insertion vérifie qu'on ne peut pas réserver plus d'unités que le stock disponible.

```sql
INSERT INTO inventory.stock(
    product_id, warehouse_id, quantity, reserved_quantity
)
VALUES (103, 1, 10, 11);
```

Attendu : erreur `23514`, contrainte `chk_reserved_quantity`.

Cette insertion vérifie que chaque ligne de stock référence un entrepôt existant.

```sql
INSERT INTO inventory.stock(
    product_id, warehouse_id, quantity, reserved_quantity
)
VALUES (104, 999999, 10, 0);
```

Attendu : erreur `23503`, contrainte `fk_stock_warehouse`.

Cette requête confirme que les trois insertions rejetées n'ont laissé aucune ligne supplémentaire.

```sql
SELECT * FROM inventory.stock;
```

Attendu : toujours une seule ligne `101 | 1 | 10 | 2`.

## 6. Vérifier les droits d'Inventory — connexion TCP dédiée

Cette commande définit un mot de passe temporaire pour `inventory_service` sur l'instance de test, sans l'afficher.

```text
\password inventory_service
```

Saisir deux fois un mot de passe réservé à cette instance ; ne pas l'inclure dans les preuves.

Cette commande quitte psql pour revenir à PowerShell.

```text
\q
```

Ce bloc ouvre une vraie connexion TCP avec le compte Inventory sur le port de l'instance temporaire.

```powershell
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" `
  -X -h 127.0.0.1 -p $testPort `
  -U inventory_service -d aquasave -W
```

Saisir le mot de passe temporaire défini à l'étape précédente. Le caractère `&` est nécessaire pour lancer dans PowerShell un exécutable dont le chemin est entre guillemets.

Cette commande active les erreurs détaillées dans la nouvelle session psql.

```text
\set VERBOSITY verbose
```

Ce bloc confirme l'identité du compte connecté et son droit de lecture sur le stock.

```sql
SELECT current_user, current_database();
SELECT * FROM inventory.stock;
```

Attendu : `inventory_service | aquasave`, puis la ligne `101 | 1 | 10 | 2`.

Cette requête vérifie que le compte Inventory n'accède pas aux paiements.

```sql
SELECT * FROM payments.payments;
```

Attendu : erreur `42501`, `permission denied for schema payments`. Ce rejet attendu est un résultat **OK**.

Cette commande ferme la session Inventory avant de revenir au compte administrateur de test.

```text
\q
```

## 7. Vérifier le routage des commandes — psql administrateur

Ce bloc rouvre la session administrateur du conteneur temporaire depuis PowerShell.

```powershell
docker exec -it $testContainer psql -X -U aquasave -d aquasave
```

Ce bloc crée un client et deux commandes situées respectivement dans une période couverte et une période non couverte par les partitions mensuelles.

```sql
INSERT INTO orders.customers(id, name, email)
VALUES (1, 'Client test', 'manuel@example.invalid');

INSERT INTO orders.orders(id, customer_id, total_cents, created_at)
VALUES
    (202601, 1, 1000, '2026-06-15 12:00:00+00'),
    (201801, 1, 1000, '2018-06-15 12:00:00+00');
```

Attendu : `INSERT 0 1`, puis `INSERT 0 2`.

Cette requête utilise `tableoid::regclass` pour identifier la partition physique de chaque commande.

```sql
SELECT id, created_at, tableoid::regclass AS partition
FROM orders.orders
ORDER BY id;
```

Attendu :

| id | Date | Partition |
|---|---|---|
| 201801 | 2018-06-15 12:00:00+00 | orders.orders_default |
| 202601 | 2026-06-15 12:00:00+00 | orders.orders_2026_06 |

## 8. Vérifier la clé étrangère composite des articles — même session psql

Cette insertion référence une commande avec son identifiant et sa date exacte.

```sql
INSERT INTO orders.order_items(
    order_id, order_created_at, product_id, quantity, unit_price_cents
)
VALUES (202601, '2026-06-15 12:00:00+00', 101, 1, 1000);
```

Attendu : `INSERT 0 1`.

Cette commande active le code SQLSTATE pour le prochain rejet attendu.

```text
\set VERBOSITY verbose
```

Cette insertion conserve l'identifiant de commande mais change la date pour vérifier les deux composantes de la clé étrangère.

```sql
INSERT INTO orders.order_items(
    order_id, order_created_at, product_id, quantity, unit_price_cents
)
VALUES (202601, '2026-06-16 12:00:00+00', 101, 1, 1000);
```

Attendu : erreur `23503`, contrainte `fk_order_items_order`.

Cette requête confirme que seul l'article ayant la date correcte a été enregistré.

```sql
SELECT order_id, order_created_at, product_id, quantity
FROM orders.order_items;
```

Attendu : une seule ligne `202601 | 2026-06-15 12:00:00+00 | 101 | 1`.

Cette commande quitte l'instance temporaire avant le contrôle de la base de développement.

```text
\q
```

## 9. Vérifier la base de développement existante — port 5433

Ce bloc se connecte depuis PowerShell à la base de développement avec le compte Inventory, sans appliquer de script ni modifier ses droits.

```powershell
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" `
  -X -h 127.0.0.1 -p 5433 `
  -U inventory_service -d aquasave -W
```

Saisir la valeur actuelle de `INVENTORY_DB_PASSWORD` dans `.env` ; elle est distincte du mot de passe de l'instance temporaire et ne doit pas apparaître dans les preuves.

Ce bloc vérifie l'identité du compte et la lecture du stock dans une transaction explicitement limitée à la lecture.

```sql
BEGIN READ ONLY;

SELECT current_user, current_database();

SELECT count(*) AS nombre_lignes_stock
FROM inventory.stock;

COMMIT;
```

Attendu : `inventory_service | aquasave`, une valeur numérique pour le nombre de lignes, puis `COMMIT`. Un stock vide, donc un résultat `0`, est valide.

Cette commande ferme la connexion à la base de développement.

```text
\q
```

## 10. Supprimer uniquement l'instance temporaire — PowerShell

Ce bloc affiche le nom et le port du conteneur ciblé pour vérifier qu'il s'agit bien de l'instance de test.

```powershell
docker ps -a --filter "name=$testContainer" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
```

Attendu : le conteneur `pg-t06-manual-...`, distinct de `aquasave-postgres` sur le port 5433.

Ce bloc supprime uniquement ce conteneur temporaire et libère son stockage en mémoire ainsi que ses identifiants de test.

```powershell
docker rm -f $testContainer
```

Attendu : le nom du conteneur supprimé. Ne pas utiliser `docker compose down -v` ni supprimer un volume existant.

Lors de la session manuelle du 14 novembre 2026, le conteneur s'appelait `pg-t06-manual-20261114114933` et son port était `62817`. Si la variable PowerShell a été perdue, retrouver le nom avec `docker ps -a --filter "name=pg-t06-manual-"` avant de cibler explicitement ce conteneur.

## 11. Résultats observés et preuves C1.1 / EC1

Les résultats manuels ci-dessous sont retranscrits des sorties fournies pendant la session du **14 novembre 2026**. Les journaux de la reconstruction automatisée précédente restent disponibles dans [le rapport du 13 novembre](run-20261113T203403Z/rapport.md).

| Vérification | Commande / étape | Résultat attendu | Résultat observé | Statut |
|---|---|---|---|---|
| Reconstruction 00 → 03 → 05 | Étape 3 ; journaux automatisés liés ci-dessus | Trois scripts sans erreur | Trois scripts appliqués avec code 0 lors de la validation automatisée | OK |
| Quatre schémas | Requête sur pg_namespace, étape 4 | auth, inventory, orders, payments | Quatre schémas vérifiés dans les journaux automatisés | OK |
| Dix tables hors partitions | Requête sur pg_class, étape 4 | 10 tables métier | Sortie manuelle : `(10 rows)` | OK |
| Entrepôt et stock valides | Deux INSERT, étape 5 | Insertions acceptées | Deux `INSERT 0 1` ; stock 101 / 1 / 10 / 2 | OK |
| Quantité négative | INSERT 102 / 1 / -1 / 0 | Rejet CHECK | `chk_reserved_quantity`, ligne rejetée | OK — rejet attendu |
| Réservation excessive | INSERT 103 / 1 / 10 / 11 | Rejet CHECK | `chk_reserved_quantity`, ligne rejetée | OK — rejet attendu |
| Entrepôt inexistant | INSERT 104 / 999999 / 10 / 0 | Rejet FK | `fk_stock_warehouse`, entrepôt absent | OK — rejet attendu |
| Absence de stock invalide | SELECT stock, étape 5 | Une seule ligne | Seule la ligne 101 / 1 / 10 / 2 demeure | OK |
| Connexion Inventory de test | Connexion TCP sur 62817 et SELECT current_user | inventory_service / aquasave | Identité confirmée | OK |
| Lecture du stock de test | SELECT inventory.stock | Stock lisible | Ligne 101 / 1 / 10 / 2 retournée | OK |
| Isolation des paiements | SELECT payments.payments | Refus 42501 | `42501: permission denied for schema payments` | OK — rejet attendu |
| Commande 2026 | SELECT tableoid::regclass, étape 7 | Partition mensuelle | 202601 dans orders.orders_2026_06 | OK |
| Commande 2018 | SELECT tableoid::regclass, étape 7 | Partition de secours | 201801 dans orders.orders_default | OK |
| Article avec bonne date | INSERT puis SELECT articles, étape 8 | Article conservé | Une ligne pour le 15 juin 2026 | OK |
| Article avec mauvaise date | INSERT avec le 16 juin 2026 | Refus FK composite 23503 | `23503`, contrainte fk_order_items_order | OK — rejet attendu |
| Connexion à la base de développement | Connexion TCP sur 5433, étape 9 | inventory_service / aquasave | Identité confirmée | OK |
| Lecture du stock de développement | SELECT count(*) en READ ONLY | Lecture autorisée, même si stock vide | Résultat 0 ; COMMIT réussi | OK |
| Nettoyage manuel | docker rm -f, étape 10 | Suppression du seul conteneur temporaire | Aucune sortie de nettoyage manuel fournie à la rédaction | NON EXÉCUTÉ dans les preuves disponibles — à confirmer |

Les erreurs de manipulation rencontrées pendant la session étaient des commandes PowerShell saisies dans psql et une connexion au port d'exemple `59304`. Elles ont été corrigées en revenant à PowerShell et en utilisant le port réel `62817`. Elles ne constituent pas des rejets métier attendus ni des erreurs des scripts SQL.

Aucun échec des scripts 00, 03 ou 05 n'a été observé dans les journaux automatisés ; aucune correction de ces scripts n'a été nécessaire.

Pour chaque preuve supplémentaire, conserver la commande, le résultat attendu, la sortie exacte et le statut **OK**, **ÉCHEC** ou **NON EXÉCUTÉ**. Une erreur attendue n'est OK que si son motif correspond au test. Ne pas inclure de mot de passe dans les captures ou fichiers.

## 12. Décision de clôture

- **INV-01 peut démarrer avec inventory_service** : la connexion et la lecture du stock ont été vérifiées sur l'instance temporaire et sur la base de développement existante.
- **Le périmètre fonctionnel de PG-T06 est validé** : reconstruction, structure, contraintes, isolation des droits, partitionnement et clé étrangère composite.
- Pour terminer la procédure manuelle, exécuter l'étape de nettoyage et conserver sa sortie ; le nettoyage de l'exécution automatisée précédente est déjà attesté dans ses journaux.
- Les tests de charge, l'évaluation des index et les tests de restauration relèvent de cartes séparées. Aucun service Spring Boot n'est créé par cette procédure.

Texte de clôture à utiliser après confirmation du nettoyage : « PG-T06 validée : reconstruction PostgreSQL 16, quatre schémas et dix tables métier, contraintes de stock, isolation inventory_service, routage des partitions et FK composite contrôlés. Connexion et lecture Inventory confirmées sur la base de développement. Instance temporaire supprimée. Preuves C1.1 conservées dans docs/preuves/validation/PG-T06/. INV-01 peut démarrer. »

## Dépannage des invites

| Symptôme | Cause | Action |
|---|---|---|
| Invite aquasave-# ou aquasave-> | Instruction incomplète dans psql | Saisir `\r` seul pour vider la saisie |
| syntax error at or near docker | Commande PowerShell saisie dans psql | Saisir `\q`, puis lancer docker depuis PowerShell |
| Jeton inattendu -X dans PowerShell | Chemin de psql entre guillemets sans opérateur d'appel | Utiliser `& "C:\Program Files\PostgreSQL\18\bin\psql.exe" ...` |
| Opérateur < réservé dans PowerShell | Redirection de style Unix copiée dans PowerShell | Utiliser les pipelines Get-Content de l'étape 3 |
| Connection refused | Mauvais port ou conteneur indisponible | Vérifier docker ps et docker port ; ne pas réutiliser un port d'exemple |
| unrecognized value pour VERBOSITY | SQL collé sur la même ligne que la commande psql | Saisir `\set VERBOSITY verbose` seul, valider, puis saisir le SQL |
