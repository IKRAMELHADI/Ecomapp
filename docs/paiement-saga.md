# AquaSave · Une commande par panier

Référence `fe18b2d`. La livraison inclut le parcours de paiement précédent et ses compensations. La démonstration tourne dans une nouvelle base isolée. Les achats d’une autre instance ne sont ni transférés ni regroupés rétroactivement.

## Diagnostic de bout en bout

Le panier React conservait déjà les articles distincts et augmentait la quantité des doublons. Au moment du checkout, `useBasket.submit` parcourait les lignes et appelait `POST /v1/orders` séparément pour chacune. Le schéma, le dépôt SQL et la Saga étaient mono-produit. La liste ne renvoyait aucun tableau de lignes et la vue ouvrait la commande la plus récente. Regrouper les titres côté client aurait masqué plusieurs paiements distincts.

La boutique envoie désormais un corps `{currency, items}` avec une seule clé. Chaque article contient `product_id`, `quantity` et `unit_price_cents`. Le client provient du JWT. Orders vérifie chaque référence dans Catalog et refuse les doublons, les prix modifiés et les montants hors plage. Le montant en centimes est calculé par le serveur. Une commande et toutes ses lignes sont insérées dans la même transaction que `order_created`. Les noms et les prix sont figés à la commande.

La liste pagine les commandes sans joindre les lignes avant la limite. Le dépôt lit leur document de reprise, synchronisé avec `orders.order_items` à chaque transition. Le détail récupère ainsi toutes les lignes d’une commande, même lorsque le catalogue change. Le tableau est parcouru avec une clé produit unique. Au-delà de quatre références, **Voir tous les articles** déplie le reste. Le premier élément de la liste de commandes sert seulement à choisir le détail initial.

## Démonstration avec les deux fenêtres

Depuis la racine de la copie stable modifiée, utiliser PowerShell, Docker Desktop Linux, Chrome, Node 24, Python 3.14 et Java 21 avec JAVA_HOME. Les ports 15180 et 28818 doivent être disponibles. Sur une copie neuve, préparer les dépendances une fois.

```powershell
$env:PYTHONUTF8='1'
$env:OUTBOX_ENABLED='false'
Push-Location services/stock-service
try { .\mvnw.cmd -B -ntp verify } finally { Pop-Location }
if ($LASTEXITCODE) { throw 'Échec Maven' }
Push-Location ui
try { npm.cmd ci --ignore-scripts --no-audit --no-fund } finally { Pop-Location }
if ($LASTEXITCODE) { throw 'Échec npm' }
foreach ($dir in 'services/catalog-service','services/payment-service','services/orders-service','contracts') {
    if (!(Test-Path "$dir/.venv/Scripts/python.exe")) { py -3.14 -m venv "$dir/.venv" }
    $req = if ($dir -eq 'services/catalog-service') { 'requirements.txt' } else { 'requirements-dev.txt' }
    & "$dir/.venv/Scripts/python.exe" -m pip install -r "$dir/$req"
}
.\services\orders-service\.venv\Scripts\python -m pip install playwright==1.66.0
```

Pour démarrer une session vierge avec deux fenêtres Chrome sous Windows, exécuter la commande suivante.

```powershell
.\services\orders-service\.venv\Scripts\python -X utf8 scripts/demo_checkout.py --show
```

Le lanceur prépare deux sessions distinctes via les vrais formulaires d’inscription et de connexion. Il ne communique aucun mot de passe. Conserver les fenêtres ouvertes. Les rôles sont attachés à chaque session et non à l’URL. Un rechargement complet peut demander une reconnexion. Fermer les deux fenêtres de démonstration pour arrêter le projet privé et ses volumes temporaires. Ne pas arrêter les autres projets Docker.

