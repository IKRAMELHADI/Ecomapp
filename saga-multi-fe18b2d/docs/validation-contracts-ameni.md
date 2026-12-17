# Validation locale — lot 1, contrats API Ameni

12 décembre 2026. **Publication documentaire vérifiée ; baseline métier PostgreSQL incomplète et lot non clôturé pour intégration.** Docker Desktop Linux n’est pas joignable. Aucun lot suivant, merge ou changement métier n’a été engagé. Le [guide et backlog](integration-contracts-ameni.md) indique ce qui est disponible et ce qui reste futur.

## État initial et préservation

- Branche `feature/olist-etl`, HEAD `44b9f97c4ed8d4ac439e5484c1cbc6ab8f3115e8`, identique à `origin/feature/olist-etl`.
- État initial : seulement `?? docs/audit-integration-pre-merge.md`, rapport existant conservé intégralement ; aucune modification suivie ni entrée dans l’index.
- `git fetch --all` réussi ; références distantes inchangées : Ikram `b738d33f4f7abde0ee1e2840dafe01cf46b2c016`, Idriss `7eb6cb892fd20449a19844667da447ba67b2ab3f`. Aucune opération sur leurs branches.
- Baseline de préservation : empreintes de 91 fichiers (89 suivis, `.env`, audit). Le seul fichier préexistant modifié volontairement est `README.md`, pour deux liens de documentation. Le code des trois services, le SQL, les tests existants, `.env` et l’audit restent inchangés. Aucun contenu/empreinte de secret n’est publié.
- Aucun stash, checkout, worktree, commit, push, PR, merge, rebase, reset ni changement de configuration Git pendant ce lot. Aucun serveur lancé contre les données de développement. Aucun seed, migration ou chargement réalisé.

## Fichiers créés et modifiés

| Fichier | Nature / rôle |
|---|---|
| `contracts/openapi/inventory.yaml` | Créé : export Inventory, 6 chemins / 8 opérations, inclut PUT/confirm/release |
| `contracts/openapi/payments.yaml` | Créé : export du générateur FastAPI, 2 chemins / 2 opérations |
| `contracts/openapi/orders.yaml` | Créé : export du générateur Django/Pydantic, 2 chemins / 2 opérations ; pas de GET collection inventé |
| `scripts/export_openapi.py` | Créé : génération hors ligne, compléments documentaires, contrôle de références et mode `--check` sans écriture |
| `contracts/requirements-dev.txt` | Créé : dépendances du seul outil de contrat, séparées des services |
| `contracts/test_openapi.py` | Créé : 10 tests de contrat, sans fixtures PostgreSQL ni Docker |
| `docs/integration-contracts-ameni.md` | Créé : règles d’intégration, 10 exemples JSON vérifiés, critères et backlog détaillé des six domaines demandés |
| `docs/validation-contracts-ameni.md` | Créé : ce bilan et les blocages de recette |
| `README.md` | Modifié : deux liens vers guide et validation |

Le rapport `docs/audit-integration-pre-merge.md` était déjà non suivi avant ce lot : il apparaît dans Git mais n’a pas été créé ni modifié par ce lot. `contracts/.venv/` et les sorties Maven `target/` sont des fichiers locaux ignorés, pas des livrables à versionner. Aucun log de test dupliqué n’a été ajouté au dépôt.

## Baseline avant publication

| Contrôle / commande | Résultat observé | Ce que cela prouve / ne prouve pas |
|---|---|---|
| `git status`, branches/remotes, `git fetch --all`, SHA des sommets | Réussis, état ci-dessus | Références connues et travail local préservé ; aucune publication |
| `docker info --format '{{.ServerVersion}}'` avec accès du compte local, vérifié deux fois | Échec : pipe `dockerDesktopLinuxEngine` absent | Moteur indisponible ; pas seulement un test ignoré ou une DB vide |
| Inventory : `mvnw.cmd -o -B -ntp verify` | **Échec infrastructure**, Testcontainers : `Could not find a valid Docker environment` | Java 21 et compilation accessibles ; Surefire rapporte 1 erreur d’initialisation, 0 échec d’assertion ; aucune validation métier réussie |
| Payments : `.venv/Scripts/python.exe -B -m pytest --collect-only -q -p no:cacheprovider` | **64 tests collectés, non exécutés** | Import/découverte corrects ; exécution PostgreSQL en attente de Docker |
| Orders : même commande `--collect-only` dans son dossier | **47 tests collectés, non exécutés** | Import/découverte corrects ; parcours avec vrais Inventory/Payments non rejoué |
| Orders : `.venv/Scripts/python.exe -B manage.py check` | Aucun problème | Configuration Django vérifiée, pas la Saga avec DB |
| Racine : `python -B -m unittest discover -s tests -v` | **17 réussis**, aucun ignoré | Régressions seed/validateurs et appels simulés ; aucune écriture de développement |

