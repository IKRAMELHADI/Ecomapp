# Démonstration SmartStock sous Windows

**Démonstration locale assistée, indépendante de la Gateway.** Le navigateur appelle une façade FastAPI sur la boucle locale. Elle interroge Catalog GraphQL, Inventory Spring, Orders Django et Payments FastAPI. PostgreSQL et MongoDB tournent dans deux conteneurs temporaires. Les quatre produits, le client et les stocks des cinq centres sont fictifs. L'allocation, le paiement simulé par Payments, les écritures et les compensations passent par les services métier.

## Démarrage

Depuis la racine de la branche feature/olist-etl avec les [fichiers du lot](publication-smartstock.txt). Prévoir Docker Desktop en mode Linux, Git, Chrome, JDK 21 avec JAVA_HOME, Python 3.14 et le lanceur py. Pour une installation neuve, préparer les environnements absents. Utiliser uniquement des mots de passe temporaires distincts à l'invite locale.

```powershell
git fetch origin ikram-feature
git cat-file -t b738d33f4f7abde0ee1e2840dafe01cf46b2c016
docker pull postgres:16
docker pull mongo:8
foreach ($dir in 'services/orders','services/payments','contracts') {
    if (!(Test-Path "$dir/.venv/Scripts/python.exe")) {
        py -3.14 -m venv "$dir/.venv"
    }
    & "$dir/.venv/Scripts/python.exe" -m pip install -r "$dir/requirements-dev.txt"
}
$python = (Resolve-Path 'services/orders/.venv/Scripts/python.exe').Path
& $python -m pip install pymongo==4.20.3 strawberry-graphql==0.345.3 opentelemetry-sdk==1.46.1 opentelemetry-exporter-otlp-proto-http==1.46.1 playwright==1.66.0
$env:PYTHONUTF8='1'
$env:OUTBOX_ENABLED='false'
Push-Location services/inventory
try { .\mvnw.cmd -B -ntp verify } finally { Pop-Location }
& $python scripts/smartstock/demo.py
```

Le test exige les images présentes localement et le JAR Inventory à jour. Catalog, security.py et telemetry.py sont extraits dans un répertoire temporaire par git archive au commit b738d33. La variable optionnelle TEST_CATALOG_REF permet d'évaluer une autre révision de confiance. La laisser absente pour reproduire les résultats.

