# Livraison sélective · AquaSave

Le répertoire `saga-multi-fe18b2d` est une extraction de travail sans dépôt Git autonome. Ne pas y lancer de commande de publication. Le dossier contient aussi les environnements de test, les compilations et les captures de régression locales. Seuls les 64 chemins de [fichiers.txt](fichiers.txt) sont dans le [patch](paiement-saga.patch). [Empreintes](SHA256.txt).

## Préparation par la personne responsable de la publication

Utiliser un dépôt de travail distinct déjà positionné sur `fe18b2d042efcb3adee4c24470462afbef53563e` et une branche de travail personnelle. Ne pas appliquer sur la structure du commit `7952227`. Si le dépôt a avancé, comparer à nouveau les contrats et les migrations 19 et 20 avant toute intégration.

Depuis le répertoire parent contenant `livraison-multi-fe18b2d`, ouvrir PowerShell. Les commandes suivantes vérifient le patch puis l’appliquent aux fichiers de la copie choisie sans toucher à l’index.

```powershell
$lot = (Resolve-Path .\livraison-multi-fe18b2d).Path
$patch = Join-Path $lot 'paiement-saga.patch'
$files = @(Get-Content "$lot/fichiers.txt")
$expected = (Get-Content "$lot/SHA256.txt")[1].Split(' ')[0]
if ((Get-FileHash $patch -Algorithm SHA256).Hash -ne $expected -or $files.Count -ne 64) { throw 'Lot incorrect' }
Set-Location -LiteralPath (Read-Host 'Racine du dépôt distinct sur la base stable')
if ((git rev-parse HEAD) -ne 'fe18b2d042efcb3adee4c24470462afbef53563e') { throw 'Autre base' }
if (git status --porcelain) { throw 'Copie déjà modifiée' }
git apply --check --index $patch
if ($LASTEXITCODE) { throw 'Incompatibilité avec la base ou son index' }
git apply $patch
if ($LASTEXITCODE) { throw 'Application interrompue' }
git status --short --untracked-files=all -- $files
```

Examiner les changements et exécuter les vérifications de `docs/paiement-saga.md` dans la copie. Dans l’outil Git, sélectionner uniquement les chemins listés. Contrôler le contenu de l’index avant la publication personnelle.

```powershell
$staged = @(git diff --cached --name-only)
if ($staged.Count -ne 64 -or (Compare-Object $files $staged)) { throw 'Sélection différente du manifeste' }
git diff --cached --stat
git diff --cached --check
```

Ne pas publier les deux répertoires de travail en bloc. Le patch a été appliqué et comparé octet par octet dans une extraction temporaire neuve. La validation de l’index de destination dépend de la copie choisie. Aucun index utilisateur n’a été modifié.
