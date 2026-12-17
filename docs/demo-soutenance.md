# Démonstration AquaSave · neuf étapes

**Préparer avant le jury.** Deux environnements indépendants. La recette collective automatise les écritures et la panne, puis reste en pause pour consultation. La boutique locale permet de commander en direct. Pour retrouver les chiffres du jumeau, relancer la boutique à neuf après les commandes. Si la mémoire est limitée, fermer une pile avant de démarrer l’autre et utiliser les captures pour la transition.

## Préparation PowerShell

Docker Desktop Linux, Git, JDK 21 avec JAVA_HOME, Python 3.14, Chrome, Node.js et npm (audit avec Node 24). Préparer les environnements et le JAR selon [le guide Windows](demo-smartstock.md#démarrage) jusqu’à `verify` inclus. Les commandes suivantes partent de la racine dans chaque terminal.

```powershell
Set-Location 'C:\Users\User\Desktop\MS_Efrei\Data_Use_Case\Ecomapp'
$python = (Resolve-Path 'services/orders/.venv/Scripts/python.exe').Path
$env:PYTHONUTF8='1'
$env:OUTBOX_ENABLED='false'
foreach ($ref in 'HEAD','origin/ikram-feature','origin/feat/data-platform') { git rev-parse --short $ref }
docker compose version
```

Vérifier respectivement 7952227, b738d33 et 4787a90 avant de comparer aux preuves. Les scripts lisent les références distantes locales. Si elles ont avancé, noter les nouveaux SHA. Ne pas réutiliser les anciens chiffres comme résultats du nouveau test.

## Terminal A · recette collective

Prévoir le temps des images, de `npm ci` et des micro-lots. Lancer avant l’oral. Conserver les preuves d’audit en exécutant les scripts dans une copie sœur. Le répertoire affiché après `Private work directory` contient la configuration privée temporaire. Ne jamais le projeter ni publier son contenu.

```powershell
$rejeu = Join-Path 'docs' ('rejeu-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $rejeu | Out-Null
Copy-Item docs/preuves-soutenance/collective.py,docs/preuves-soutenance/coherence.py,docs/preuves-soutenance/metier.json -Destination $rejeu
& $python "$rejeu/coherence.py"
docker image inspect bc5323a954a907f3ab-data --format '{{.Id}}' 2>$null
if ($LASTEXITCODE -eq 0) {
    $env:SS_DATA_BASE='bc5323a954a907f3ab-data'
} else {
    Remove-Item Env:SS_DATA_BASE -ErrorAction SilentlyContinue
}
Write-Output $rejeu
$env:JURY_PAUSE='1'
& $python -u "$rejeu/collective.py"
```

Sans cache Spark, le script prévoit une construction complète plus longue, non éprouvée ici. Pour un passage automatisé, mettre `JURY_PAUSE` à `0`. Pendant la pause, laisser la console ouverte. Entrée arrête le frontend et retire les ressources Compose de cette recette. Les images et archives temporaires peuvent subsister. Ne pas lancer de nettoyage global.

| Vue Chrome pendant la pause | Usage |
|---|---|
| http://127.0.0.1:15173/#catalog | Produit Test à 7,50 €. Autres fragments `#overview`, `#orders`, `#logistics` et `#observability` |
| http://127.0.0.1:28765/health | Gateway locale de la recette |
| http://127.0.0.1:19090/targets | État des collectes |
| http://127.0.0.1:13000/d/aqua-metier/aquasave?from=now-5m&to=now | Disponibilité, collecte, requêtes et p95 des API |
| http://127.0.0.1:13000/d/aquasave-platform/aquasave?from=now-5m&to=now | Gateway et Catalog |

Les API métier et Data restent internes. Les URLs Docker comme `http://orders:8083/v1/orders` ne s’ouvrent pas sur l’hôte. Après cinq minutes élargir la fenêtre Grafana pour retrouver la coupure.

## Terminal B · boutique et Logistics Intelligence

```powershell
& $python scripts/smartstock/demo.py --port 8765
```

Choisir quatre mots de passe temporaires distincts dans l’ordre admin, analyst, logistics, shop. Ne pas les projeter. Ouvrir http://127.0.0.1:8765/ dans deux profils Chrome séparés, Boutique et Analyse. L’application utilise quatre produits fictifs et cinq sites. Ctrl+C dans B ferme la démo. La relancer réinitialise ses données privées.

## Terminal C · lecture et preuve de permission

Refaire le bloc de préparation. Copier uniquement le nom aléatoire du projet A et le chemin relatif du dossier de rejeu. Les valeurs sont demandées à l’exécution.

```powershell
$id = Read-Host 'Nom du projet de recette bc suivi de 16 chiffres hexadecimaux'
if ($id -cnotmatch '^bc[0-9a-f]{16}$') { throw 'Projet invalide' }
$work = Join-Path $env:TEMP $id
$compose = Join-Path $work 'compose.json'
if (!(Test-Path -LiteralPath $compose)) { throw 'Attendre la pause de la recette A' }
$rejeu = Read-Host 'Dossier docs/rejeu-... du terminal A'
docker compose -p $id -f $compose ps --services --status running
@'
SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint
WHERE conrelid='inventory.stock'::regclass ORDER BY conname;
SELECT product_id, warehouse_id, quantity, reserved_quantity FROM inventory.stock ORDER BY 1;
SELECT order_id, status, allocation_strategy FROM inventory.stock_reservations ORDER BY 1;
SELECT published, count(*) FROM orders.outbox GROUP BY published;
'@ | docker compose -p $id -f $compose exec -T postgres psql -X -U aquasave -d aquasave -v ON_ERROR_STOP=1
Get-Content "$rejeu/pipeline.json" -Raw | ConvertFrom-Json | Select-Object published,broker,raw,staged,quarantined,dashboard
@'
import sys
sys.path.insert(0,"scripts/bc1")
import check
check.api("""
req(orders+"/v1/orders",200,token("staff","analyst"))
req(orders+"/v1/orders",403,token("staff","analyst"),dict(customer_id=1,product_id=101,quantity=1,unit_price_cents=750,currency="EUR"),"jury-denied")
""")
'@ | & $python - $work
```

## Déroulé et secours

| Étape | Action, données et résultat à commenter | Si le direct échoue |
|---|---|---|
| 1 · Intégrité | Dans C, montrer les CHECK sur le stock, 4 unités restantes du produit 101 et aucune unité du 102. Ouvrir les deux bilans Olist, 451 464 insertions puis zéro | [Schéma](../database/postgres/00_schema_snapshot.sql), [rapprochement](preuves-finales/load2.json) |
| 2 · SmartStock | Dans B, Mousseur éco ×12, Vérifier la disponibilité. Avant achat, Analyse → Pilotage → Comprendre le score puis Stratégies. Montrer les trois sites sur le même état, Lyon Est 81,25. Ajouter au panier et confirmer. La boutique affiche l’expédition optimisée, sans score interne | [Stratégies](preuves-soutenance/smartstock/strategies.png), [confirmation](preuves-soutenance/smartstock/confirmation.png) |
| 3 · Compensation | Retour au catalogue, Douchette pluie ×8, disponibilité, panier, confirmation. Paiement refusé, réservation libérée, stock revenu à la valeur précédant cet essai | [Trace des deux Sagas](preuves-soutenance/smartstock_ui.json), chercher stock_released |
| 4 · Flux | Revenir à A et C. Cas distinct, produit 101 à 750 centimes ×12 puis ×4, stock initial 20. Montrer une corrélation, une clé et un offset dans le JSON du rejeu. 12 événements à chaque étape, KPI de 120 € et 50 % de rupture | [Pipeline enregistré](preuves-soutenance/pipeline.json) |
| 5 · JWT | Dernier bloc Python de C, lecture analyst 200 puis création 403. Expliquer le 401 Gateway séparément | [Journal filtré](preuves-soutenance/collectif.txt) et [code du test](preuves-soutenance/collective.py) |
| 6 · Reprise | La coupure s’exécute automatiquement dans A après `Pipeline passed`. Dans Grafana comparer up et disponibilité métier avant, pendant et après. Lire les réponses 503 puis 200 | [Graphique](preuves-soutenance/metier.png) et [journal](preuves-soutenance/collectif.txt) |
| 7 · Mesures | Ouvrir `coherence.json` du rejeu. Comparer les plans, la baisse de débit à 50 clients, l’ETL et les 7 défaites de SmartStock à grande taille | [Audit chiffré](audit-final-rncp.md), [résultats complets](preuves-soutenance/coherence.json) |
| 8 · Crise | Relancer B, Analyse → Digital Twin. 10 jours, quatre produits, graine 42, activité normale puis crise combinée +120 %, Lyon Est fermé J3–J5, aucune livraison. Lecture, Pause, J6, J10. Comparer 100 % et 80,61 % | [État initial](preuves-soutenance/digital-twin/initial.png), [crise](preuves-soutenance/digital-twin/crise.png) |
| 9 · Correction | Budget 90 unités, Analyser et proposer des solutions → Voir ce scénario. En mode Analyse par règles, 286/330, gain simulé de 20. Montrer aussi les deux pertes | [Advisor](preuves-soutenance/digital-twin/advisor.png), [contrôle SQL](preuves-soutenance/digital_twin_chrome.json) |

## Fournisseur local facultatif

Aucun modèle réel validé pendant cet audit. Sur une machine autorisée disposant déjà d’un modèle conversationnel chargé, activer son serveur compatible OpenAI avec `GET /v1/models` et `POST /v1/chat/completions`, format JSON, sur la boucle locale. Exécuter dans B avant le démarrage. Adapter le port à 1234 si nécessaire. Pour un serveur sans authentification utiliser une session sans clé préexistante. Une clé éventuelle doit être injectée dans `TWIN_LLM_KEY` par un gestionnaire de secrets, jamais dans un fichier de recette.

```powershell
$env:TWIN_LLM_URL='http://127.0.0.1:11434/v1'
$models = (Invoke-RestMethod "$env:TWIN_LLM_URL/models" -TimeoutSec 5 -ErrorAction Stop).data
$models | Select-Object id
$model = Read-Host 'Identifiant exact du modele conversationnel autorise'
if ($model -cnotin $models.id) { throw 'Modele absent' }
$env:TWIN_LLM_MODEL=$model
$env:TWIN_LLM_TIMEOUT='12'
$env:TWIN_LLM_TOKENS='900'
& $python scripts/smartstock/demo.py --port 8765
```

Rejouer les étapes 8 et 9. Vérifier la requête dans le journal local du fournisseur et `mode=LLM` dans le corps de réponse du conseiller. Ne conserver que le modèle, le mode et les mesures simulées, sans les en-têtes. Contrôler budget, séquence et gain en ouvrant la proposition. En cas de `rules`, annoncer le repli. Pour le scénario déterministe, fermer B, ouvrir une nouvelle session sans variables TWIN_LLM et relancer B. Un modèle réel peut proposer un résultat différent.

## Rejouer les suites hors oral

Dans un terminal préparé, avec les dépendances du guide Windows. Exécuter les suites Docker successivement.

```powershell
Push-Location services/inventory
try { .\mvnw.cmd -B -ntp verify } finally { Pop-Location }
foreach ($dir in 'services/orders','services/payments') {
    Push-Location $dir
    try { .\.venv\Scripts\python -m pytest -q --tb=short } finally { Pop-Location }
}
python -m unittest discover -s tests
.\contracts\.venv\Scripts\python -m unittest discover -s contracts
.\contracts\.venv\Scripts\python scripts/export_openapi.py --check
Push-Location scripts/digital_twin
try { & $python -m unittest -v test_twin } finally { Pop-Location }
$ui = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $ui | Out-Null
git archive --format=zip -o "$ui/ui.zip" b738d33 frontend
Expand-Archive "$ui/ui.zip" -DestinationPath $ui
Push-Location "$ui/frontend"
try {
    npm.cmd ci --ignore-scripts --no-audit --no-fund
    npm.cmd test
    npm.cmd run build
} finally { Pop-Location }
```

Les scripts `scripts/smartstock/test_ui.py` et `scripts/digital_twin/browser_test.py` écrivent des preuves aux emplacements de publication. Les exécuter uniquement sur une copie de travail dédiée ou rediriger leurs sorties comme pendant l’audit. Pour mesurer de nouveau PostgreSQL et l’ETL sans écraser les résultats d’origine, disposer du CSV `data/raw/olist/olist_order_items_dataset.csv` et utiliser des sorties séparées.

```powershell
$dest = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dest | Out-Null
foreach ($bench in 'benchmark_postgres','benchmark_postgres_load','benchmark_etl') {
    & $python "scripts/seed/$bench.py" --output "$dest/$bench.json"
}
```
