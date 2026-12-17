# Recette collective · 16 décembre 2026

[Retour à l’audit](audit-final-rncp.md) · [Démarrage et données de test](demo-soutenance.md) · [Sorties filtrées](preuves-soutenance/collectif.txt)

## Références et points d’intégration

`git fetch --all --prune` effectué. `HEAD` et `origin/feature/olist-etl` pointent sur `7952227`. Aucune branche distante d’intégration dédiée repérée. `origin/main` pointe sur `6177892`. [SHA, bases et intersections](preuves-soutenance/coherence.json) obtenus par comparaison d’arbres, sans fusion. Les nombres sont les commits propres à gauche et à droite.

| Paire | Base | Écarts | Chemins modifiés des deux côtés |
|---|---|---|---|
| Ameni / Ikram `b738d33` | 5290650 | 22 / 10 | .gitignore, README.md, docker-compose.yml |
| Ameni / Idriss `4787a90` | 5290650 | 22 / 165 | .gitignore, docker-compose.yml et catalogue identique |
| Ikram / Idriss | 6177892 | 8 / 163 | .gitignore et modèle .env.example |
| Ameni / main | 5290650 | 22 / 2 | .gitignore, docker-compose.yml |

Ces intersections signalent des risques de conflit. Seul `data/seed/aquasave_catalog.json` a le même contenu des deux côtés, avec 24 produits et 24 stocks. Aucun conflit de lignes n’est déduit automatiquement. Le modèle d’environnement est signalé par son chemin, sans afficher ses valeurs.

- **Ikram** — `d11eb8e` recommandations, `6ff66ef` assistant local Qwen avec repli, `b738d33` documentation. Vérifier `git show b738d33:services/security.py` et `git show b738d33:services/gateway/app.py`. La Gateway attend `role` singulier et contient notamment `order_operator`. Les services métier exigent `roles` et excluent le champ singulier. Même clé de recette, même issuer et audience, mais GET et POST Orders avec le JWT officiel admin retournent **401**. Le POST de diagnostic est sans corps, donc sans preuve de checkout derrière la Gateway. Le routeur Inventory par identifiant ne suffit pas pour la liste, la recommandation et la comparaison.
- **Idriss** — depuis `729c8e9`, exigence de `iat` côté Dashboard (`66b032e`), actualisation des preuves d’accès catalogue (`2c50ae2`) et des ADR (`7d0c016` et `4787a90`). Dashboard sans `iat` refusé 401, lecture analyst valide, accès direct à Inventory confirmé.
- **Collectif** — conserver la racine Data et son seul Kafka. Intégrer les profils API, les trois relays, Catalog, Gateway et supervision. Unifier le nom MongoDB et ses URI, les dépendances de santé et les ports. Conserver les scripts PostgreSQL 00, 03, 05 à 15 et 99 dans leur ordre. Le fichier 98 de la recette est temporaire. Combiner les règles d’exclusion, conserver les instructions des deux README et faire valider les noms de variables sans transporter de valeurs.

## Portée du démarrage

La racine publiée sur la branche d’Ameni démarre PostgreSQL et MongoDB seuls. **Démarrage complet validé sur composition isolée générée** par [collective.py](preuves-soutenance/collective.py), `scripts/bc1/prepare.py` et `complete.py`. Ce résultat ne valide pas un futur fichier commun fusionné. Les archives Git fournissent les répertoires Data, Catalog, Gateway, observabilité et frontend. Le projet aléatoire possède ses volumes et son réseau. Les secrets sont éphémères. Les ports de consultation sont liés au loopback. Vite tourne sur l’hôte.

Services lancés après initialisation de Kafka et MinIO — PostgreSQL, MongoDB, Inventory, Payments, Orders, Catalog, Gateway, trois relays, Prometheus, Grafana, spark-orders, spark-alerts, ingest-raw, stage-events et dashboard-api. JAR Inventory issu de Maven verify. Le runtime Spark/Delta local `bc5323a954a907f3ab-data` a reçu le code de la révision Data inspectée. Construction intégrale des dépendances ML, Jaeger, serveur Qwen, reconstruction Olist et toutes les tâches optionnelles hors de cet essai. Le compte MongoDB de recette est celui d’initialisation. Le réduire avant un déploiement partagé.

## Suites exécutées

[Sorties des suites](preuves-soutenance/tests.txt) — 310 tests réussis au dernier passage de chaque suite, dont les tests des innovations. Ce total ne compte ni contrôles Chrome, ni builds, ni contrôles HTTP de recette. Il n’implique pas que toute l’intégration est réussie.

| Suite | Résultat |
|---|---|
| Inventory Maven verify | 149 réussis, aucun ignoré |
| Orders pytest | 49 réussis |
| Payments pytest | 63 réussis et 1 erreur de préparation PostgreSQL sur `test_invalid_bodies_are_422_without_writes[None]`, puis 64 réussis en relance isolée sans modification du code |
| unittest racine et contrats | 18 et 12 réussis |
| Digital Twin unittest | 9 réussis |
| Frontend Ikram sur archive temporaire | 9 réussis, build Vite réussi |
| OpenAPI | Inventory, Orders et Payments valides, aucune dérive |

### Parcours et contrôles négatifs

