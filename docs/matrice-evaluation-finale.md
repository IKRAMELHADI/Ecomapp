# Évaluation préparatoire RNCP40875 BC1 EC1 · 16 décembre 2026

[Grille transmise](grille-officielle-rncp-bc1.md) · [Démonstrations numérotées](demo-soutenance.md) · [Recette](recette-collective-finale.md)

L’épreuve est collective. La seconde colonne de notes applique le même barème aux seules preuves qu’Ameni peut défendre par son travail direct, y compris ses tests d’intégration. Elle ne s’ajoute pas au collectif et ne constitue pas une note individuelle officielle. Un zéro signale une preuve personnelle absente. La responsabilité désigne le pilote de la preuve ou du correctif. Les innovations sont évaluées à part dans [l’audit](audit-final-rncp.md), sans points supplémentaires.

| Compétence | Équipe | Ameni seule | Maximum |
|---|---:|---:|---:|
| C1.1 | 18 | 18 | 20 |
| C1.2 | 6 | 2 | 10 |
| C1.3 | 11 | 4 | 15 |
| C1.4 | 10 | 8 | 15 |
| C2.1 | 19 | 18 | 25 |
| C2.2 | 16 | 10 | 20 |
| C2.3 | 11 | 10 | 15 |
| C2.4 | 21 | 19 | 25 |
| **Total** | **112** | **89** | **145** |

Les chemins partent de la racine. `P/` désigne `docs/preuves-soutenance/`, `B/` désigne `artifacts/validation/`. Remplacer `I/` par `b738d33:` et `D/` par `4787a90:` dans `git show`. Exemple de lecture avec `git show 4787a90:data/stream_orders.py`. Les preuves distantes non rejouées sont des pièces documentaires. P0 concerne le discours ou l’intégration avant jury, P1 les preuves à renforcer et P2 les compléments utiles.

## C1.1

### 1. Le modèle relationnel répond précisément au besoin exprimé par le client/la gouvernance.

**Collectif 3/5 · intermédiaire** — Ameni 3/5 · intermédiaire. Responsable principal — Ameni.

Clients, lignes, paiements et réservations répondent au checkout. L’historique reste séparé.

- Preuves — `database/postgres/00_schema_snapshot.sql`, `database/postgres/14_olist.sql`
- Démonstration — 1 • suivre une clé de commande
- P1 Faire signer le lien besoin → règle → table, notamment customer.

### 2. Les technologies et langages de requêtes mobilisés, en collaboration avec l’architecte de données, sont appropriés au projet.

**Collectif 5/5 · professionnel** — Ameni 5/5 · professionnel. Responsable principal — Ameni.

PostgreSQL combine transactions, contrôle concurrent et partitionnement temporel mesuré.

- Preuves — `database/postgres/05_partitioning.sql`, `B/postgres_performance.json`
- Démonstration — 7 • comparer les deux plans
- P2 Justifier aussi le coût de maintenance.

### 3. La base respecte les principes de normalisation et garantit l'intégrité des données.

**Collectif 5/5 · professionnel** — Ameni 5/5 · professionnel. Responsable principal — Ameni.

Entités séparées, FK et unicité complétées par les tests de rejeu et de survente.

- Preuves — `database/postgres/00_schema_snapshot.sql`, `services/orders/tests/test_orders.py`
- Démonstration — 1 • afficher les contraintes puis le test parallel_orders
- P2 Expliciter les instantanés de prix.

### 4. Des tests de charge sont réalisés confirmant l’intégrité et la performance de la base de données.

**Collectif 5/5 · professionnel** — Ameni 5/5 · professionnel. Responsable principal — Ameni.

Neuf charges sans transaction échouée, cardinalités réconciliées. La saturation est visible.

- Preuves — `B/postgres_load.json`, `P/coherence.py`
- Démonstration — 7 • comparer 25 et 50 clients
- P2 Refaire sur disque durable avant extrapolation.

## C1.2

### 5. Le choix des technologies NoSQL est justifié en fonction des types de données et des besoins analytiques.

**Collectif 3/5 · intermédiaire** — Ameni 0/5 · non démontré. Responsable principal — Ikram.

Les attributs variables du catalogue justifient MongoDB. Le choix analytique reste peu comparé. Aucune décision NoSQL attribuée à Ameni.

- Preuves — `I/docs/ikram-soutenance.md`, `I/services/catalog/storage.py`
- Démonstration — Ouvrir #catalog et le document Test
- P1 Comparer un accès imbriqué avec JSONB.

