# ADR-002 : MongoDB pour le catalogue produits

- Statut : proposée, à valider en équipe (périmètre d'Ikram)
- Date : 17 décembre 2026
- Volet : 1, Stockage (compétence C1.2)

## Contexte

Les fiches AquaSave n'ont pas toutes les mêmes caractéristiques : un mousseur a un débit et un type de raccord (`flow_rate_l_min`, `connection`), un récupérateur d'eau une capacité et une matière (`capacity_l`, `material`), un capteur une mesure et une alimentation (`measurement`, `requires_batteries`). Le catalogue est surtout lu (boutique, fiches, assistant de recherche), écrit rarement par le `catalog_manager`, et doit permettre une recherche plein texte sur le nom et la description et un filtre par catégorie. Il compte quelques dizaines de produits en démo, quelques milliers dans un vrai site.

## Options

| Option | Forces | Faiblesses |
|---|---|---|
| **MongoDB** | document par produit avec ses propres attributs, sans migration à chaque nouvelle famille ; index texte et index composés ; lecture d'une fiche en un accès | pas de clé étrangère ni de jointure avec PostgreSQL ; transactions seulement en réplica |
| PostgreSQL + `JSONB` | une seule technologie, contraintes possibles | attributs variables moins naturels à indexer et à exposer ; recherche plein texte à configurer à part |
| PostgreSQL en colonnes ou EAV | schéma strict | une colonne par attribut ou un modèle entité-attribut-valeur, lourds à faire évoluer et à requêter |

## Décision

**MongoDB 8**, base du service Catalogue seul, exposée par l'API **GraphQL** (`contracts/graphql/catalog.graphql`), qui rend les `attributes` de chaque produit et filtre par catégorie, statut et texte.

- `product_id` est fourni par l'application et protégé par un index unique ; index composés `(category, active, product_id)` et index texte en français sur `name` et `description`.
- Champ `status` : `active` ou `inactive`. Un produit déjà commandé est archivé, jamais supprimé : le Catalogue lit `orders.events` pour marquer les produits commandés, et la suppression ne s'applique qu'aux produits non marqués, dans la même requête.
- Le lien avec PostgreSQL passe par `product_id`, vérifié par le code et par les événements : `product_created` dans `catalog.events` crée la ligne de stock à zéro chez Stock, `product_deleted` la retire si elle est vide. Commandes demande le prix au Catalogue au moment de la commande.
- Sauvegarde de la collection par `mongodump`, restauration vérifiée document par document sur un conteneur isolé (`docs/catalog-backup.md`).

Au sens CAP, un MongoDB en réplica privilégie la cohérence (écritures sur le primaire, lecture majoritaire possible). Entre le catalogue et le stock, la cohérence est à terme (BASE) : la ligne de stock apparaît quelques secondes après la création du produit.

## Conséquences

- Apports : nouvelle famille de produits sans migration ; fiches lues en un accès ; recherche texte et filtres servis par des index.
- Coûts et risques : aucune contrainte entre catalogue et stock côté base ; un `product_id` peut exister dans un seul des deux le temps que l'événement soit traité.
- Écart assumé : MongoDB tourne sans réplica en démo, donc sans transaction ; les événements partent juste après l'écriture, sans Outbox. Le producteur réessaie 5 minutes si Kafka ne répond pas ; au-delà, ou si le Catalogue s'arrête entre-temps, l'événement est perdu (journalisé `catalog_event_lost`) et la ligne de stock doit être créée à la main.
- Plan B : passer MongoDB en replica set pour avoir les transactions et une Outbox comme Orders, ou lire le journal des changements (change streams) pour publier les événements.
