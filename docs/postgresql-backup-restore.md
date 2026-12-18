# Sauvegarde et restauration PostgreSQL

Un seul serveur PostgreSQL (`market-postgres`) porte les schémas `auth`, `orders`, `inventory` et `payments`, un rôle par service ([ADR-001](adr/ADR-001-postgresql-commandes-stock-paiements.md)).

## Ce qui est sauvegardé

- La base `aquasave` entière, schéma et données, au format `pg_dump -Fc`, qui se restaure table par table.
- Les rôles (`pg_dumpall --globals-only`) : sans eux, les droits de chaque service ne se restaurent pas.

Fréquence prévue : une fois par jour, et avant toute modification de schéma ou tout chargement Olist. Les fichiers vont dans `/backups/`, ignoré par Git : ils contiennent des données clients et les empreintes des mots de passe des rôles. Conserver 7 jours, dans un stockage à accès restreint. En démonstration, la sauvegarde se lance à la main ; aucune tâche planifiée n'est déployée.

## Sauvegarder

Depuis la racine, plateforme démarrée. Sous Git Bash, préfixer les commandes par `MSYS_NO_PATHCONV=1`.

```bash
mkdir -p backups
stamp=$(date +%Y%m%d-%H%M%S)
docker exec market-postgres pg_dumpall -U aquasave --globals-only > backups/pg-roles-$stamp.sql
docker exec market-postgres pg_dump -U aquasave -d aquasave -Fc > backups/pg-aquasave-$stamp.dump
```

## Restaurer et vérifier

La restauration se fait dans un conteneur jetable, sans réseau ni volume : la base de la plateforme n'est jamais touchée.

```bash
count="select string_agg(format('%s.%s=%s', schemaname, relname, (xpath('/row/c/text()', query_to_xml(format('select count(*) as c from %I.%I', schemaname, relname), false, true, '')))[1]::text), E'\n' order by 1) from pg_stat_user_tables"
docker exec market-postgres psql -U aquasave -d aquasave -Atc "$count" > backups/source.txt

docker run -d --rm --name pg-restore-check --network none --tmpfs /var/lib/postgresql/data \
  -e POSTGRES_USER=aquasave -e POSTGRES_DB=aquasave -e POSTGRES_PASSWORD=temp postgres:16
until docker exec pg-restore-check pg_isready -U aquasave -d aquasave -q; do sleep 1; done
time {
  docker exec -i pg-restore-check psql -q -U aquasave -d postgres < backups/pg-roles-$stamp.sql
  docker exec -i pg-restore-check pg_restore -U aquasave -d aquasave --exit-on-error < backups/pg-aquasave-$stamp.dump
}
docker exec pg-restore-check psql -U aquasave -d aquasave -Atc "$count" > backups/restored.txt
diff backups/source.txt backups/restored.txt && echo "restauration identique"
docker exec pg-restore-check psql -U payments_service -d aquasave -c "select count(*) from inventory.stock"   # refusé : droits restaurés
docker stop pg-restore-check
```

Le script des rôles signale que `aquasave` existe déjà : c'est attendu, le conteneur le crée au démarrage.

## Relevé du 18/12

Sur la plateforme de démonstration (11 Mo) :

| Mesure | Résultat |
|---|---|
| Sauvegarde (rôles et base) | 0,7 s, fichier de 225 Ko |
| Restauration (rôles et base) | 0,8 s, sans erreur |
| Comparaison | 40 tables, même nombre de lignes dans chacune |
| Droits | `payments_service` lit `payments.payments` et reçoit `permission denied for schema inventory` sur `inventory.stock` |

Ces durées valent pour un petit volume. Sur une base plus grosse, la restauration croît avec la taille des données et des index ; `pg_restore -j` permet de la paralléliser.