### 6. La base de données permet une gestion efficace des données semi-structurées et non structurées.

**Collectif 3/5 · intermédiaire** — Ameni 2/5 · débutant. Responsable principal — Ikram.

Catalogue Mongo effectivement lu par Orders et Chrome. Ameni démontre la consommation. Les contenus non structurés restent peu éprouvés.

- Preuves — `I/services/catalog/schema.py`, `P/catalog.png`, `P/collective.py`
- Démonstration — 2 • montrer le rejet du mauvais prix
- P1 Montrer un plan Mongo et un cas de média.

## C1.3

### 7. L’architecture choisie répond aux exigences d’intégration des données multivariées.

**Collectif 5/5 · professionnel** — Ameni 2/5 · débutant. Responsable principal — Idriss.

Le lac sépare brut, préparation et agrégats pour flux et Olist. Ameni fournit les événements vérifiés.

- Preuves — `D/docs/adr/ADR-003-lakehouse-minio-delta.md`, `D/data/curate_olist.py`, `P/pipeline.json`
- Démonstration — 4 • pointer les offsets et les zones
- P2 Montrer aussi une partition historique.

### 8. Les indicateurs de performance (latence, capacité, vitesse) sont définis et suivis.

**Collectif 3/5 · intermédiaire** — Ameni 2/5 · débutant. Responsable principal — Idriss.

Indicateurs de lag et capacité estimée. Le contrôle individuel porte sur la convergence, sans série de capacité réelle.

- Preuves — `D/data/exporter.py`, `D/data/validation/metriques/validate.py`, `P/collectif.txt`
- Démonstration — 4 • suivre brut puis staging
- P1 Présenter une courbe d’occupation sur la durée.

### 9. Les solutions respectent les contraintes de sécurité et de protection des données en concertation avec la gouvernance des données de l’organisation.

**Collectif 3/5 · intermédiaire** — Ameni 0/5 · non démontré. Responsable principal — Idriss.

Tests de droits par zone et pseudonymisation. Les droits SQL d’Ameni ne prouvent pas la gouvernance du lac.

- Preuves — `D/data/validation/lake-acces/validate.py`, `D/docs/adr/ADR-003-lakehouse-minio-delta.md`
- Démonstration — Montrer le refus interzone et la rétention de l’ADR
- P1 Faire approuver la matrice d’accès et la purge.

## C1.4

### 10. Les systèmes de haute disponibilité choisis garantissent la continuité des opérations et sont concertés avec l’architecte d’infrastructures de l’organisation.

**Collectif 2/5 · débutant** — Ameni 0/5 · non démontré. Responsable principal — Collectif.

Expérience Kafka répliquée séparée. Aucun basculement PostgreSQL démontré. La reprise locale d’Ameni ne garantit pas la continuité.

- Preuves — `D/data/validation/kafka-replication/validate.py`, `P/collectif.txt`
- Démonstration — 6 • montrer la fenêtre indisponible
- P0 Retirer toute promesse HA. Documenter RTO/RPO et bascule à tester.

### 11. L’architecture répond aux besoins de scalabilité pour accompagner la croissance.

**Collectif 3/5 · intermédiaire** — Ameni 3/5 · intermédiaire. Responsable principal — Collectif.

Partitionnement, charge SQL et partitions Kafka. Ameni mesure le premier volet, sans essai horizontal complet.

- Preuves — `B/postgres_load.json`, `P/collective.py`, `D/data/validation/lag/validate.py`
- Démonstration — 7 • montrer le plafond des débits
- P1 Chiffrer quand ajouter une partition ou un worker.

### 12. Les contraintes de résilience face aux pannes sont prises en compte et testées.

**Collectif 5/5 · professionnel** — Ameni 5/5 · professionnel. Responsable principal — Ameni.

Panne SQL réelle, reprise Saga et republication après coupure Kafka documentée. Tests distincts.

- Preuves — `P/collectif.txt`, `docs/preuves-finales/checks.txt`, `services/orders/tests/test_orders.py`
- Démonstration — 6 • corréler les deux identifiants en attente et repris
- P2 Chronométrer la reprise applicative.

## C2.1

### 13. Les technologies utilisées pour créer l’API sont appropriées.

**Collectif 5/5 · professionnel** — Ameni 5/5 · professionnel. Responsable principal — Ameni.

Spring et FastAPI avec trois contrats contrôlés sans dérive.

- Preuves — `contracts/openapi/orders.yaml`, `scripts/export_openapi.py`, `P/tests.txt`
- Démonstration — 5 • lancer le contrôle OpenAPI
- P2 Publier les contrats avec la version déployée.

