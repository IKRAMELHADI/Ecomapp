# AquaSave · Audit final RNCP40875 BC1 EC1

16 décembre 2026 · Branche `feature/olist-etl` · `7952227`

**Avis de soutenance — présenter deux parcours reliés par les mêmes contrats.** La boutique assistée et le jumeau fonctionnent localement. Une deuxième recette prouve la propagation jusqu’au lac et au dashboard. Les commandes de ces deux environnements sont différentes. L’entrée unifiée par la Gateway reste bloquée.

[Recette collective](recette-collective-finale.md) · [Matrice des 29 critères](matrice-evaluation-finale.md) · [Démo en neuf étapes](demo-soutenance.md) · [Checklist](checklist-soutenance.md) · [Pièces brutes](preuves-soutenance/)

## Décision pour le jury

- **Montrable en direct** — contraintes PostgreSQL, idempotence, réservation et compensation, choix de l’entrepôt, permissions directes, collecte Prometheus, interruption et récupération PostgreSQL, chaîne Kafka → Spark → Delta et KPI, jumeau en lecture seule et recommandations évaluées.
- **Montrable sur preuves antérieures** — chargement Olist réel, restauration, reprise Kafka, pgbench, plans et benchmarks. Les contrôles de cohérence ont été réexécutés. Aucune nouvelle durée de benchmark n’est attribuée à cette machine.
- **À intégrer** — émission et acceptation du même JWT, association fiable du sujet à son client, routage Inventory, navigation métier de la SPA d’Ikram, livraison d’un Compose commun versionné. Ni la connectivité interne ni un bouton de démonstration local ne couvrent ce parcours.
- **À ne pas revendiquer** — haute disponibilité, temps réel strict pour tous les flux, garantie globale exactly-once, fournisseur LLM réel, supériorité systématique de SmartStock ou paiement bancaire réel.

### Résultat de l’évaluation préparatoire

**112/145 en collectif**. La lecture limitée aux preuves attribuables à Ameni donne **89/145** sur la même grille collective. Le jury ne fournit pas de barème individuel distinct. Aucun bonus inclus.

| Niveau collectif | Critères | Lecture |
|---|---|---|
| Professionnel • 13 | 2, 3, 4, 7, 12, 13, 15, 18, 19, 22, 26, 28, 29 | Démonstration ou pièce technique ciblée |
| Intermédiaire • 15 | 1, 5, 6, 8, 9, 11, 14, 16, 17, 20, 21, 23, 24, 25, 27 | Renforcer la validation métier, la couverture ou les mesures |
| Débutant • 1 | 10 | Pas de bascule de l’ensemble du système |

Les résultats de l’équipe incluent les preuves documentaires des branches distantes. Revoir en priorité les critères 14, 16 et 17 après correction Gateway, puis 10 avec une preuve de continuité. Les tests de restauration et de reprise soutiennent le critère 12.

## Cohérence des résultats publiés

[Contrôle exécutable](preuves-soutenance/coherence.py) et [résultats détaillés](preuves-soutenance/coherence.json). Le contrôle relit les fichiers publiés, vérifie les cardinalités et recalcule les statistiques disponibles. Il ne reconstitue pas les journaux unitaires pgbench à partir des résumés.

| Expérience | Résultat conservé | Limite |
|---|---|---|
| [EXPLAIN ANALYZE](../artifacts/validation/postgres_performance.json) | Même résultat. Médianes des cinq exécutions avant et après indexation, Seq Scan 0,571 ms et Index Scan 0,030 ms | Recherche sélective client 42 sur juin 2026, une partition parmi 25, 240 000 commandes. Aucun facteur général d’accélération |
| [pgbench](../artifacts/validation/postgres_load.json) | 9 séries, aucune transaction échouée, 1 224 546 insertions, 1 464 546 lignes finales. Cardinalité et échantillons concordants | tmpfs, charge synthétique. Le débit baisse à 50 clients |
| [ETL](../artifacts/validation/etl_benchmark.json) | CSV Olist de 112 650 lignes, SHA-256 local concordant. 3 essais par méthode, médianes INSERT 7,213029 s, batch 1 000 lignes 0,764782 s, COPY 0,219194 s. Empreinte et sommes prix/port concordantes | Table brute, politiques de transaction distinctes. Ne mesure pas tout le chargement relationnel |

| Charge | Lecture TPS | p95 ms | Écriture TPS | p95 ms |
|---|---:|---:|---:|---:|
| 10 clients | 54 451,1 | 0,267 | 36 018,0 | 0,452 |
| 25 clients | 75 991,7 | 0,630 | 39 065,6 | 1,356 |
| 50 clients | 69 489,6 | 1,430 | 37 999,3 | 3,308 |

Les trois séries à un client et les percentiles figurent dans `coherence.json`. La hausse de latence et la chute de débit justifient un essai sur stockage durable avant dimensionnement. [Protocole et graphiques](benchmark-performance.md).