Environnements existants vérifiés sans réinstallation : Python 3.14.3 ; Payments FastAPI 0.165.1/Pydantic 2.14.4/pytest 9.2.0 ; Orders Django 6.1.4/Pydantic 2.14.4/pytest 9.2.0. Java 21.0.10. `pip check` réussit séparément pour Payments, Orders et l’environnement contrats.

Les suites Payments/Orders n’ont pas été lancées avec des fixtures vouées à échouer et à tenter leur nettoyage sans Docker. Leur collecte ne compte **pas** comme un succès. Les 105 tests Inventory, 64 Payments et 47 Orders documentés historiquement restent des références antérieures ; aucune de ces suites métier n’est annoncée verte aujourd’hui.

## Validation de la publication

| Contrôle | Résultat |
|---|---|
| Export depuis les générateurs réels, sans lifespan/pool/réseau | Trois documents créés, valides OpenAPI 3.0.3/3.1 |
| `contracts/.venv/Scripts/python.exe -B scripts/export_openapi.py --check` | Réussi : trois contrats à jour ; aucune écriture |
| `contracts/.venv/Scripts/python.exe -B -m unittest discover -s contracts -p test_openapi.py -v` | **10 tests réussis**, aucun ignoré |
| Exemples du guide | **10 JSON** validés contre les schémas correspondants ; valeurs illustratives, pas transactions persistées |
| Comparaison Inventory | Huit opérations réelles, sept DTO, noms JSON/types/bornes d’entrée/required comparés aux sources Java ; sérialisation HTTP non rejouée |
| Vérifications Python sans DB | Vrais routeurs et sérialiseurs Payments/Orders : IDs invalides, int32 dépassé, booléen/chaîne/flottant refusés dans le JSON, erreurs 422/404/405/415/413 selon le service, refus métier sérialisé |
| Cas négatifs du contrôleur de publication | Exports absents/périmés rejetés sans écriture ; `$ref` cassée rejetée ; aucune référence distante autorisée |

Les tests Python en processus utilisent un transport ASGI/Django sans serveur ; la création de pool/le runtime métier sont interdits. Ils ne testent pas une réservation ou un paiement réel. L’exporteur interdit lui-même les connexions réseau et ne charge pas `.env`. Les métadonnées supplémentaires viennent des contrôleurs/SQL et sont expliquées dans le guide ; aucun schéma de requête métier n’a été assoupli.

## Problèmes rencontrés et limites

1. **Docker bloquant.** Le démarrage de Docker Desktop a été demandé à Ameni ; aucune tentative de démarrer ses conteneurs ou volumes existants n’a été faite. Rejouer les trois suites isolées demeure nécessaire pour clôturer la baseline.
2. **Générateurs documentaires partiels.** Orders omettait des réponses/headers et les schémas d’erreur ; Payments incluait son schéma d’erreur en ligne. L’export factorise/complète ces descriptions sans toucher aux handlers ni changer les réponses réellement servies. Les exports sont donc plus complets que les `/openapi.json` actuels ; le mécanisme est centralisé dans l’exporteur, pas recopié entre documents.
3. **Références OpenAPI 3.1.** La validation de structure seule ne suffisait pas à détecter toute référence de schéma inexistante. Un contrôle explicite local est ajouté et vérifié par un test négatif.
4. **Erreur Inventory 400 non normalisée.** Le corps framework exact reste à constater avec l’API/DB temporaire ; aucun faux schéma ProblemDetail universel n’a été publié pour ces erreurs. Les 404/409/503 métier sont documentées séparément.
5. **Avertissement Git du bac à sable.** Lecture du fichier global `~/.config/git/ignore` refusée ; aucune configuration n’a été changée. La règle locale exclut bien `contracts/.venv/` ; l’état local et le diff restent lisibles.

## Commandes restant à exécuter quand Docker Linux sera disponible

Ne pas démarrer le Compose de développement pour cette recette. Vérifier la disponibilité de `postgres:16` pour les fixtures Python (`--pull=never`), sans toucher aux volumes existants. Depuis chaque dossier indiqué :

```powershell
# services/inventory : Testcontainers jetable, puis JAR nécessaire à Orders
.\mvnw.cmd -B -ntp verify
# services/payments : conteneur PostgreSQL unique en tmpfs
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider
# services/orders : PostgreSQL temporaire + vrais Inventory/Payments sur ports libres
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short
```

Puis vérifier la suppression des conteneurs créés par les fixtures et mettre à jour ce bilan avec les **résultats observés**, sans modifier les tests pour masquer une panne. La documentation/les exports sont prêts pour revue locale ; l’acceptation finale du lot et le passage au lot suivant attendent cette baseline et la validation d’Ameni.

## Résultat de `git status --short`

```text
 M README.md
?? contracts/
?? docs/audit-integration-pre-merge.md
?? docs/integration-contracts-ameni.md
?? docs/validation-contracts-ameni.md
?? scripts/export_openapi.py
```

Les trois contrats, exigences de l’outil et tests sont détaillés avec `git status --short --untracked-files=all`. Rien n’est ajouté à l’index. Tous les commits, messages, pushs et PR restent à la charge d’Ameni.
