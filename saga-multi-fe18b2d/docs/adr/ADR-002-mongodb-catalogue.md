# ADR-002 : MongoDB pour le catalogue produits

- Statut : proposée, à valider en équipe (périmètre d'Ikram)
- Date : 17 décembre 2026 · Volet : 1, Stockage (compétence C1.2)

## Contexte

Les fiches n'ont pas les mêmes caractéristiques : un mousseur a un débit et un raccord (`flow_rate_l_min`, `connection`), un récupérateur une capacité et une matière (`capacity_l`, `material`), un capteur une mesure et une alimentation. Le catalogue est surtout lu (boutique, fiches, assistant), rarement écrit par le `catalog_manager`, et doit offrir une recherche plein texte et un filtre par catégorie, pour quelques milliers de produits au plus.

## Options

| Option | Forces | Faiblesses |
|---|---|---|
| **MongoDB** | un document par produit avec ses attributs, sans migration ; index texte et composés ; une fiche en un accès | pas de clé étrangère avec PostgreSQL ; transactions seulement en réplica |
| PostgreSQL + `JSONB` | une seule technologie | attributs variables moins naturels à indexer et à exposer |
| PostgreSQL en colonnes ou EAV | schéma strict | lourd à faire évoluer et à requêter |

## Décision

**MongoDB 8**, base du seul service Catalogue, exposée en **GraphQL** (`contracts/graphql/catalog.graphql`) avec les `attributes` de chaque produit et des filtres par catégorie, statut et texte.

- `product_id` fourni par l'application, index unique ; index `(category, active, product_id)` et index texte sur `name` et `description`.
- `status` : `active` ou `inactive`. Un produit déjà commandé est archivé, jamais supprimé : le Catalogue lit `orders.events` pour le savoir.
- Lien avec PostgreSQL par `product_id`, vérifié par le code et les événements : `product_created` crée la ligne de stock à zéro, `product_deleted` la retire si elle est vide ; Commandes demande le prix au Catalogue.
- Sauvegarde `mongodump`, restauration vérifiée document par document (`docs/catalog-backup.md`).

**CAP et BASE** : en réplica, MongoDB privilégie la cohérence (écritures sur le primaire). Entre catalogue et stock, cohérence à terme : la ligne de stock apparaît quelques secondes après le produit.

## Conséquences

- Apports : nouvelle famille sans migration ; recherche et filtres servis par des index.
- Coûts et risques : aucune contrainte entre catalogue et stock ; un `product_id` peut exister d'un seul côté le temps de l'événement.
- Écart assumé : pas de réplica en démo, donc ni transaction ni Outbox. Le producteur réessaie 5 minutes ; au-delà, l'événement est perdu (journalisé `catalog_event_lost`) et la ligne de stock se crée à la main.
- Plan B : replica set avec Outbox comme Orders, ou change streams pour publier les événements.