| Vérification | Observation et preuve |
|---|---|
| Catalog → réservation → paiement → confirmation | Produit 101 à 750 centimes. 12 unités automatiques, 4 explicites. 201 puis 200 pour le rejeu de la même clé, deux commandes distinctes sur deux pages avec curseur. Prix à 749 refusé 409, produit 999 absent 404. [Assertions](preuves-soutenance/collective.py) |
| Concurrence et reprise | `services/orders/tests/test_orders.py`, tests `test_parallel_same_key_has_one_order`, `test_parallel_orders_cannot_oversell`, `test_auto_checkout_keeps_decision_across_payment_outage` et `test_payment_declined_releases_stock`. Reprise 503 → 200 et restitution Kafka également documentées dans [l’ancienne recette](preuves-finales/checks.txt) |
| Boutique assistée | Une réservation confirmée, une libérée, deux séquences comportant chacune cinq événements des trois domaines. Stock identique avant et après le refus. [Résultats Chrome](preuves-soutenance/smartstock_ui.json). Le broker est testé séparément |
| Outbox → Kafka | [12 identifiants](preuves-soutenance/pipeline.json) dans les Outbox publiées et 12 au broker, mêmes ensembles. Schéma, topic et clé vérifiés sur orders.events, payments.events, inventory.events et logistics.events. Une corrélation par commande. Pour l’automatique, warehouse_id initial nul puis allocated_warehouse_id 1 et stratégie SMARTSTOCK à la confirmation. Cas explicite sans les deux champs supplémentaires |
| Spark → Delta → Data API | Triplets topic, partition, offset identiques entre broker, raw et staging. 12/12, zéro quarantaine, site SmartStock conservé. Deux ventes, 12 000 centimes, stock 101 restant de 4, stock 102 nul, taux instantané 50 %. Le KPI est apparu avant la convergence du staging. Les traitements sont parallèles |
| Droits SQL | `scripts/bc1/check.py` donne `f\|f\|f\|f\|f`. Cinq interdictions vérifiées, dont lecture du stock par inventory_relay, modification du payload par orders_relay et accès de olist_loader aux paiements |
| Disponibilité | Trois API, `/health` à 200 pendant la panne, `/ready` à 200 → 503 → 200. `/metrics` reste accessible. Compteurs HTTP, histogrammes et Outbox présents. Scrape `up` reste à 1 pendant que `aquasave_service_ready` suit 1 → 0 → 1. Arrêt volontaire du seul PostgreSQL privé |

### Autorisations observées

Contrat appliqué dans `services/aquasave_runtime.py` et `services/inventory/src/main/java/fr/aquasave/inventory/ServiceFilter.java`. HS256, `iss=aquasave-gateway`, `aud=aquasave-api`, `sub`, `iat`, `exp`, durée maximale 900 s, liste `roles`. Les droits dépendent des rôles et du sujet technique. Les anciennes indications au singulier dans les rapports historiques sont obsolètes. Les appels sans JWT, à signature invalide, audience ou issuer erroné, expirés, trop longs ou avec rôle inconnu sont refusés.

| Rôle | Preuve directe |
|---|---|
| admin | Liste 200 et création 201. Échec Gateway décrit plus haut |
| analyst | GET Orders 200, POST Orders avec corps valide 403. Dashboard accessible |
| logistics | GET Orders 200, lecture entrepôts testée aussi avec analyst + logistics |
| catalog_manager | POST Orders 403. Administration Catalog via JWT commun non démontrée |
| customer | GET Orders filtré sur 1 ou 2 donne 403 dans les deux cas. Aucun accès à autrui observé. La consultation de ses propres commandes reste à construire |
| service_account | dashboard lit la liste de stock, reçoit 403 sur entrepôts et comparaison. orders ne lit pas la liste globale. Sujet inconnu ou mélange technique/humain refusé |

La boutique refuse la substitution de `customer_id` avec 422. Son profil assisté ne constitue pas un compte customer. Décider ensemble de la relation stable entre `sub` et client, imposer le filtre côté serveur et tester A→A, A→B, B→A, accès par identifiant et curseur. Aligner la validation des six rôles sur Gateway sans élargir les scopes. Vérifier les quotas annoncés dans `b738d33:docs/gateway.md` (120 appels API et 10 connexions par minute, compteurs locaux par IP). Le 429 n’a pas été mesuré ici.

### Interfaces

[Inventaire Chrome](preuves-soutenance/interfaces.json) · [Catalogue](preuves-soutenance/catalog.png) · [Overview](preuves-soutenance/overview.png) · [Orders](preuves-soutenance/orders.png) · [Logistics](preuves-soutenance/logistics.png) · [Observabilité](preuves-soutenance/observability.png). Un statut nul correspond à la navigation par fragment sans nouveau document. Le catalogue affiche le produit Test. Overview, Orders et Logistics restent des écrans d’attente. Recommandations personnalisées, assistant et session authentifiée du portail non validés de bout en bout. Les interfaces SmartStock et Twin sont accessibles sur leur façade locale et testées aussi à 390 px.

Premier essai gêné par le port 18080 déjà occupé. Reprise sur 28765. Avec trois cibles, le [tableau d’origine](preuves-soutenance/grafana-avant.png) filtre Gateway et Catalog, donc ne montre aucune série métier. La découverte des deux cibles supplémentaires n’a pas convergé en 30 s lors de l’essai suivant. Le script fixe la relecture à 4 s dans la copie temporaire. Le dernier essai s’est terminé avec un code de sortie 0 et les cinq cibles à 1. Chrome affiche les deux services en vert sur le tableau d’Ikram et la chute de disponibilité des trois API sur la vue métier. [Cibles mesurées](preuves-soutenance/cibles.json) · [Prometheus](preuves-soutenance/prometheus.png) · [Grafana original](preuves-soutenance/grafana.png) · [vue métier isolée](preuves-soutenance/metier.png) · [définition importable](preuves-soutenance/metier.json).
