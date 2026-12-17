# AquaSave · Paiement de démonstration et compensation

Base de livraison `fe18b2d`. La boutique React sous `ui` utilise la Gateway Kong, Auth, Catalog, Orders, Payments et Inventory. La démo repose sur les transactions PostgreSQL et les relays Kafka. Aucune banque n’est appelée.

## Lancer dans PowerShell

Docker Desktop en mode Linux, Java 21 avec JAVA_HOME, Node 24, Python 3.14 et Chrome. Utiliser un terminal dans la racine de la copie stable avec les modifications. Fermer uniquement les éventuelles instances privées de cette démonstration avant de la relancer. Les ports 15179 et 28817 doivent être libres.

```powershell
$env:PYTHONUTF8='1'
$env:OUTBOX_ENABLED='false'
Push-Location services/stock-service
try { .\mvnw.cmd -B -ntp verify } finally { Pop-Location }
if ($LASTEXITCODE) { throw 'Échec Maven' }
Push-Location ui
try { npm.cmd ci --ignore-scripts --no-audit --no-fund } finally { Pop-Location }
if ($LASTEXITCODE) { throw 'Échec npm' }
py -3.14 scripts/demo_checkout.py
```

Ouvrir http://127.0.0.1:15179/#boutique après le démarrage de Vite. La Gateway est sur http://127.0.0.1:28817. Le lanceur crée un projet Compose aléatoire avec volumes dédiés, secrets temporaires, base vide, 24 produits et un seul Kafka. Le JAR Maven est copié dans l’image runtime Inventory. Entrée dans le terminal arrête cette démo et retire ses volumes privés. Les images Docker peuvent subsister. Les comptes de cette démo disparaissent à l’arrêt. Ne jamais présenter le fichier de configuration temporaire.

## Montrer le parcours

1. Choisir **Se connecter → Créer un compte**. Saisir un identifiant fictif, par exemple `demo-boutique`, une adresse en `@example.invalid` et un mot de passe temporaire de 12 caractères ou plus. Ne pas utiliser de données personnelles.
2. Ajouter deux fois le premier mousseur. Le panier indique immédiatement le produit, ×2 et 15,80 €. Ajouter un second produit, modifier les quantités avec + et −. En mobile le panneau inférieur s’ouvre à l’ajout. Le réduire pour continuer les achats.
3. **Passer la commande** réserve les articles. La version stable traite une référence par Saga. Les unités identiques sont regroupées. Plusieurs références génèrent plusieurs commandes et paiements indépendants. Les commandes déjà créées restent consultables si une ligne ultérieure échoue. Ouvrir chacune avec **Voir nº** dans Mes commandes.
4. **Choisir mon mode de paiement** ouvre la carte fictive. Garder DEMO et les valeurs de test préremplies, puis saisir trois chiffres fictifs. Sélectionner acceptation ou refus. Le formulaire ne transmet ni titulaire, ni numéro, ni échéance, ni CVV. Il se ferme avant le traitement.
5. Pour une vente payée, cliquer sur **Annuler la commande** puis **Confirmer l’annulation**. Observer le remboursement, la restauration et la référence de suivi. En cas d’interruption, rouvrir le détail et reprendre. Pour démontrer le refus, commander de nouveau et choisir la carte de refus.

[Panier](preuves-paiement/panier.png) · [Mobile](preuves-paiement/panier-mobile.png) · [Attente](preuves-paiement/attente.png) · [Carte](preuves-paiement/carte.png) · [Carte mobile](preuves-paiement/carte-mobile.png) · [Chargement](preuves-paiement/traitement.png) · [Paiement](preuves-paiement/payee.png) · [Refus](preuves-paiement/refus-mobile.png) · [Compensation](preuves-paiement/compensation.png) · [Annulation](preuves-paiement/annulee.png)

## Paiement accepté

```mermaid
sequenceDiagram
    participant UI as Boutique
    participant O as Orders
    participant I as Inventory
    participant P as Payments
    UI->>O: POST /v1/orders avec mode deferred
    O->>I: Réserver la quantité
    I-->>O: Réservation active
    O-->>UI: awaiting_payment
    UI->>O: POST /v1/orders/{id}/pay avec jeton fictif
    O->>P: Paiement unique
    P-->>O: succeeded
    O->>I: Confirmer la réservation
    I-->>O: Stock physique débité
    O-->>UI: paid / confirmed
```

## Paiement refusé

