# Résolution de la fusion d’Ameni 8898bbf

| Fichier | Apport d’Ameni | Adaptation conservée |
|---|---|---|
| `contracts/openapi/orders.yaml` | Scope `orders:read` sur la liste et contrat de validation du prix | Référence typée à `OrderListItem` et réponses de pagination |
| `contracts/test_openapi.py` | Jeton de test exigé par Orders, limite invalide et en-tête `Allow` | Assertions sur les curseurs non numériques ou nuls et validation du schéma des lignes |
| `scripts/export_openapi.py` | Description du contrôle du prix Catalog et métadonnées des scopes | Référence OpenAPI à `OrderListItem` et en-tête `Allow` équivalent |
| `services/orders/orders/clients/runtime.py` | Import de `CatalogClient` pour la validation du produit | Pool utilisé par les handlers existants |
| `services/orders/orders/repositories/order.py` | Projection de l’étape et corrélation durable dans les autres requêtes | Colonnes de liste identiques, lues par nom |
| `services/orders/orders/routers/order.py` | Dispatcher et validation des paramètres publiés | Une seule route de collection, une connexion empruntée au pool et les quatre mêmes arguments de pagination |
| `services/orders/orders/routers/urls.py` | Routes de santé, disponibilité et métriques | URL de collection unique pour GET et POST |
| `services/orders/tests/test_orders.py` | Contrôles authentifiés et GET en succès | Régressions sur les deux pages, le tri, les filtres et les méthodes HTTP |

## Permissions à valider

`role-customer.md` prévoit la lecture des entrepôts pour `admin`, `analyst`
et `logistics`, et réserve l’ajustement des stocks à `admin`, `logistics`
et `service_account`. Le filtre Inventory historique accepte
`logistics_operator` et `orders_service`. La Gateway autorise aussi
`order_operator` à lire Inventory, mais Inventory refuse ce rôle. Le
Dashboard appelle actuellement Inventory sans jeton.

Valider avec l’équipe le droit de lecture nécessaire à l’écran de commande
et l’identité technique en lecture seule du Dashboard. Le lien entre le
compte `customer` et ses commandes demande une règle de propriété côté
Orders avant d’ouvrir l’accès client. Les permissions existantes restent
appliquées pendant cette fusion.

## Démarrage Spark et checkpoints

Le journal d’un essai Docker montre que Kafka n’a pas atteint l’état sain
dans le délai. Spark n’a produit aucun journal dans cet essai. Dans l’essai
où Kafka a acquitté sept événements, le Dashboard est resté à zéro pendant
l’observation. Les tests Spark locaux utilisent un stockage temporaire.
Le timeout observé dans cette suite ne démontre donc pas une corruption
du checkpoint MinIO du projet.

Après validation des permissions, lancer une recette avec un nom Docker
neuf. Attendre la fin de `kafka-init` et de `minio-init`, puis le démarrage
de la requête Spark. Utiliser un checkpoint et une table Delta propres au
projet de recette. Conserver les journaux du broker et de Spark, puis
rapprocher les offsets traités, les confirmations EUR et le KPI du
Dashboard. Vérifier une vente acceptée, un refus avec libération du stock
et un rejeu sans double comptage.

## Vérification rétrospective de l’essai synthétique

Le broker de recette a conservé cinq messages dans `orders.events`, en
partitions 0, 1 et 2, avec les offsets de fin 0, 3 et 2. La liste des groupes
Kafka était vide avant la lecture de diagnostic. Spark suit ses offsets dans
son checkpoint. Les offsets de départ y étaient à zéro et le lot 0 a enregistré
les mêmes offsets de fin que Kafka.

Les cinq messages portent l’horodatage UTC
`2026-12-13T18:54:58.425Z`. La commande 1 a deux confirmations EUR de
790 centimes. La commande 2 est confirmée en BRL. Les commandes 3 et 4
correspondent à une création et à un échec. La déduplication Spark par
`order_id` et le filtre EUR laissent une commande.

Le journal Delta publié à la version 2 référence un fichier Parquet contenant
une ligne pour la minute 18:54 UTC, avec 1 commande et 790 centimes. La colonne
`updated_at` vaut `2026-12-13T18:55:23.551987Z`. Le checkpoint contient
`offsets/0` et l’état Spark. Aucun fichier `commits/0` n’a été observé
dans la copie conservée. Le commit Delta atteste l’écriture du résultat.

La fonction de synthèse du Dashboard, rejouée sur une copie locale de cette
table Delta, renvoie 1 commande et 790 centimes EUR pour le 13 décembre 2026,
et 0 pour le 12 décembre 2026. La table des paniers a été configurée vers un
chemin local absent. Le volume de recette a été monté en lecture seule.
La cause exacte du zéro observé via HTTP à l’époque reste indéterminée.
L’essai prouve le traitement de messages synthétiques, distinct de la recette
issue de vraies commandes et de leurs relais Outbox.

## Proposition d’accès Inventory

Pour le Dashboard, provisionner un compte technique dédié de sujet
`dashboard-inventory-reader`, doté uniquement de `inventory:read` sur
`GET /v1/inventory`. Garder les mutations de stock, les réservations et
la lecture des entrepôts hors du périmètre de ce compte. Confier l’émission
et le renouvellement des jetons courts à l’émetteur commun. Configurer le
client Dashboard avec un secret monté ou un fournisseur de jetons, puis
vérifier le refus de PUT, POST et des autres routes, ainsi que l’expiration.

Pour l’écran de commande, valider séparément un droit de lecture des
entrepôts et disponibilités adapté au rôle de commande. Les deux décisions
doivent être appliquées à la Gateway et au filtre Inventory par route et
méthode. Tester aussi le refus d’une mutation depuis le rôle de lecture.

## Harmonisation à valider avec Idriss

Conserver `order_operator` en lecture Inventory, sans élévation vers `admin`.
Garder `logistics_operator` dans le champ historique `role` et son alias
`logistics` dans `roles` pendant la transition. Distinguer les identités
`orders_service` et `data_service`, même si `role-customer.md` les
regroupe sous `service_account`. Le visiteur anonyme et `customer`
restent sans accès direct aux stocks internes.

Pour le Dashboard, proposer un jeton court dédié de sujet
`dashboard-inventory-reader`, limité à `GET /v1/inventory`. Confirmer le
format des claims, l’émetteur, l’audience et le renouvellement avec Idriss et
Ameni avant d’activer `data_service`. Tester le refus de PUT, POST,
réservation, confirmation et libération avec ce jeton.

## Recette avec les services réels

Après publication du filtre Inventory, vérifier les rôles via la Gateway et
directement sur Inventory. Sur un projet Docker neuf, attendre Kafka,
`kafka-init`, les relais, Spark et le Dashboard avec des volumes et
checkpoints propres à la recette. Utiliser un produit actif du catalogue
commun et un stock suffisant pour un achat réussi et un refus au-dessus du
plafond Payments, tous deux au prix Catalog. Rejouer l’achat accepté avec
la même clé et le même corps. Vérifier la libération de la réservation lors
du refus, une seule baisse du stock physique, les événements Outbox, les
clés Kafka et la corrélation. Comparer les offsets et l’écriture Delta au
KPI du Dashboard pour la date UTC des événements. Le résultat attendu est
une commande EUR au montant de la vente acceptée.
