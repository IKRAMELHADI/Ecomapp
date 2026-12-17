# Recette intégrée du produit 1022

Recette du 16 décembre 2026 dans le projet neuf `aquasave-verify-final`,
avec volumes MongoDB, PostgreSQL, Kafka et MinIO propres au projet.

| Contrôle | Constat |
| --- | --- |
| Catalogue public | HTTP 200 via Nginx et la Gateway, 24 produits actifs, produit 1022 à 2 990 cEUR |
| Achat | Commande 1, paiement 1, état `paid`, étape `confirmed`, 2 990 cEUR |
| Paiement refusé | Commande 2, paiement 2, état `payment_failed`, étape `released`, 20 930 cEUR |
| Rejeu | HTTP 200, même commande 1, même paiement 1, même réservation |
| Stock final | 7 physiques, 7 disponibles, 0 réservé |
| Outbox | 2 créations, 1 confirmation, 1 échec Orders ; 1 succès et 1 refus Payments ; 2 réservations, 1 confirmation et 1 libération Inventory. Lignes marquées publiées. |
| Kafka | Confirmation EUR de 2 990 centimes pour la commande 1 le 2026-12-16 à 21:26:40 UTC. Le topic contenait des rediffusions du même événement. |
| JWT | Stock anonyme 401, customer 403, dashboard en lecture 200 et en mutation 403, analyst en création Orders 403 |
| Assistant | Recherche classique HTTP 200 avec deux produits du catalogue. Modèle local non activé pour ce projet. |

Le premier achat s’est terminé après le délai initial de la Gateway. Le
rejeu avec la même clé a retrouvé la commande confirmée. Le délai
amont est configurable pour la recette. Ce constat est distinct d’une
seconde vente.

Les premières lectures du Dashboard ont précédé le traitement Kafka.
Après limitation du parallélisme local et redémarrage ciblé du
consommateur, Spark a lu sept enregistrements à l’offset total 7,
sans retard ni rejet. Le lot 0 a pris 41,389 secondes. Le Dashboard a
ensuite répondu HTTP 200 avec **une commande et 2 990 centimes EUR**
pour le 16 décembre UTC. La source Delta
`consumption/orders_per_minute` était à la version 2. Les deux copies
de la confirmation Kafka n’ont produit qu’une vente.

À vérifier avant publication : propriété des commandes customer,
recommandations calculées sur le catalogue canonique, ETL Olist avec
les fichiers source de l’équipe, et nouvelle exécution des tests Data
de performance dans un environnement sans charge concurrente.
