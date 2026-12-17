# Version commune AquaSave

Le Compose de recette héberge React, la Gateway, le catalogue MongoDB,
PostgreSQL et les services métier, un seul Kafka KRaft, les relais Outbox,
MinIO, Spark et Dashboard. L’interface de recette utilise le port
`5188` sur la boucle locale. Le profil `metier` ajoute Orders, Inventory
et Payments. Les profils `alertes` et `quarantaine` ajoutent les
consommateurs correspondants.

## Démarrage

Depuis la racine du dépôt, utiliser un nom de projet inédit et un fichier
d’environnement privé contenant les valeurs de `.env.example` renseignées.
Pour ce Compose, utiliser des identifiants MongoDB compatibles avec une URI
(par exemple alphanumériques) et une clé JWT d’au moins 32 octets.
`RECETTE_SECRETS_DIR` doit désigner un dossier privé contenant les fichiers
`pg_admin_password.txt`, `inventory_db_password.txt`,
`payments_db_password.txt` et `orders_db_password.txt`. Affecter un secret
distinct à chaque fichier. Régler `AQUASAVE_WEB_PORT` si 5188 est occupé.

```sh
docker compose -p aquasave-commun --env-file /chemin/prive/aquasave.env \
  -f compose.recette-kafka.yml --profile metier --profile alertes \
  --profile quarantaine up -d --build
```

Ouvrir [AquaSave](http://127.0.0.1:5188). Pour le modèle local, renseigner
`SHOPPING_MODEL_BASE_URL` (par exemple l’adresse llama.cpp accessible
depuis le conteneur), `SHOPPING_MODEL_NAME` et, si nécessaire, la clé
serveur. Le mode Recherche classique fonctionne indépendamment du modèle.
Pour la connexion, provisionner des comptes de recette dans
`AQUASAVE_ACCOUNTS` avec leurs vérificateurs de mot de passe.

Une base MongoDB neuve est vide au premier démarrage. Charger les produits
canoniques de `data/seed/aquasave_catalog.json` dans `catalog.products`
du seul projet de recette. Exemple après démarrage du MongoDB du projet,
depuis la racine du dépôt :

```sh
python3 - <<'PY' | docker exec -i aquasave-commun-mongodb sh -c 'mongosh --quiet --username "$MONGO_INITDB_ROOT_USERNAME" --password "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin catalog /dev/stdin'
import json
from pathlib import Path
products = json.loads(Path("data/seed/aquasave_catalog.json").read_text())["products"]
print("const products = " + json.dumps(products) + ";")
print("printjson(db.products.bulkWrite(products.map(p => ({updateOne: {filter: {product_id: p.product_id}, update: {$setOnInsert: p}, upsert: true}}))));")
PY
```

## Points distincts à valider

- Le rôle `customer` reste refusé par Orders. L’identité de commande doit
  être contrôlée côté serveur avant d’ouvrir l’historique client.
- La route Recommendations accepte les visiteurs. Les recommandations
  nécessitent les tables du pipeline AquaSave (chargement, staging et
  construction du catalogue, puis calcul des recommandations).
- L’ETL Olist exige le jeu source de l’équipe et ses étapes de chargement,
  staging, contrôles et Feature Store. Leur configuration est dans le
  Compose racine. N’utiliser que des ressources de recette pour les essais.
- Le Compose de recette couvre le flux métier et Data. Le démarrage de
  la supervision complète suit la configuration dédiée dans
  [observability/compose.yml](../../observability/compose.yml).
