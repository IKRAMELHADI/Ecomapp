# PG-T06 — Connexion Inventory à la base de développement

Date UTC : 2026-11-13T20:39:07.787304+00:00
Cible : PostgreSQL de développement, docker-compose.yml, 127.0.0.1:5433
Attendu : Connexion TCP avec inventory_service, transaction read-only et SELECT count(*) FROM inventory.stock accepté
Statut : **OK**

Commande :
```text
python docs/preuves/validation/PG-T06/verify_development.py
```
SQL :
```sql
BEGIN READ ONLY;
SELECT current_user, current_database(), inet_server_addr(), inet_server_port(), current_setting('server_version'), current_setting('transaction_read_only');
SELECT count(*) AS stock_rows FROM inventory.stock;
COMMIT;

```
Code retour : 0
Observé :
```text
BEGIN
inventory_service|<secret masqué>|172.24.0.3|5432|16.14 (Debian 16.14-1.pgdg13+1)|on
0
COMMIT

```

.env inchangé : True. Aucun identifiant modifié. Aucune écriture SQL.