```mermaid
sequenceDiagram
    participant UI as Boutique
    participant O as Orders
    participant P as Payments
    participant I as Inventory
    UI->>O: POST pay après réservation
    O->>P: demo_card_declined
    P-->>O: failed
    O->>I: release
    I-->>O: Réservation libérée sans vente
    O-->>UI: payment_failed / released
```

## Annulation après vente

```mermaid
sequenceDiagram
    participant UI as Boutique
    participant O as Orders
    participant P as Payments
    participant I as Inventory
    UI->>O: POST /v1/orders/{id}/cancel
    O->>O: paid → cancellation_requested
    O-->>UI: refund_processing
    UI->>O: Continuer
    O->>P: POST /v1/payments/{id}/refund
    P-->>O: refunded
    O-->>UI: stock_restoration_processing
    UI->>O: Continuer
    O->>I: POST /v1/reservations/{id}/restore
    I->>I: Verrou, capacité et ajout exact
    I-->>O: restored
    O-->>UI: cancelled
```

## Garanties et limites

- La boutique envoie `X-Checkout-Mode: deferred`. Sans cet en-tête, les anciens consommateurs conservent le paiement immédiat et le seuil historique de 200 €. L’API de démonstration accepte uniquement les choix prédéfinis et la reprise. La temporisation de 1,8 s est visuelle. La réponse métier détermine le résultat.
- Les routes Orders imposent le propriétaire du JWT customer ou les droits internes d’écriture. Le client ne sélectionne aucun entrepôt. Un verrou PostgreSQL par clé sérialise création, paiement et annulation. Orders conserve la décision, les clés dérivées et les points de reprise. Les opérations utilisent le même correlation_id. Un changement vers la préparation logistique exclut l’annulation.
- Sans `X-Saga-Step: next`, le POST cancel exécute la séquence complète. Avec cet en-tête la boutique demande une transition durable par appel. Si le navigateur est fermé en cours de compensation, reprendre depuis le détail. Aucun ordonnanceur de reprise automatique ni expiration des réservations impayées. Panier en mémoire de l’onglet. Une commande créée reste en base après rechargement, une reconnexion peut être nécessaire.
- Le paiement initial reste identifiable après remboursement. La ligne verrouillée passe à refunded une seule fois, à montant inchangé, avec contrôle de la corrélation d’origine. Inventory verrouille la réservation confirmée, le site et le stock. Un manque de capacité laisse la Saga en attente de restauration après remboursement. Corriger la capacité avant reprise.
- Appliquer `19_checkout_saga.sql` après 18, une seule fois, sur une base de recette sauvegardée. L’image neuve l’inclut. Les scripts d’initialisation ne migrent aucun volume existant. Examiner les éventuels doublons historiques EUR avant création de l’index.
- Déployer ensemble AsyncAPI, `data/events.py` et les relays. Les nouveaux événements sont `order_cancellation_requested`, `payment_refunded` et `order_cancelled`. Inventory émet `stock_adjusted` avec `reason=order_cancellation` et `delta` positif, puis `warehouse_stock_updated`. Chaque événement est écrit avec la modification locale correspondante. Le journal de suivi conserve les identifiants, sans saisie bancaire.
- Le test lit les quatre topics métier et vérifie leur enveloppe avec le validateur utilisé par le staging. Spark et Delta ne sont pas démarrés ici. Les KPI actuels de ventes confirmées sont bruts. Un calcul net doit déduire les remboursements par identifiant de paiement dédupliqué. Ne pas interpréter le remboursement et l’annulation comme deux débits.

## Rejouer les vérifications

Après le build, fermer la démonstration interactive. Les commandes Chrome remplacent uniquement les preuves de cette recette. Préparer les environnements manquants.

```powershell
foreach ($dir in 'services/catalog-service','services/payment-service','services/orders-service','contracts') {
    if (!(Test-Path "$dir/.venv/Scripts/python.exe")) { py -3.14 -m venv "$dir/.venv" }
    $req = if ($dir -eq 'services/catalog-service') { 'requirements.txt' } else { 'requirements-dev.txt' }
    & "$dir/.venv/Scripts/python.exe" -m pip install -r "$dir/$req"
}
$py=(Resolve-Path services/orders-service/.venv/Scripts/python.exe).Path
& $py -m pip install playwright==1.66.0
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

[Mesures Chrome, PostgreSQL et Kafka](preuves-paiement/resultats.json) · [Bilan des suites](preuves-paiement/tests.txt)