### 14. L’architecture déployée rend accessible les données.

**Collectif 3/5 · intermédiaire** — Ameni 3/5 · intermédiaire. Responsable principal — Collectif.

Les API directes et le dashboard répondent. La passerelle rejette le JWT commun.

- Preuves — `P/collectif.txt`, `I/services/gateway/app.py`
- Démonstration — 5 • comparer Gateway et accès interne
- P0 Aligner la passerelle et rejouer le même jeton.

### 15. Le niveau de complexité de l’API est adapté aux données à traiter.

**Collectif 5/5 · professionnel** — Ameni 5/5 · professionnel. Responsable principal — Ameni.

Curseur, Saga et idempotence gèrent les écritures composées et la pagination sans exposer de transaction distribuée au client.

- Preuves — `services/orders/orders/routers/order.py`, `P/collective.py`
- Démonstration — 2 • parcourir deux pages et rejouer smart
- P2 Documenter la durée de conservation des clés.

### 16. Les mécanismes d’authentification sont déployés.

**Collectif 3/5 · intermédiaire** — Ameni 3/5 · intermédiaire. Responsable principal — Collectif.

Signatures et claims testés sur les services. Le profil de boutique local ne prouve pas une connexion client fédérée.

- Preuves — `scripts/bc1/check.py`, `I/services/security.py`, `P/collectif.txt`
- Démonstration — 5 • comparer 401 et 403
- P0 Unifier émission et vérification des rôles et iat.

### 17. Les autorisations et les quotas imposés aux utilisateurs de l’API sont faciles à comprendre et à intégrer.

**Collectif 3/5 · intermédiaire** — Ameni 2/5 · débutant. Responsable principal — Collectif.

Droits et comptes techniques vérifiés par Ameni. Les quotas de passerelle sont documentés séparément. Client fermé.

- Preuves — `I/docs/gateway.md`, `database/postgres/13_bc1_roles.sql`, `P/collective.py`
- Démonstration — 5 • analyst et dashboard
- P0 Lier le sujet au client côté serveur. P1 Capturer un 429.

## C2.2

### 18. Une veille technologique permet d’identifier et mobiliser les solutions de streaming adaptées.

**Collectif 5/5 · professionnel** — Ameni 2/5 · débutant. Responsable principal — Idriss.

L’ADR compare les solutions et documente les compromis. Ameni démontre l’adaptation des producteurs, sans veille équivalente.

- Preuves — `D/docs/adr/ADR-005-kafka-spark-streaming.md`, `docs/validation-kafka.md`
- Démonstration — 4 • expliquer Kafka, replay et fenêtres
- P2 Dater la prochaine revue.

### 19. La solution proposée permet de traiter (en micro batch) et d’analyser l’ensemble de données collectées sur une période donnée (en secondes ou millisecondes).

**Collectif 5/5 · professionnel** — Ameni 3/5 · intermédiaire. Responsable principal — Idriss.

Micro-lots Spark, suivi des offsets et résultat Delta corroboré par la recette d’Ameni.

- Preuves — `D/data/stream_orders.py`, `D/data/stage_events.py`, `P/pipeline.json`
- Démonstration — 4 • montrer les douze passages
- P2 Capturer la durée de chaque lot sous charge.

### 20. La solution proposée permet de traiter (en temps réel) et d’analyser l’ensemble des données au fur et à mesure de leur disponibilité.

**Collectif 3/5 · intermédiaire** — Ameni 2/5 · débutant. Responsable principal — Idriss.

Consommateur spécifique des refus au fil de l’eau. Les autres KPI restent en micro-lots. Ameni prouve la publication.

- Preuves — `D/data/payment_failures.py`, `D/data/validation/payment-alerts/validate.py`, `P/smartstock_ui.json`
- Démonstration — Comparer l’alerte dédiée et le lot Spark
- P1 Délimiter les flux réellement continus et leur p99.

### 21. L'implémentation est réalisée conformément avec les équipes métiers et techniques.

**Collectif 3/5 · intermédiaire** — Ameni 3/5 · intermédiaire. Responsable principal — Collectif.

Les clés et charges utiles s’accordent sur les quatre topics. La validation métier commune du front reste ouverte.

- Preuves — `D/docs/data/integration/ameni.md`, `P/collective.py`
- Démonstration — 4 • opposer allocation automatique et explicite
- P1 Faire contresigner les deux exemples.

## C2.3

### 22. Les outils d’intégration mobilisés permettent de transformer et formater les données conformément aux besoins métiers.

