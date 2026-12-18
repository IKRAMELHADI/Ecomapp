# ADR-001 : PostgreSQL pour les commandes, le stock, les paiements et les comptes

- Statut : acceptée par l'équipe le 18 décembre 2026
- Date : 17 décembre 2026 · Volet : 1, Stockage (compétence C1.1)

## Contexte

Une commande touche le stock, le paiement et la commande elle-même. Une erreur se voit tout de suite : un produit vendu deux fois, un client débité sans commande. Il faut des écritures exactes, des contraintes posées par la base (quantités et montants positifs, clés étrangères), des transactions et des verrous quand deux clients commandent le même produit. Le volume reste modeste (240 000 commandes dans le test de performance), mais l'historique grossit sans fin. Auth a les mêmes besoins pour les comptes.

## Options

| Option | Forces | Faiblesses |
|---|---|---|
| **PostgreSQL** | ACID, `CHECK`, clés étrangères, `FOR UPDATE`, partitionnement natif, un schéma et un rôle par service | montée en charge d'abord verticale |
| MongoDB | schéma souple, réplication intégrée | transactions multi-documents lourdes ; « pas de stock négatif » serait dans le code seul |
| Cassandra | écritures massives, haute disponibilité | cohérence à terme, pas de transaction : réservation exacte impossible |

## Décision

**PostgreSQL 16**, un serveur pour la démo (`Dockerfile.postgres`, `database/postgres/`), avec **un schéma et un rôle SQL par service** : `orders`, `inventory`, `payments`, `auth`. Un service ne lit jamais les tables d'un autre : il appelle son API.

- `CHECK` sur quantités, montants en centimes et statuts ; clés étrangères dans chaque schéma.
- Une commande s'écrit en une transaction, ses événements par une Outbox dans la même transaction.
- La réservation verrouille la ligne de stock (`FOR UPDATE`) : pas de survente (test de concurrence d'Orders).
- `orders.orders` partitionnée par mois ; index `(customer_id, created_at)` : de 0,57 ms en parcours séquentiel à 0,03 ms par index sur 240 000 commandes (`docs/preuves/validation/postgres_performance.json`).
- Sauvegarde `pg_dump`, restauration vérifiée sur une instance vide (`docs/postgresql-backup-restore.md`).
- Historique Olist dans un schéma `olist` à part, chargé depuis staging par le rôle `olist_loader` (lecture et ajout seulement) : 451 464 lignes, identifiants source, dates et BRL gardés.

**CAP et BASE** : cohérence d'abord ; avec des réplicas, les écritures resteraient sur le primaire. Entre services, cohérence à terme : la Saga d'Orders rend le stock si le paiement échoue.

## Conséquences

- Apports : ni survente ni double paiement par construction ; règles vérifiées par la base ; schémas prêts à partir sur des serveurs distincts.
- Coûts et risques : un serveur unique, point de panne commun ; un service arrêté bloque la Saga (circuit breaker côté Orders).
- Écart assumé : une base par service dans l'énoncé, un serveur isolé par schéma et par rôle ici, pour tenir dans la mémoire d'un poste.
- Plan B : vertical d'abord, puis réplicas de lecture pour les tableaux ; une base par service sans changer le code (connexions dans `.env`).
