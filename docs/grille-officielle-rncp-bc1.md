# ANNEXE — GRILLE OFFICIELLE RNCP40875

**Bloc 1 — Épreuve certifiante EC1**

Construire, superviser et développer une architecture de stockage et de traitement de données.

Mode : collectif.

Objectif : concevoir et démontrer les principales caractéristiques d'une solution complète d'architecture de données.

## Barème officiel applicable à chaque critère

- Non démontré : 0 point.
- Niveau débutant : 2 points.
- Niveau intermédiaire : 3 points.
- Niveau professionnel : 5 points.

Total : 29 critères, soit 145 points maximum.

## C1.1 — Concevoir et développer une base de données relationnelle universellement accessible en réponse aux besoins d’un client/d’une gouvernance

1. Le modèle relationnel répond précisément au besoin exprimé par le client/la gouvernance.
2. Les technologies et langages de requêtes mobilisés, en collaboration avec l’architecte de données, sont appropriés au projet.
3. La base respecte les principes de normalisation et garantit l'intégrité des données.
4. Des tests de charge sont réalisés confirmant l’intégrité et la performance de la base de données.

## C1.2 — Concevoir et développer une base de données non-relationnelle universellement accessible permettant la mise à disposition des données semi-structurées et non structurées

5. Le choix des technologies NoSQL est justifié en fonction des types de données et des besoins analytiques.
6. La base de données permet une gestion efficace des données semi-structurées et non structurées.

## C1.3 — Concevoir et construire un lac de données (Data Lake) universellement accessible tenant compte des contraintes et des règlements de sécurité et de protection des données en vigueur

7. L’architecture choisie répond aux exigences d’intégration des données multivariées.
8. Les indicateurs de performance (latence, capacité, vitesse) sont définis et suivis.
9. Les solutions respectent les contraintes de sécurité et de protection des données en concertation avec la gouvernance des données de l’organisation.

## C1.4 — Architecturer des infrastructures scalables et résilientes

10. Les systèmes de haute disponibilité choisis garantissent la continuité des opérations et sont concertés avec l’architecte d’infrastructures de l’organisation.
11. L’architecture répond aux besoins de scalabilité pour accompagner la croissance.
12. Les contraintes de résilience face aux pannes sont prises en compte et testées.

## C2.1 — Créer une API en utilisant les technologies permettant de rendre accessibles les données et facilitant la communication entre divers services informatiques

13. Les technologies utilisées pour créer l’API sont appropriées.
14. L’architecture déployée rend accessible les données.
15. Le niveau de complexité de l’API est adapté aux données à traiter.
16. Les mécanismes d’authentification sont déployés.
17. Les autorisations et les quotas imposés aux utilisateurs de l’API sont faciles à comprendre et à intégrer.

## C2.2 — Implémenter un système distribué en utilisant des technologies de streaming

18. Une veille technologique permet d’identifier et mobiliser les solutions de streaming adaptées.
19. La solution proposée permet de traiter (en micro batch) et d’analyser l’ensemble de données collectées sur une période donnée (en secondes ou millisecondes).
20. La solution proposée permet de traiter (en temps réel) et d’analyser l’ensemble des données au fur et à mesure de leur disponibilité.
21. L'implémentation est réalisée conformément avec les équipes métiers et techniques.

## C2.3 — Transformer les données provenant de différentes sources

22. Les outils d’intégration mobilisés permettent de transformer et formater les données conformément aux besoins métiers.
23. L’intégration des données provenant de sources variées est réalisée de manière fluide et cohérente.
24. Les données transformées sont structurées de manière à faciliter leur exploitation pour des analyses multidimensionnelles et à grande échelle.

## C2.4 — Optimiser la performance des pipelines

25. Les techniques d’intégration et de mise en scène permettent d’atteindre les objectifs de performance.
26. Les pipelines développés permettent d’intégrer des sources de données provenant de différentes sources.
27. Les pipelines développés permettent un accès rapide aux données.
28. Les indicateurs mis en place permettent de mesurer la performance de transfert de données.
29. La qualité des données traitées garantit des analyses exploitables.

## Consignes complémentaires

Enregistrer cette grille dans `docs/grille-officielle-rncp-bc1.md` afin qu'elle puisse servir de référence pour les prochaines validations.

Pour chacun des 29 critères :

- Rechercher les preuves concrètes dans le code, les tests, les rapports et les benchmarks.
- Justifier le niveau estimé.
- Identifier les preuves manquantes.
- Proposer une correction concrète et réalisable avant la soutenance.
- Déterminer comment démontrer la compétence devant le jury.

Accorder une attention particulière au périmètre d'Ameni : PostgreSQL, Inventory, Orders, Payments, Saga, Transactional Outbox, résilience, sécurité, contrats API, Olist, benchmarks, SmartStock et Digital Twin.

Évaluer séparément les innovations et les compétences obligatoires. Ne pas inventer de barème pour les bonus.

L'objectif est de viser le niveau professionnel pour chaque critère lorsque les preuves le permettent.