Saisir successivement les mots de passe admin, analyst, logistics et shop. Une saisie vide désactive le profil. Ouvrir [la démo](http://127.0.0.1:8765) après le démarrage. Utiliser un contexte de navigation distinct par profil pour éviter de remplacer le cookie de session, valable une heure. Ctrl+C dans le terminal ferme la plateforme et supprime ses seules instances temporaires. Relancer pour retrouver l'état initial. Aucun paiement bancaire réel.

## Parcours à montrer

1. **Analyse** ouvre [Pilotage](assets/smartstock/pilotage.png). Au départ, 5 centres, 764 unités disponibles, 208 réservées et 3 produits à surveiller. Choisir Mousseur éco, quantité 12. Déplier les critères par site. Bordeaux et Lille sont exclus. Essayer 500 pour obtenir un refus sans écriture.
2. **Stratégies** compare Paris Nord pour First Fit, Nantes pour Max Available et Lyon Est pour SmartStock. Chaque décision est une lecture distincte. Un mouvement entre les appels peut modifier les résultats. Le [benchmark](benchmark-smartstock.md) garantit quant à lui des entrées identiques. Changer la taille et la mesure dans Benchmark.
3. **Boutique assistée** ouvre le catalogue. Sélectionner le mousseur, vérifier 12 unités, ajouter au panier et confirmer. La disponibilité reste indicative jusqu'à la réservation. Après confirmation du paiement et du stock, la mention SmartStock dépend de la stratégie enregistrée. Aucune date de livraison calculée.
4. Retourner au catalogue, prendre 8 douchettes à 29,90 € et confirmer. Le paiement de test est refusé et le stock libéré. Actualiser le pilotage pour relire les données.

![Comparaison des stratégies](assets/smartstock/strategies.png)

[Vue mobile à 390 px](assets/smartstock/mobile.png) · [Mesures](assets/smartstock/mesures.png) · [Disponibilité](assets/smartstock/disponibilite.png) · [Panier](assets/smartstock/panier.png) · [Confirmation](assets/smartstock/confirmation.png)

[Explication des six critères](assets/smartstock/criteres.png) · [Confirmation mobile](assets/smartstock/confirmation-mobile.png)

### Fil de soutenance en trois minutes

Ouvrir deux profils distincts sur http://127.0.0.1:8765/ avec shop et analyst. Estimer 12 mousseurs dans la boutique et ouvrir le panier. Avant de confirmer, montrer dans Pilotage le détail du score puis comparer Lyon et Nantes dans Stratégies. Confirmer côté boutique et montrer les quatre étapes. Actualiser le tableau, puis essayer 500 unités. Terminer sur le scénario déséquilibré du benchmark, en comparant franchissements et dispersion. Rappeler que la boutique est assistée et le risque heuristique.

Dans une application multi-articles, afficher le résultat par ligne. La démo traite une seule référence. Une réservation explicite ou une autre stratégie reste une confirmation générique. Le parcours et la mention SmartStock nécessitent simultanément confirmed et optimized.

## Rejouer les tests

Après préparation et compilation ci-dessus, depuis la racine, dans la même session PowerShell. Le test Chrome lance sa propre plateforme sur un port libre et régénère les neuf captures ainsi que le [résultat SQL et navigateur](../docs/preuves/validation/smartstock_ui.json).

```powershell
python -m unittest discover -s tests
.\contracts\.venv\Scripts\python -m unittest discover -s contracts
.\contracts\.venv\Scripts\python scripts/export_openapi.py --check
Push-Location services/payments
try { .\.venv\Scripts\python -m pytest -q --tb=short } finally { Pop-Location }
Push-Location services/orders
try { .\.venv\Scripts\python -m pytest -q --tb=short } finally { Pop-Location }
$env:SS_TEST_PORT='8765'
& $python scripts/smartstock/test_ui.py
```

Deux réponses simulées au niveau du navigateur testent uniquement l'absence de produits et l'erreur 503. Toutes les captures et commandes utilisent ensuite les services. Le test vérifie les refus 401/403, le rejet d'un prix modifié (409) et d'un customer_id fourni à la façade (422). Il contrôle le rejeu par clé, le paiement unique, les douze unités consommées, la restitution après refus et une corrélation par Saga. Les listes d'événements du JSON sont triées par nom, sans valeur chronologique.

## Intégration proposée à Ikram

Inspection de `origin/ikram-feature` au commit `b738d33`. Le projet Vite/React dispose de `frontend/src/main.jsx`, `catalog.jsx`, `catalog-api.js`, `session.jsx`, des recommandations et de l'assistant. La navigation comprend des emplacements commandes et logistique. Le parcours complet fiche, panier, checkout et confirmation reste à raccorder. Aucun fichier de cette branche n'a été remplacé.

Pour intégrer le pilotage, exposer `smartstock-ui/app.js` et `style.css` côte à côte, par exemple sous `public/smartstock/`. Charger le module une fois dans l'entrée HTML avec `<script type="module" src="/smartstock/app.js"></script>`. Dans l'espace Logistics Intelligence, monter l'onglet SmartStock après chargement du module. Le Shadow DOM isole le style. Exemple React avec useEffect et useRef importés et transport stable fourni par l'application.

```jsx
function SmartStockPanel({ role, transport }) {
  const host = useRef(null)
  useEffect(() => {
    if (!['admin', 'analyst', 'logistics'].includes(role)) return
    const node = document.createElement('aqua-smartstock')
    node.session = { role }
    node.transport = transport
    host.current.replaceChildren(node)
    return () => node.remove()
  }, [role, transport])
  return <section ref={host} />
}
```

Le transport asynchrone reçoit `(path, body, key)`, retourne le JSON décodé ou rejette avec un champ status. Réutiliser la session validée de l'application. L'interface filtre l'affichage, le serveur doit contrôler chaque appel. Les chemins ci-dessous sont les opérations de l'adaptateur local à implémenter côté application commune.

| Opération | Entrée et résultat attendus |
|---|---|
| products | GET, produits actifs Catalog avec product_id numérique, name, description, price_cents |
| overview | GET, objet stock et warehouses contenant les listes GET /v1/inventory et GET /v1/warehouses |
| recommend | POST product_id et quantity vers /v1/inventory/allocation/compare. Retourner l’objet decisions, weights et threshold sans transformation |
| benchmark | GET, objet summary, executions, decisions, scenarios et oversold issu du rapport mesuré, réservé au personnel |
| availability | POST product_id et quantity, retourner uniquement le booléen available dans un objet |
| checkout | POST product_id, quantity et unit_price_cents, clé UUID transmise dans Idempotency-Key. Retourner confirmed et optimized seulement après résultat terminal |

**Blocage collectif.** Dans `services/gateway/app.py`, le GET Inventory cible un identifiant numérique et la collection des entrepôts, sans GET de la collection des stocks ni POST de recommandation ou de comparaison. Le JWT à champ role singulier est incompatible avec le tableau roles attendu par BC1. Le lien fiable entre sujet authentifié et customer_id manque. Aucune validation bout en bout via cette Gateway n'est revendiquée.

Avant ouverture, aligner les JWT, autoriser les lectures internes et la recommandation selon la [matrice](innovation-smartstock.md), puis définir côté serveur le lien entre identité et client. Tester explicitement deux comptes et le refus d'une commande appartenant à l'autre. Garder la boutique fermée tant que cette garantie manque.

Pour le catalogue commun, reprendre les étapes de la vue boutique dans la fiche et le panier existants ou futurs. L'estimation ne retourne aucun site, score ni stock interne. Le serveur doit déduire le client de la session, conserver la même clé lors d'une reprise, omettre warehouse_id et vérifier le prix via Orders. La mention optimisée exige stage confirmed, status paid et allocation_strategy SMARTSTOCK.

**Limite de sécurité de la démo.** Le profil shop est un opérateur de test sur une base jetable, avec un seul client fictif fixé côté serveur. La façade locale utilise en interne une identité analyst pour estimer et admin pour créer la commande assistée. Elle ne propose aucune lecture des commandes et n'envoie aucun JWT au navigateur. Ne pas déployer cette façade, ses identités ou son mécanisme de connexion en production. L'application commune doit utiliser des autorisations dédiées validées par l'équipe.

## Recette Data

[Preuve par événement](../docs/preuves/validation/smartstock_pipeline.json) · [Résultats des suites](../docs/preuves/validation/smartstock_tests.txt) · [Lanceur](../scripts/smartstock/pipeline.py)

Le 16 décembre 2026, sur Data `729c8e90018f2dafe37d1c70c2df74666fa867b7` et Ikram `b738d33`, deux commandes de test à 7,50 € par unité ont traversé Orders, Inventory, Payments et les trois relays. La première réserve automatiquement 12 unités et son rejeu renvoie 200 après le 201 initial. La seconde impose le site 1 pour quatre unités. Cette recette utilise un seul entrepôt et deux lignes de stock, distincts des cinq sites de la démonstration Chrome. Le client de test appelle Orders directement avec un JWT BC1. Gateway est démarrée dans le projet isolé, son routage client reste à intégrer.

| Étape | Mesure |
|---|---|
| Outbox publiés et identifiants retrouvés sur Kafka | 12 / 12 |
| Spark vers Delta raw/kafka_events | 12 |
| Delta staging/events, même topic, partition et offset | 12 |
| Delta staging/quarantine_events | 0 |
| Dashboard | 2 commandes confirmées, 12 000 centimes, 50 % de lignes en rupture, stock physique du site 4 |

La première lecture après création des tables donnait 12 en raw et 0 en staging. L'assertion finale attend la convergence. Aucun rejet à expliquer. Les enveloppes passent event_errors. Chaque Saga conserve une corrélation distincte. Clés contrôlées pour orders.events (order_id), payments.events (payment_id), inventory.events (product_id-warehouse_id) et logistics.events (warehouse_id).

**Pour Idriss.** Dans order_created, le champ existant payload.items[].warehouse_id accepte désormais null en automatique. Les consommateurs exigeant toujours un entier doivent tolérer ce cas. Dans order_confirmed automatique uniquement, payload.allocated_warehouse_id est un entier positif et payload.allocation_strategy une chaîne parmi FIRST_FIT, MAX_AVAILABLE, SMARTSTOCK. Aucun nouveau champ Inventory ou Payments. La forme historique explicite a été testée dans la même exécution. Le JSON payload dans staging/events conserve SMARTSTOCK et le site choisi. stream_orders.py projette les champs utiles au KPI et ne matérialise pas ces deux ajouts dans son agrégat. Les tables analytiques ultérieures de curate_events et les recommandations ne font pas partie de cette preuve.

Après le Maven verify ci-dessus, depuis la racine, dans un terminal PowerShell dédié, avec Docker Desktop disponible.

```powershell
git fetch origin feat/data-platform ikram-feature
git rev-parse origin/feat/data-platform origin/ikram-feature
$env:PYTHONUTF8='1'
$env:SS_DATA_BASE='bc5323a954a907f3ab-data'
python scripts/smartstock/pipeline.py
if ($LASTEXITCODE -ne 0) { throw 'Recette incomplète' }
Get-Content docs/preuves/validation/smartstock_pipeline.json
```

Comparer les références aux révisions indiquées avant de reproduire. Le test utilise l'image locale Spark/Delta BC1 comme base, recouverte par les sources Data récupérées. Cette variante évite le téléchargement du modèle d'embeddings sans usage ici. Sans cette image, omettre SS_DATA_BASE dans un terminal neuf pour construire le Dockerfile Data complet. Cette construction alternative n'a pas été validée. La construction Maven dans Docker s'étant bloquée, le lanceur embarque le JAR vérifié localement dans l'étage d'exécution Inventory. Le projet Compose privé sans ports publiés est arrêté dans finally avec ses seuls volumes. Les images de construction restent locales.

Pour fermer la démonstration interactive, utiliser Ctrl+C dans le terminal qui exécute demo.py. Le lanceur Chrome et la recette Data se ferment automatiquement. Les tests qui régénèrent les captures et identifiants de corrélation changent les empreintes. Ne pas les relancer entre la préparation du paquet et sa publication.
