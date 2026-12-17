# Recette technique AquaSave du 17 décembre 2026

Voir le [bilan de préparation à la soutenance](preparation-soutenance.md)
pour les contrôles Olist, Spark et Kafka effectués ensuite.

La version de référence `integration/aquasave` reste à `4745184`.
La branche `feature/technical-finalization` contient ce commit et le
snapshot frontend `a4bf98d`, y compris les 24 illustrations WebP.
Les 36 fichiers du chantier storefront ont été comparés à ce snapshot.
`b502a51` ajoute les comptes clients et les contrôles de propriété,
`e9a0d20` affiche les recommandations dans les fiches et `6732c95`
consigne les premiers contrôles de recette.

## Démarrage du jury

Depuis le worktree technique, avec Docker Desktop démarré et le volume
de recette présent :

```bash
bash scripts/start-aquasave-jury.sh /chemin/prive/aquasave.env
```

Ouvrir [AquaSave](http://127.0.0.1:5188). Le script réutilise le projet
`aquasave-verify-final`, vérifie les secrets PostgreSQL et la présence de la
migration client, démarre les services existants puis lance la supervision.
Le fichier d’environnement et les secrets restent hors du dépôt. Le modèle
Qwen local utilise un processus llama.cpp sur le Mac. Si ce processus doit
être relancé, utiliser le port 8089 de la recette avec le [guide du modèle](../shopping-assistant.md). L’interface
affiche Recherche classique lorsque le modèle est indisponible.

## Résultats sur la recette persistante

| Domaine | Résultat observé |
| --- | --- |
| PostgreSQL | Sauvegarde physique à froid restaurée dans un PostgreSQL 16 sans réseau. Les deux commandes historiques et leurs 2 990 centimes de paiements réussis ont été vérifiés avant et après le renouvellement autorisé des quatre mots de passe. Migration additive des comptes clients appliquée sur le volume d’origine. |
| Boutique | 24 produits actifs, six catégories et 24 WebP distincts. GraphQL via la Gateway et affichage Chrome dans les deux thèmes vérifiés. Les WebP sont inclus dans l’image du frontend. |
| Comptes clients | Chrome a vérifié l’inscription 201, la connexion et le profil 200, la déconnexion et l’historique après reconnexion. Un second compte a reçu 404 sur la commande du premier, et l’inscription avec un rôle injecté a reçu 422. Accès anonyme à une commande refusé avec 401. |
| Achat et stock | La commande 35 du produit 1022 a été payée pour 2 990 centimes, avec paiement PostgreSQL `succeeded`. Le stock est passé de 7 à 6 disponibles, sans réservation résiduelle. Les entrées Outbox `order_created` et `order_confirmed` ont été marquées publiées. |
| Spark, Delta et Dashboard | La confirmation de la commande 35 correspond à la minute du 17 décembre à 06:43 UTC dans Delta version 6, avec une commande et 2 990 centimes. Kafka contient une seule confirmation pour la commande 35. Le total de la journée, 18 commandes et 137 920 centimes, inclut 17 confirmations antérieures dans la fenêtre de 06:26 UTC avec des identifiants absents de l’historique PostgreSQL. Ces événements sont conservés. Le 16 décembre UTC affiche toujours une vente de 2 990 centimes issue de la [recette avec refus et rejeu](preuves-recette-1022.md). |
| Recommandations et Feature Store AquaSave | Le pipeline AquaSave a produit 24 fiches et 96 liens de similarité, sans référence inactive, étrangère ou dupliquée. API publique 200 et quatre recommandations associées à la fiche 1022 dans Chrome. |
| Qwen et Recherche classique | Vérifiés via la Gateway et Chrome sur les références et prix du catalogue réel. Qwen 2.5 1,5B sur le Mac, sans clé API dans le navigateur. |
| Observabilité | Prometheus a quatre cibles actives, Catalog, Gateway, Dashboard et Spark. Compteurs, latence et erreurs GraphQL observés. Résumé Gateway 200. Tableau Grafana AquaSave chargé et règles Prometheus vérifiées avec promtool. Jaeger contient la trace `b0c16dba03047cc167b530866bc6dd34` avec quatre spans répartis entre Gateway et Catalog. |
| ETL Olist | Fichiers source absents des emplacements autorisés inspectés. L’ETL Olist reste à exécuter. |
| Suites Spark | La tentative supplémentaire isolée a rencontré une saturation mémoire de la VM Docker. Le journal contient des échecs sans bilan final complet. Les checkpoints et données Delta de recette sont conservés. |

Supervision locale sur [Prometheus](http://127.0.0.1:9090),
[Grafana](http://127.0.0.1:3000) et [Jaeger](http://127.0.0.1:16686).

Les dernières vérifications du worktree ont donné 48 tests Python réussis
sur 60, avec 12 ignorés, et 11 tests React réussis. Le build Vite et le
démarrage Docker du frontend sont passés. Les suites terminées pendant
la préparation technique couvrent également Orders, Inventory, Payments,
OpenAPI, Dashboard et 92 tests Data ciblés.

Avant publication, récupérer les sources Olist auprès de l’équipe, rejouer
les suites Spark en laissant suffisamment de mémoire à Docker et examiner
le contenu des fenêtres de KPI de la recette avant la démonstration.
Le détail du contrôle de propriété est dans le [guide du parcours client](parcours-client.md).
