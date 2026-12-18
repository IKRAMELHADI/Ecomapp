# Démonstration SmartStock sous Windows

**Démonstration locale assistée, indépendante de la Gateway.** Le navigateur appelle une façade FastAPI sur la boucle locale. Elle interroge Catalog GraphQL, Inventory Spring, Orders Django et Payments FastAPI. PostgreSQL et MongoDB tournent dans deux conteneurs temporaires. Les quatre produits, le client et les stocks des cinq centres sont fictifs. L'allocation, le paiement simulé par Payments, les écritures et les compensations passent par les services métier.

## Démarrage

Depuis la racine du dépôt. Prévoir Docker Desktop en mode Linux, Chrome, JDK 21 avec JAVA_HOME, Python 3.14 et le lanceur py. La démo ne dépend pas du `docker-compose.yml` : elle démarre sa propre plateforme temporaire. Utiliser uniquement des mots de passe temporaires distincts à l'invite locale.

```powershell
docker pull postgres:16
docker pull mongo:8
foreach ($dir in 'services/orders-service','services/catalog-service') {
    if (!(Test-Path "$dir/.venv/Scripts/python.exe")) {
        py -3.14 -m venv "$dir/.venv"
    }
}
& services/orders-service/.venv/Scripts/python.exe -m pip install -r services/orders-service/requirements-dev.txt
& services/catalog-service/.venv/Scripts/python.exe -m pip install -r services/catalog-service/requirements.txt
$python = (Resolve-Path 'services/orders-service/.venv/Scripts/python.exe').Path
$env:PYTHONUTF8='1'
$env:OUTBOX_ENABLED='false'
Push-Location services/stock-service
try { .\mvnw.cmd -B -ntp package -DskipTests } finally { Pop-Location }
& $python scripts/smartstock/demo.py
```

La démo exige les images présentes localement et le JAR Inventory à jour (`services/stock-service/target`). Orders et Payments tournent dans l'environnement d'Orders ; le Catalogue du dépôt tourne dans son propre environnement, car ses versions de dépendances diffèrent de celles de Payments.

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
Push-Location scripts/digital_twin
try { & $python -m unittest test_twin } finally { Pop-Location }
Push-Location services/orders-service
try { & $python -m pytest -q --tb=short } finally { Pop-Location }
& $python -m pip install playwright==1.66.0
$env:SS_TEST_PORT='8765'
& $python scripts/smartstock/test_ui.py
```

Deux réponses simulées au niveau du navigateur testent uniquement l'absence de produits et l'erreur 503. Toutes les captures et commandes utilisent ensuite les services. Le test vérifie les refus 401/403, le rejet d'un prix modifié (409) et d'un customer_id fourni à la façade (422). Il contrôle le rejeu par clé, le paiement unique, les douze unités consommées, la restitution après refus et une corrélation par Saga. Les listes d'événements du JSON sont triées par nom, sans valeur chronologique.

Pour fermer la démonstration interactive, utiliser Ctrl+C dans le terminal qui exécute demo.py. Le lanceur Chrome se ferme automatiquement.
