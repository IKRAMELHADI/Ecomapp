# ADR-001 : PostgreSQL pour les commandes, le stock, les paiements et les comptes

- Statut : proposée, à valider en équipe (périmètre d'Ameni ; comptes ajoutés avec le service Auth)
- Date : 17 décembre 2026
- Volet : 1, Stockage (compétence C1.1)

## Contexte

Une commande touche trois domaines : la réservation du stock, le paiement et la commande elle-même. Une erreur se voit tout de suite : un produit vendu deux fois, un client débité sans commande. Il faut donc des écritures exactes, des contraintes posées par la base (quantités et montants positifs, clés étrangères), des transactions et des verrous sur une même ligne de stock quand deux clients commandent en même temps. Le volume reste modeste (quelques commandes par seconde en démo, 240 000 commandes dans le test de performance), mais l'historique des commandes grossit sans fin. Le service Auth a les mêmes besoins pour les comptes et les jetons de renouvellement.

## Options

| Option | Forces | Faiblesses |
|---|---|---|
| **PostgreSQL** | transactions ACID, `CHECK` et clés étrangères, verrous de ligne (`FOR UPDATE`), partitionnement natif, un schéma et un rôle par service | montée en charge d'abord verticale ; réplicas en lecture seulement |
| MongoDB | schéma souple, réplication intégrée | transactions multi-documents plus lourdes, pas de contrainte entre collections : la règle « pas de stock négatif » serait dans le code seul |
| Cassandra | écritures massives, haute disponibilité | cohérence à terme, pas de transaction : incompatible avec une réservation exacte |

## Décision

**PostgreSQL 16**, un seul serveur pour la démo (`Dockerfile.postgres`, scripts de `database/postgres/`), avec **un schéma et un rôle SQL par service** : `orders`, `inventory`, `payments`, `auth`. Chaque rôle n'a de droits que sur son schéma : un service ne lit jamais les tables d'un autre, il appelle son API.

- Contraintes en base : `CHECK` sur quantités, montants en centimes et statuts, clés étrangères dans chaque schéma.
- Une commande s'écrit en une transaction ; les événements partent par une table Outbox écrite dans la même transaction.
- La réservation verrouille la ligne de stock (`FOR UPDATE`) : deux commandes simultanées ne peuvent pas survendre (test de concurrence d'Orders).
- `orders.orders` est partitionnée par mois sur `created_at` ; index `(customer_id, created_at)` et `(status, created_at)`. Mesure : la recherche des commandes d'un client sur un mois passe d'un parcours séquentiel (0,57 ms) à un parcours d'index (0,03 ms) sur 240 000 commandes, avec élagage des partitions (`docs/preuves/validation/postgres_performance.json`).
- Sauvegarde par `pg_dump` des données, restauration sur une instance vide et vérifiée (`docs/postgresql-backup-restore.md`).

Au sens CAP, on choisit la **cohérence** : sur un seul nœud, pas de partition à arbitrer ; avec des réplicas, les écritures resteraient sur le primaire. Entre services, la cohérence est à terme (BASE) : la Saga d'Orders rend le stock si le paiement échoue.

## Conséquences

- Apports : aucune survente ni double paiement par construction ; règles métier vérifiées par la base, pas seulement par le code ; schémas séparés prêts à être déplacés sur des serveurs distincts.
- Coûts et risques : un seul serveur est un point de panne commun aux quatre services ; un service arrêté bloque la Saga (circuit breaker côté Orders).
- Écart assumé : l'énoncé demande une base par service ; la démo garde un serveur unique, isolé par schéma et par rôle, pour tenir dans la mémoire d'un poste.
- Plan B : scalabilité verticale d'abord, puis réplicas de lecture pour les tableaux et les listes de commandes ; une base par service si la charge ou l'équipe l'exige, sans changer le code (chaînes de connexion dans `.env`).
