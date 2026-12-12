# AquaSave — Bilan de soutenance d’Ikram

| Démonstration | Ce qui est opérationnel | Preuve |
| --- | --- | --- |
| Catalogue | GraphQL sur MongoDB, recherche texte, filtres, fiches, création, modification et archivage | [Contrat GraphQL](../contracts/graphql/catalog.graphql) et [tests Catalog](../tests/test_catalog.py) |
| Sécurité | JWT de 15 minutes, vérification à la Gateway et dans Catalog, quotas et routes REST déclarées | [Matrice des rôles et commandes](gateway.md), [tests 401, 403 et 429](../tests/test_gateway.py) |
| Observabilité | Prometheus, Grafana, OpenTelemetry, Jaeger et page React. Arrêt et retour de Catalog mesurés | [Relevé de panne et trace](../observability/evidence.json), [capture panne](../observability/evidence/catalog-indisponible.png), [capture reprise](../observability/evidence/catalog-retabli.png) |
| Assistant d’achat | Qwen2.5 interprète la question avec un schéma strict. Le catalogue fournit les fiches et le mode classique prend le relais à l’arrêt du modèle. | [Guide et mesures](shopping-assistant.md), [mode IA](shopping-model-evidence.json) et [repli classique](shopping-classic-evidence.json) |
| Sauvegarde | Dump de la collection et restauration dans un MongoDB isolé, comparaison des documents et des index | [Procédure](catalog-backup.md) et [preuve JSON](catalog-restore-evidence.json) |
| Recommandations | Composant React, contrôle du statut actif par Catalog, repli vers le filtre actif | [Contrat proposé](recommendations.md) et [tests de l’adaptateur](../frontend/test/recommendations.test.js) |

Pour la présentation, ouvrir Catalog et montrer deux produits aux attributs différents.
Se connecter avec le rôle `catalog_manager`, créer ou modifier un produit puis
l’archiver. Montrer les tests des contrôles d’accès, ensuite la preuve d’arrêt et de
reprise. Présenter enfin le relevé de restauration, puis le bloc de recommandations
dans son état réel selon que l’API est connectée.

## Dépendances d’intégration

- **Ameni** — valider le routage et les rôles contre les vrais services, aligner les
  contrats OpenAPI, puis brancher Orders et Logistics. La création du stock et les
  références de commande doivent guider toute décision de suppression physique.
- **Idriss et Ameni** — convenir du contrat et de l’accès à l’API de recommandations,
  fournir le classement réel puis tester le parcours de bout en bout avec React.
- **Idriss** — connecter Overview après disponibilité des indicateurs, convenir avec
  Ikram des droits par zone du Lakehouse et des signaux à superviser. Les preuves
  d’accès autorisé et refusé attendent cet environnement.
- **Équipe** — renouveler les mots de passe PostgreSQL et MongoDB précédemment
  utilisés dans le fichier d’exemple suivi par Git. Le remplacement de l’exemple
  laisse les identifiants des services en fonctionnement en place.