**Historique Olist** — [premier passage](preuves-finales/load1.json) de 451 464 insertions sur six tables, [second passage](preuves-finales/load2.json) sans insertion, aucune différence déclarée. Sur 99 441 commandes, 98 089 égalités strictes et 98 362 à ±1 centavo. Avec cette tolérance, 39 sous-paiements, 264 surpaiements, 775 commandes sans article et une sans paiement. Conserver ces écarts source. Séparer BRL et EUR. Les jeux de recette de deux commandes sont exclus de ce constat.

**Indicateurs Data publiés** — `git show 4787a90:docs/adr/ADR-005-kafka-spark-streaming.md`. Micro-lots de 2 s, p95 documenté de 3,4 s contre 6,4 s précédemment pour une cible sous 5 s sur le périmètre mesuré, hors stock. Essai de retard à 150 messages/s, pic de 559 et rattrapage en 16,8 s sans perte rapportée. Le consommateur dédié aux refus de paiement a son propre périmètre. L’expérience à trois brokers reste séparée du broker unique de recette. L’ADR-003 du même dossier rapporte une compaction de 148 à 4 fichiers et une lecture de 3,1 à 1,5 s. Ces chiffres d’Idriss n’ont pas été remesurés pendant l’audit.

## Innovations hors barème

### SmartStock

[Preuve Chrome](preuves-soutenance/smartstock_ui.json) · [stratégies](preuves-soutenance/smartstock/strategies.png) · [critères](preuves-soutenance/smartstock/criteres.png)

Sur le même instantané de 12 mousseurs demandés, FIRST_FIT sélectionne Paris Nord, MAX_AVAILABLE Nantes et SMARTSTOCK Lyon Est. Les six contributions affichées 29,02 + 5,96 + 13,61 + 14,39 + 8,46 + 9,81 donnent 81,25 pour 81,248629577… avant arrondi. L’estimation ne réserve rien. Après confirmation, 12 unités sont déduites. Le rejeu conserve une commande et un paiement. La réponse de confirmation se limite à `confirmed` et `optimized`. Les vues réservées sont refusées à la boutique. Cette observation est limitée aux réponses et routes testées.

[Benchmark](benchmark-smartstock.md) — cohérence des 540 lignes JSON/CSV et de l’empreinte, dix graines par groupe, 19 980 000 décisions simulées et aucune survente déclarée. À 100 000 demandes, face à MAX_AVAILABLE sur 60 paires, 4 victoires, 49 égalités et 7 défaites pour le nombre de demandes satisfaites. La valeur défendable est l’explication de l’arbitrage.

### Digital Twin et Advisor

[Contrôle Chrome et SQL](preuves-soutenance/digital_twin_chrome.json) · [réseau](preuves-soutenance/digital-twin/reseau.png) · [crise](preuves-soutenance/digital-twin/crise.png) · [solutions](preuves-soutenance/digital-twin/solutions.png)

Dans Logistics Intelligence local, lecture et pause du réseau 2D, fermeture de Lyon J3–J5 puis réouverture, livraisons et comparaison à demande identique. Pour la graine 42, normal 150/150. En crise SMARTSTOCK sert 266/330, MAX_AVAILABLE 264 et FIRST_FIT 262. MAX_AVAILABLE enregistre moins de ruptures, 10 contre 12. Avec 90 unités de plus, la première correction atteint 286/330, soit 86,67 % et 20 demandes supplémentaires. Les deux autres écarts sont −2 et −4. Aucun gain financier déduit.

Les 20 lignes de stock sont inchangées avant et après. Réservations, commandes, paiements et trois Outbox restent vides dans cette session isolée. La séquence est partagée entre stratégies et vérifiée par graine. Les 27 lignes du [benchmark](../artifacts/validation/digital_twin_results.json) concordent avec le CSV. Médianes du traitement groupé JVM de 116,70, 188,43 et 384,75 ms pour 20, 300 et 6 000 demandes. À 300 demandes, graine 44, FIRST_FIT sert 279 contre 278 pour chacune des autres stratégies. Le jumeau réutilise le moteur Java d’Inventory via `scripts/digital_twin/Twin.java`.

Le [client existant](../scripts/digital_twin/advisor.py) valide avec Pydantic le [schéma fermé](../scripts/digital_twin/advice.json), 1 à 3 propositions, au plus 5 livraisons par proposition. Il vérifie budget, jour, produit, site actif, doublons et capacité effectivement reçue. Le moteur rejoue chaque option sur la même séquence avant affichage et calcule les gains. Les réponses simulées, erreurs, délais et actions invalides sont couverts par [les tests](../scripts/digital_twin/test_twin.py). Aucun fournisseur autorisé configuré ou joignable sur les deux ports locaux examinés. Chrome a affiché le mode déterministe `rules`. [Procédure pour un vrai modèle](demo-soutenance.md#fournisseur-local-facultatif).
