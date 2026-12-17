# Démonstration Digital Twin et AI Advisor

## Démarrer

Depuis PowerShell, Docker Desktop en mode Linux et JDK 21 actif avec JAVA_HOME. Les environnements Orders, les images postgres:16 et mongo:8 et le JAR Inventory sont ceux du [guide SmartStock](demo-smartstock.md). Sur une machine neuve, suivre sa préparation jusqu'au Maven verify. Le module de simulation compile les sources Java dans un dossier temporaire au premier appel.

```powershell
Set-Location 'C:\Users\User\Desktop\MS_Efrei\Data_Use_Case\Ecomapp'
$env:PYTHONUTF8='1'
$env:OUTBOX_ENABLED='false'
$python=(Resolve-Path services/orders/.venv/Scripts/python.exe).Path
& $python scripts/smartstock/demo.py --port 8765
```

Saisir des mots de passe temporaires distincts pour admin, analyst et logistics, puis laisser shop vide pour désactiver la boutique. Une saisie vide désactive le rôle correspondant. Ouvrir [http://127.0.0.1:8765/](http://127.0.0.1:8765/), choisir Analyse et sélectionner Digital Twin dans Logistics Intelligence. Le profil Boutique ne peut pas accéder au jumeau. Arrêter par Ctrl+C dans le même terminal. Les instances PostgreSQL et MongoDB temporaires sont retirées par le lanceur. Aucun arrêt global Docker.

## Soutenance en quatre minutes

1. **0:00–0:40.** Montrer la provenance Inventory synthétique, cliquer sur Début et sur deux sites. Lire le physique, le réservé et le libre. [État initial](assets/digital-twin/initial.png).
2. **0:40–1:15.** Choisir Activité normale, laisser dix jours, les quatre produits et la graine 42, puis lancer. Aller à J10 et noter le taux de service.
3. **1:15–2:10.** Choisir Crise combinée, variation 120, Lyon Est fermé de J3 à J5, sans livraison programmée. Lancer. Montrer les 152 unités bloquées à Lyon à J3, les autres flux, Lecture puis Pause et le rétablissement à J6. [Crise](assets/digital-twin/crise.png).
4. **2:10–3:10.** À J10, afficher les refus et les stratégies. Comparer les 12 ruptures SmartStock aux 10 de Max Available. Régler le budget à 90 unités puis cliquer sur Analyser et proposer des solutions. Les propositions sont déjà rejouées à leur affichage. [Advisor](assets/digital-twin/advisor.png).
5. **3:10–4:00.** Ouvrir Voir ce scénario pour la première correction. Montrer les 90 unités mobilisées et les 20 demandes supplémentaires servies. Comparer les graphiques et la [preuve SQL](../docs/preuves/validation/digital_twin_chrome.json). Laisser le jury modifier la demande, le budget ou les livraisons. Réinitialiser avant une nouvelle hypothèse. [Mobile](assets/digital-twin/mobile.png).

## Fournisseur facultatif

Sans TWIN_LLM_URL ou TWIN_LLM_MODEL, la démonstration utilise Analyse par règles. Exemple de configuration fictive pour un serveur local compatible, dans le terminal de lancement avant demo.py.

```powershell
$env:TWIN_LLM_URL='http://127.0.0.1:11434/v1'
$env:TWIN_LLM_MODEL='modele-local-compatible'
$env:TWIN_LLM_TIMEOUT='12'
$env:TWIN_LLM_TOKENS='900'
```

Remplacer le nom par un modèle installé. TWIN_LLM_KEY est facultative et doit être injectée côté serveur via un gestionnaire de secrets si nécessaire. Ne jamais la placer dans le navigateur ou dans Git. Le client ajoute /chat/completions à l'URL de base et demande du JSON. Délai borné entre 1 et 30 secondes par opération et sortie demandée entre 128 et 1 800 tokens. Le [schéma strict](../scripts/digital_twin/advice.json) est transmis au modèle et imposé par Pydantic. Seule une réponse utilisable et vérifiée active Analyse LLM. Le test Chrome désactive le fournisseur pour garantir la reproductibilité.

## Reproduire les contrôles

Fermer la démo avant le test navigateur pour libérer 8765. Utiliser le même terminal et la variable python initialisée plus haut. Installer Playwright si nécessaire dans cet environnement et disposer de Chrome. Les mesures et captures remplacent les preuves locales, ce qui change les empreintes de publication.

```powershell
& $python -m pip install playwright==1.66.0
Push-Location scripts/digital_twin
try { & $python -m unittest -v test_twin } finally { Pop-Location }
& $python scripts/digital_twin/measure.py
& $python scripts/digital_twin/browser_test.py
.\contracts\.venv\Scripts\python -c "import json;from openapi_spec_validator import validate;validate(json.load(open('scripts/digital_twin/openapi.json',encoding='utf8')))"
```

## Intégration pour Ikram

Le frontend collectif reste intact. Utiliser l'élément aqua-smartstock et son transport décrit dans le [guide existant](demo-smartstock.md). Distribuer app.js, style.css, twin.js et twin.css dans le même dossier. Le bouton Digital Twin charge le module et ses styles dans le Shadow DOM. L'adaptateur doit préserver la chaîne de requête de twin/snapshot?source=inventory ou synthetic et transmettre les POST twin/compare et twin/advisor. Aucun JWT technique côté interface.

La façade locale transforme la session de démonstration en identité BC1 vérifiée côté serveur. Pour une intégration commune, utiliser le service indépendant avec la clé officielle injectée côté serveur, INVENTORY_URL pointant sur Inventory et une seule instance pour le cache mémoire. Exemple de lancement hors démo avec ces variables déjà configurées :

```powershell
& $python -m uvicorn api:app --app-dir scripts/digital_twin --host 127.0.0.1 --port 8770 --workers 1
```

Ce port est proposé pour l'intégration. Seule l'URL de démo sur 8765 a été ouverte dans Chrome. Publier les quatre opérations du [contrat](../scripts/digital_twin/openapi.json) derrière la Gateway. Le serveur réutilise la permission de lecture humaine BC1 commune à admin, logistics et analyst. Les JWT exigent HS256, AQUASAVE_JWT_SECRET, iss aquasave-gateway, aud aquasave-api, sub, iat, exp, durée maximale 900 secondes et tableau roles. Interdire customer, catalog_manager seul et service_account. Le sujet dashboard conserve exclusivement GET /v1/inventory côté Inventory. Ne pas réutiliser le rôle singulier de l'ancienne Gateway. Aucun accès aux commandes client ni dépendance au mapping customer_id. Prévoir limitation de débit et taille de corps à l'entrée avant exposition réseau. La Gateway collective reste à raccorder et à valider.
