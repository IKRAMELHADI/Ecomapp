# Sauvegarde et restauration du catalogue

La sauvegarde couvre uniquement la collection `products` de la base sélectionnée par
`CATALOG_MONGO_DB` (`catalog` par défaut), y compris ses définitions d’index. Pour la
démonstration, lancer une sauvegarde quotidienne les jours de travail et avant un import.
Conserver les archives selon la durée convenue en équipe, dans un stockage à accès restreint.
Le script ne planifie pas les sauvegardes. Une courte pause des écritures permet d’obtenir
et de vérifier un instantané cohérent de la collection.

## Créer une archive

Depuis `services/catalog-service`, utiliser le virtualenv et les MongoDB Database Tools
(`mongodump`). Le script reprend la même connexion que Catalog. Avec un compte dédié,
définir `CATALOG_MONGO_URI` et lui donner les seuls droits nécessaires à la lecture
de la collection et de ses métadonnées. Pour la démonstration locale, les commandes
ci-dessous utilisent la configuration MongoDB déjà présente dans `.env`.

```bash
cd services/catalog-service
source .venv/bin/activate
set -a
source ../../.env
set +a
python -m scripts.backup --archive "../../backups/catalog-$(date +%Y%m%d-%H%M%S).archive.gz"
```

Le fichier est créé en lecture et écriture pour son propriétaire, sans écrasement.
Le script retire un fichier partiel qu’il a créé si le dump échoue. Le répertoire
`backups/` et les archives `.archive.gz` sont ignorés par Git. Conserver les archives
hors des livrables publics.

## Rejouer le test de restauration

Le test crée un conteneur temporaire à partir de la même image que MongoDB AquaSave.
Il n’a ni réseau, ni port publié, ni volume persistant. Le script restaure dans
`aquasave_restore_check.products`, compare chaque document et ses types BSON, les
identifiants, les statuts, les attributs et les définitions complètes des index. Il
compare également la source avant et après le test. Il s’arrête en cas de différence.

```bash
catalog_image=$(docker inspect --format '{{.Image}}' market-mongodb)
python -m scripts.backup --verify --image "$catalog_image" \
  --evidence ../../docs/catalog-restore-evidence.json
```

Ajouter `--archive ../../backups/catalog-verifie.archive.gz` pour conserver ce nouveau dump.
Sans cette option, l’archive de test reste temporaire. Le test arrête uniquement le
conteneur temporaire qu’il a lancé. Le [relevé JSON](catalog-restore-evidence.json)
contient les résultats et le SHA-256, sans corps des documents ni identifiants de connexion.

Pour rejouer **une archive existante** dans un environnement isolé, adapter le chemin
et le nom de la base source avant d’exécuter ce bloc.

```bash
(
  set -e
  archive=backups/catalog-verifie.archive.gz
  source_namespace=catalog.products
  container="aquasave-restore-manual-$(uuidgen | tr '[:upper:]' '[:lower:]')"
  catalog_image=$(docker inspect --format '{{.Image}}' market-mongodb)
  docker run --pull=never -d --rm --name "$container" --network none \
    --tmpfs /data/db --tmpfs /data/configdb "$catalog_image" --bind_ip 127.0.0.1
  trap 'docker stop "$container" >/dev/null' EXIT
  for attempt in {1..30}; do
    if docker exec "$container" mongosh --quiet --eval 'db.adminCommand({ping: 1}).ok' >/dev/null 2>&1; then
      break
    fi
    sleep 1
  done
  docker exec -i "$container" mongorestore --archive --gzip --stopOnError \
    --nsInclude "$source_namespace" --nsFrom "$source_namespace" \
    --nsTo aquasave_restore_check.products < "$archive"
  docker exec "$container" mongosh --quiet --eval \
    'const p=db.getSiblingDB("aquasave_restore_check").products; printjson({count:p.countDocuments(),indexes:p.getIndexes()})'
)
```
