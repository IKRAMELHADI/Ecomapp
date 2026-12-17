# Recette d’intégration du lot Ameni 3245b19

La référence métier est le commit `3245b19` de `feature/olist-etl`.
La fusion conserve le README de l’application et les liens vers sa documentation,
ainsi que les exclusions des secrets et données locales des deux branches.

## Orders et PostgreSQL

`GET /v1/orders` accepte `cursor`, `limit`, `status` et `customer_id`.
Il renvoie `items`, `next_cursor` et `has_more`. L’interface conserve une pile
de curseurs pour revenir aux pages précédentes. Les identifiants de réservation
et de paiement relèvent de la lecture de détail. Le correctif d’intégration
répartit GET et POST sur la même URL, emprunte une connexion PostgreSQL au pool,
sélectionne l’étape de la Saga et publie le schéma des éléments de la page.

Le [Compose métier](../../docker-compose.integration.yml) utilise l’image
PostgreSQL construite à partir du schéma canonique, avec les secrets montés
au démarrage. L’image embarque les scripts SQL et le script d’initialisation
des mots de passe. Un montage de tout le répertoire d’initialisation
masquerait les permissions du script copiées dans l’image.
Le partitionnement est réservé à l’initialisation d’une base vide.
Voir [l’environnement métier](../integration-environment.md) pour les ports
et les secrets attendus.

## Périmètres et preuves

- Les [preuves HTTP](evidence.json) et [navigateur](browser-evidence.json)
  documentent le prototype antérieur. En particulier, les preuves Kafka et
  KPI reposent sur son outbox de test.
- La validation produit/prix dans Orders, l’outbox Kafka expérimentale et
  les endpoints expérimentaux de santé et de métriques métier ont été
  sauvegardés dans le stash local `e534e87`. Les travaux publiés d’Ameni
  servent de base aux prochaines adaptations.
- Pour Inventory, le filtre `product_id` reste obligatoire dans le contrat
  publié. L’implémentation actuelle autorise une lecture sans filtre et le
  test historique attend 400. La pagination et ce contrat restent à confirmer
  par Ameni. Les appels du frontend et la lecture de stock par le Gateway
  fournissent tous deux l’identifiant.
- Le [catalogue commun](catalogue-commun.md), les conventions JWT/Data et le
  profil Compose complet avec supervision restent à valider en équipe.

## Résultat de la recette isolée

Un projet Docker jetable a démarré les quatre services du Compose métier
avec des secrets générés pour l’essai. Un fichier Compose temporaire a
ajouté MongoDB, Catalog, Gateway et le frontend sans exposer de port hôte.
Le test HTTP via NGINX a servi React, créé le produit 1022 par GraphQL,
passé deux commandes payées et confirmées, suivi le curseur entre deux
pages Orders et vérifié que le stock disponible est passé de 8 à 6.
Le test ne mesure pas un KPI et ne couvre pas la validation métier du prix
dans Orders. Les conteneurs et volumes créés pour cet essai ont été nettoyés.

La suite Inventory a un échec connu sur la lecture sans filtre. La branche
reste en attente de confirmation d’Ameni avant publication.
