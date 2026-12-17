# PG-T06 — Connexion Inventory à la base de développement

Date UTC : 2026-12-12T18:16:05.342931+00:00
Cible : PostgreSQL de développement, docker-compose.yml, 127.0.0.1:5433
Attendu : Connexion TCP inventory_service et lecture inventory.stock en READ ONLY
Statut : **ÉCHEC**

Commande PowerShell depuis la racine du projet :
```powershell
python artifacts/validation/PG-T06/verify_development.py
```
SQL :
```sql
BEGIN READ ONLY;
SELECT current_user, current_database(), inet_server_addr(), inet_server_port(), current_setting('server_version'), current_setting('transaction_read_only');
SELECT count(*) AS stock_rows FROM inventory.stock;
COMMIT;

```
Code retour : sans objet
Observé :
```text
[WinError 4551] Une stratégie de contrôle d’application a bloqué ce fichier
```

.env inchangé : True. Aucune écriture SQL demandée.