**Collectif 5/5 · professionnel** — Ameni 5/5 · professionnel. Responsable principal — Ameni.

Chargement relationnel Olist avec rapprochement des montants et conservation des écarts. Transformations Data séparées.

- Preuves — `database/postgres/14_olist.sql`, `docs/preuves-finales/load1.json`, `D/data/stage_olist.py`
- Démonstration — 1 • lire les catégories de rapprochement
- P2 Expliquer une différence sans la corriger arbitrairement.

### 23. L’intégration des données provenant de sources variées est réalisée de manière fluide et cohérente.

**Collectif 3/5 · intermédiaire** — Ameni 3/5 · intermédiaire. Responsable principal — Collectif.

Catalogue, SQL et événements reliés sur deux commandes. Historique BRL séparé des ventes EUR.

- Preuves — `P/pipeline.json`, `docs/preuves-finales/load2.json`, `D/data/validation/olist-multisource/validate.py`
- Démonstration — 4 • distinguer référentiel et historique
- P1 Ajouter une preuve multisource avec clés absentes.

### 24. Les données transformées sont structurées de manière à faciliter leur exploitation pour des analyses multidimensionnelles et à grande échelle.

**Collectif 3/5 · intermédiaire** — Ameni 2/5 · débutant. Responsable principal — Idriss.

Structures analytiques et agrégats disponibles. Ameni documente les clés sources. Exploration à grande échelle non mesurée ici.

- Preuves — `D/data/curate_events.py`, `D/data/curate_olist.py`, `database/postgres/14_olist.sql`
- Démonstration — Montrer les axes date, site et produit puis le KPI
- P1 Chronométrer une requête multidimensionnelle.

## C2.4

### 25. Les techniques d’intégration et de mise en scène permettent d’atteindre les objectifs de performance.

**Collectif 3/5 · intermédiaire** — Ameni 3/5 · intermédiaire. Responsable principal — Collectif.

COPY accélère la préparation. Les objectifs Spark portent sur un sous-ensemble des flux.

- Preuves — `B/etl_benchmark.json`, `D/data/validation/objectifs/validate.py`
- Démonstration — 7 • comparer les trois médianes
- P1 Mesurer du CSV jusqu’aux contraintes finales.

### 26. Les pipelines développés permettent d’intégrer des sources de données provenant de différentes sources.

**Collectif 5/5 · professionnel** — Ameni 5/5 · professionnel. Responsable principal — Collectif.

Ameni démontre Olist réel et chaîne transactionnelle. Idriss ingère fichiers et événements.

- Preuves — `docs/preuves-finales/load1.json`, `P/pipeline.json`, `D/data/ingest_raw.py`
- Démonstration — 1 et 4 • rapprocher volumes source et cible séparément
- P2 Archiver la version des sources avec chaque exécution.

### 27. Les pipelines développés permettent un accès rapide aux données.

**Collectif 3/5 · intermédiaire** — Ameni 3/5 · intermédiaire. Responsable principal — Collectif.

Plans indexés et compaction documentés. Les temps SQL d’Ameni ne mesurent pas la latence complète du dashboard.

- Preuves — `B/postgres_performance.json`, `D/data/compact_lake.py`
- Démonstration — 7 • expliquer la portée de l’index
- P1 Mesurer le p95 HTTP sous concurrence.

### 28. Les indicateurs mis en place permettent de mesurer la performance de transfert de données.

**Collectif 5/5 · professionnel** — Ameni 3/5 · intermédiaire. Responsable principal — Idriss.

Lag, offsets et validation de débit côté Data. Ameni rapproche identifiants et volumes sans série temporelle de débit Kafka.

- Preuves — `D/data/exporter.py`, `D/data/validation/lag/validate.py`, `P/pipeline.json`
- Démonstration — 4 • expliquer le retard puis sa résorption
- P2 Afficher la courbe de lag pendant le rejeu.

### 29. La qualité des données traitées garantit des analyses exploitables.

**Collectif 5/5 · professionnel** — Ameni 5/5 · professionnel. Responsable principal — Collectif.

Deux passages Olist réconciliés, anomalies quantifiées et quarantaine contrôlée. La recette nominale ne contient aucun rejet.

- Preuves — `docs/preuves-finales/quality.json`, `P/coherence.json`, `D/data/quality_olist.py`, `D/data/validation/raw-staging/validate.py`
- Démonstration — 1 • détailler les écarts puis la quarantaine
- P2 Montrer la décision métier pour les 775 commandes sans ligne.