1. À gauche, [catalogue](http://127.0.0.1:15180/#boutique). Chercher le récupérateur 100 litres et ouvrir sa fiche. Lire la disponibilité puis fermer la fiche et effacer la recherche.
2. Ajouter les trois premiers articles distincts, puis de nouveau le premier. Le panier indique 4 unités sur 3 lignes. Valider une seule fois.
3. À droite, [administration](http://127.0.0.1:15180/#orders). Observer les réservations, la corrélation, les dates, les identifiants des événements et l’état de publication. Les informations sont relues à environ 1,8 s pour le détail et 1,9 s pour la liste. Une réponse remplace la vue précédente. **Voir nº** épingle une commande. **Suivre la dernière commande** remet le suivi automatique en tête.
4. À gauche, [Mes commandes](http://127.0.0.1:15180/#orders). Deux mousseurs à 7,90 €, un à 11,90 € et une douchette à 24,90 € donnent 52,60 €. La livraison n’ajoute aucun montant dans cette recette. Le panier présente le sous-total, le coût de livraison et le total.
5. Choisir la carte fictive, conserver les valeurs de test et saisir trois chiffres fictifs. Le délai visuel accompagne l’appel au backend. Vérifier les trois confirmations à droite, puis annuler à gauche et confirmer dans la modale. Le remboursement unique et les trois restaurations précèdent la clôture.
6. Refaire une commande avec la carte de refus. Pour montrer la livraison, créer une commande payée distincte et utiliser dans le tableau administrateur **Préparer**, **Expédier**, **Mettre en livraison**, puis **Livrer**. La vue client relit la liste toutes les six secondes et recharge les détails modifiés. Une commande passée en préparation ne peut plus être annulée.

## Règles et sécurité

Le client ne reçoit ni la liste des sites ni les réservations internes ni les scores. La fiche lit `GET /v1/availability/{product_id}` à l’ouverture puis toutes les quatre secondes. Orders la calcule par l’API Stock (`GET /v1/inventory?product_id=`) en sommant `available_quantity` de tous les entrepôts ; si Stock ne répond pas, la route renvoie 503 et la fiche affiche « Disponibilité momentanément inconnue ». À zéro, le résultat est `out_of_stock`. Entre 1 et le seuil inclus, `low_stock` inclut `remaining_units`. Au-dessus, `in_stock` omet le chiffre. Seuil configurable par `SHOP_LOW_STOCK_THRESHOLD`, 5 par défaut, borné de 1 à 100. Le panier ne réserve rien. L’allocation finale est atomique par référence et peut échouer si aucun site ne satisfait la quantité complète, même quand le total agrégé suffit.

L’estimation utilise la date de création UTC plus un jour ouvré de préparation et deux à quatre jours ouvrés de transport, du lundi au vendredi. Les jours fériés ne sont pas exclus. Le projet ne fournit ni destination, ni nombre fiable de colis, ni transporteur. Ces informations ne sont pas fabriquées. Les dates disparaissent en cas de refus, d’annulation ou de livraison terminée.

La carte est fictive et la saisie reste dans le navigateur. La carte de test acceptée ne contourne pas la règle du simulateur : au-dessus de 200 € (20 000 centimes), le paiement est refusé avec `amount_exceeds_limit` et les réservations sont libérées. La carte de refus échoue quel que soit le montant (`demo_declined`). Les requêtes transportent un choix de test, la méthode et la clé. La référence de suivi est celle de la Saga. Le masque affiché est déduit du scénario. Les contrôles de marqueurs portent sur les corps de requêtes, les tables métier, les journaux sélectionnés et les messages des quatre topics métier.

## Transactions et reprise

```mermaid
sequenceDiagram
    participant C as Boutique
    participant O as Orders
    participant S as Inventory
    participant P as Payments
    C->>O: Panier complet
    loop Chaque produit
        O->>S: Réservation par commande et produit
        S-->>O: Identifiant de réservation
    end
    O-->>C: awaiting_payment
    C->>O: Choix fictif
    O->>P: Paiement du total
    P-->>O: succeeded
    loop Chaque réservation
        O->>S: confirm
    end
    O-->>C: paid
```

```mermaid
flowchart TD
    A[Réservations] -->|Article indisponible| B[Libérer les lignes déjà réservées]
    B --> C[Échec avant paiement]
    A -->|Toutes réservées| D[Paiement unique]
    D -->|Refus| E[Libérer toutes les réservations]
    E --> F[payment_failed]
```

```mermaid
flowchart TD
    A[Commande payée] --> B[Annulation demandée]
    B --> C[Remboursement du total]
    C --> D[Restauration des lignes confirmées]
    D -->|Interruption| E[cancellation_in_progress]
    E -->|Reprise| D
    D -->|Toutes restaurées| F[cancelled]
```

Le verrou consultatif PostgreSQL sérialise les actions sur une commande. Les clés de réservation incluent la commande et le produit. Chaque réponse Inventory est sauvegardée avec la ligne et le document durable. Un rejeu saute les étapes terminées. En cas de panne, le détail admin désigne l’article interrompu et permet de reprendre une annulation déjà demandée. Après un remboursement, seule une restauration physique est correcte. Au refus, seule la réservation est libérée. Les réponses incertaines n’autorisent aucune fausse confirmation.

Une commande restée en `awaiting_payment` plus de `ORDERS_PAYMENT_TIMEOUT_MINUTES` minutes (15 par défaut) est libérée par le processus `orders-expiry` (`python -m orders.expiry`, un passage par minute). Il prend le même verrou consultatif qu’un paiement, marque d’abord la commande comme en cours d’expiration, puis libère chaque ligne réservée. La commande passe à l’étape `expired`, au statut `cancelled`, et publie `order_failed` avec `reason=payment_timeout`. Un paiement demandé pendant ou après l’expiration reçoit 409 « Délai de paiement dépassé ». Si Stock ne répond pas, les lignes déjà libérées sont conservées et la commande marquée est reprise au passage suivant, sans attendre un nouveau délai.

Les appels sans `items` restent compatibles avec la demande historique mono-produit. La boutique utilise toujours le mode différé. Pour le POST d’annulation, `X-Saga-Step: next` permet de suivre une transition durable par appel. Sans cet en-tête, le service essaie d’achever toutes les étapes. Il n’existe pas de tâche de reprise autonome ni de délai d’expiration automatique des impayés. Le panier avant création reste en mémoire de l’onglet. Après un 503 de création, réessayer depuis ce même panier.

## Déploiement et contrats

Appliquer les migrations 19 puis 20 après 18 sur une base de recette sauvegardée. Ne pas rejouer 19 si elle est déjà appliquée. Les bases neuves du lanceur les incluent. La migration 20 ajoute les instantanés, le montant de ligne calculé et l’état des réservations. Aucune vue ne donne à Orders accès aux schémas `inventory` ou `payments` : la disponibilité passe par l’API Stock et la chronologie admin ne lit que l’Outbox d’Orders, les étapes Stock et Paiement étant suivies par l’état de chaque ligne et `payment_status`. Aucune réécriture rétroactive des anciennes lignes. Les commandes historiques utilisent le document initial disponible.

Les contrats OpenAPI décrivent les deux demandes, les lignes publiques, le règlement, la livraison et la chronologie réservée à l’admin. Le contrat AsyncAPI couvre les nouveaux événements, les lignes et le statut de mise en livraison. La Gateway route les nouvelles lectures. La recette vérifie l’enveloppe des messages et leur identité. Côté données, le curated range une commande confirmée puis annulée au statut `annulee`, avec `cancelled_at`, et son paiement au statut `refunded`, avec `refunded_at`. `sales_daily` et `sales_daily_category` ne comptent que `confirmee` : le chiffre d’affaires y est net des annulations, chaque remboursement n’étant déduit qu’une fois. Une annulation sans commande payée et un remboursement sans paiement accepté partent en quarantaine. Le KPI temps réel (`orders_per_minute`, repris par `GET /v1/dashboard/summary`) reste brut : il compte les confirmations à leur arrivée et ne revient pas sur une minute passée. C’est un choix assumé du streaming ; le chiffre net se lit dans la zone consumption.

## Rejouer les tests

Fermer d’abord la session interactive de cette version. Les tests navigateur écrivent leurs preuves dans `docs/preuves-paiement`.

```powershell
$py=(Resolve-Path services/orders-service/.venv/Scripts/python.exe).Path
& $py scripts/demo_checkout.py --test
foreach ($dir in 'services/orders-service','services/payment-service') {
    Push-Location $dir
    try { .\.venv\Scripts\python -m pytest -q --tb=short } finally { Pop-Location }
}
.\contracts\.venv\Scripts\python scripts/export_openapi.py --check
.\contracts\.venv\Scripts\python -m pytest -q contracts/test_openapi.py
docker run --rm --mount "type=bind,source=$PWD/contracts,target=/repo/contracts,readonly" --mount "type=bind,source=$PWD/data,target=/repo/data,readonly" -w /repo python:3.14-slim sh -c 'pip install -q -r contracts/requirements-dev.txt && python -B -m pytest -p no:cacheprovider -q contracts/test_data.py'
Push-Location ui
try { npm.cmd test; npm.cmd run build } finally { Pop-Location }
Push-Location data
try { & $py -m pytest -q tests/test_events.py } finally { Pop-Location }
python -m unittest discover -s scripts/tests
```

Pour inclure le test de staging Spark avec une image locale compatible Spark 3.5.9 et Delta 3.3.3, configurer `CART_SPARK_IMAGE` puis lancer `& $py scripts/demo_checkout.py --test --spark`. Le test utilise un lot de messages réels avec leurs clés et offsets et les fonctions `create_tables` et `write_batch` de `data/stage_events.py`. Les deux tables Delta restent dans le conteneur temporaire. Cette vérification exclut MinIO et le calcul des KPI.

## Pièces de démonstration

[Mesures](preuves-paiement/resultats.json) · [Suites](preuves-paiement/tests.txt)

- [Panier multi-produits](preuves-paiement/panier.png) · [Disponibilité](preuves-paiement/disponibilite.png) · [Commande](preuves-paiement/attente.png) · [Livraison](preuves-paiement/livraison.png)
- [Carte](preuves-paiement/carte.png) · [Traitement](preuves-paiement/traitement.png) · [Paiement accepté](preuves-paiement/payee.png) · [Compensation](preuves-paiement/compensation.png) · [Commande annulée](preuves-paiement/annulee.png)
- [Admin, réservations](preuves-paiement/admin-reservations.png) · [Paiement](preuves-paiement/admin-paiement.png) · [Remboursement et restaurations](preuves-paiement/admin-restauration.png) · [Reprise](preuves-paiement/admin-reprise.png)
- [Commande mobile](preuves-paiement/commande-mobile.png) · [Panier mobile](preuves-paiement/panier-mobile.png) · [Formulaire mobile](preuves-paiement/carte-mobile.png) · [Refus mobile](preuves-paiement/refus-mobile.png)

## Bilan mesuré

Les neuf suites totalisent 419 tests réussis, avec 5 sous-tests OpenAPI supplémentaires et un avertissement Payments. Le build Vite et le contrôle de dérive des trois contrats passent. Les contrôles Chrome SmartStock et Digital Twin ont également réussi.

Dans Chrome, les ajouts A, B, C, A ont donné une requête, trois lignes SQL et quatre unités. Le serveur a calculé 2 × 7,90 € + 24,90 € + 11,90 € = 52,60 €. Le traitement a duré 1 848 ms. La commande a eu un paiement, un remboursement et trois restaurations avec une seule corrélation. Les 21 événements restent distincts après actualisation. Le disponible global est passé de 309 à 305 puis à 309. Un autre achat a été refusé sur mobile. Sur une troisième commande, la coupure d’Inventory a provoqué une réponse 503 après remboursement. Après redémarrage, la reprise a rétabli les quantités sans doubler le remboursement.

Le lot réel issu de Kafka a fourni 71 messages à Spark, dont les ajustements initiaux. Delta a enregistré 71 événements et aucune ligne en quarantaine. Le scénario de rupture sur la troisième référence et celui de restauration interrompue sur la deuxième sont couverts séparément dans les tests Orders.
