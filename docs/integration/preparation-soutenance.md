# Préparation de la soutenance AquaSave

## Lancement et déroulé

Démarrer Docker Desktop puis lancer depuis le worktree technique.

```bash
bash scripts/start-aquasave-jury.sh "$HOME/.config/aquasave/recette-20261217.V7snrp/aquasave.env"
```

1. Ouvrir [AquaSave](http://127.0.0.1:5188). Parcourir l’accueil et la
   boutique. Le contrôle GraphQL a recensé 24 produits actifs et les 24
   illustrations sont servies par Docker.
2. Ouvrir la fiche 1022, montrer son prix de 29,90 € et ses produits
   associés. Poser une question à Qwen. Si le serveur local est arrêté,
   [relancer llama.cpp](../shopping-assistant.md) sur le port 8089 ou
   présenter le repli Recherche classique tel qu’il est indiqué à l’écran.
3. Créer un compte client de démonstration et montrer le profil, le panier et
   « Mes commandes ». La recette persistante a déjà validé la commande
   payée 35, l’historique après reconnexion et l’isolation serveur entre deux
   comptes. Présenter cette preuve pour éviter de modifier le stock à
   chaque répétition.
4. Dans le Dashboard, sélectionner le **16 décembre 2026 UTC** pour la
   recette payée/refusée/rejouée. Les deux confirmations Kafka de la
   commande 1 donnent une vente de 29,90 € dans Delta. Si le jury demande
   une vente récente, montrer la commande 35 et sa fenêtre du
   **17 décembre à 06:43 UTC**, puis expliquer la présence du lot de test
   dans le total journalier.
5. Présenter les cibles et les règles dans
   [Prometheus](http://127.0.0.1:9090), les métriques dans
   [Grafana](http://127.0.0.1:3000) et la
   [trace Gateway → Catalog](http://127.0.0.1:16686/trace/b0c16dba03047cc167b530866bc6dd34).
6. Présenter les données Olist récupérées et le contrôle de qualité d’entrée.
   Le Dashboard de recette conserve la distinction entre ses KPI Kafka en
   EUR et le jeu historique Olist en BRL.

Les vérifications précédentes sont consignées dans le
[rapport de recette persistante](finalisation-technique.md), le
[guide client](parcours-client.md) et la
[recette refus et rejeu](preuves-recette-1022.md).

## Olist

Les dossiers de code AquaSave, Téléchargements et Documents accessibles
ont été inspectés, ainsi que le préfixe `raw/olist` du MinIO de la
recette. Aucun des neuf fichiers ci-dessous n’était disponible dans ces
emplacements. Les rapports historiques présents dans le dépôt
référencent des chargements antérieurs, mais les CSV correspondants
n’étaient pas présents dans la recette.

La [publication Olist sur Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
fournit les données pour un usage non commercial selon la licence annoncée
CC BY-NC-SA 4.0. L’archive officielle version 2 a été téléchargée, vérifiée
et extraite hors Git. Son SHA-256 est
`967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784`.
Le manifeste local conserve aussi les empreintes des CSV, les en-têtes et
les volumes.

| Fichier récupéré | Enregistrements |
| --- | ---: |
| `olist_customers_dataset.csv` | 99 441 |
| `olist_geolocation_dataset.csv` | 1 000 163 |
| `olist_order_items_dataset.csv` | 112 650 |
| `olist_order_payments_dataset.csv` | 103 886 |
| `olist_order_reviews_dataset.csv` | 99 224 |
| `olist_orders_dataset.csv` | 99 441 |
| `olist_products_dataset.csv` | 32 951 |
| `olist_sellers_dataset.csv` | 3 095 |
| `product_category_name_translation.csv` | 71 |

Les quatre contrôles du validateur du dépôt ont compté **zéro référence
manquante** entre commandes et clients, articles et commandes, articles
et produits, paiements et commandes. Les huit tables métier sont utilisées
par le staging Olist. Le CSV de traduction est conservé avec l’archive
source.

Le chargement brut est préparé pour une exécution unique à la fois. Il se
connecte au MinIO de recette, monte les CSV en lecture seule et utilise
le compte d’ingestion existant. Le chargeur ignore les empreintes connues
et ajoute un préfixe horodaté sous `raw/olist`.

```bash
export AQUASAVE_OLIST_DIR="$HOME/.local/share/aquasave/olist-v2.kDisJu/csv"
recipe_env="$HOME/.config/aquasave/recette-20261217.V7snrp/aquasave.env"
docker compose --env-file "$recipe_env" -p aquasave-verify-final \
  -f compose.recette-kafka.yml -f compose.olist-source.yml --profile batch \
  run --rm --no-deps load-olist
```

Le même chargeur a déposé les neuf CSV et un manifeste dans un MinIO
jetable. Le second passage a reconnu les neuf empreintes et n’a déposé
aucun nouvel objet. La commande de recette est préparée et le MinIO
persistant est resté intact.
Les jobs aval Olist utilisent des écritures de remplacement sur certaines
tables. Exécuter le staging, la qualité, `curate-olist`,
`features-olist` et `reco-olist` sur un Lakehouse à part pour valider la
chaîne avec l’archive avant toute activation dans la recette.

## Origine des 17 confirmations supplémentaires

Le rapprochement des messages Kafka, de leurs offsets Delta et des clés
PostgreSQL identifie un lot de test émis le 17 décembre à **06:26:30 UTC**.
Les identifiants vont de `1797488790902899` à `1797488790902918`.
La reproduction en mémoire du scénario `test_events_reach_kafka`
retrouve les 40 événements valides, avec les mêmes identifiants, dates et
payloads, ainsi que les mêmes 12 erreurs de validation. Le scénario
génère 20 commandes, avec 17 confirmations et 3 refus, puis publie vers
le broker défini dans `KAFKA_BOOTSTRAP`. La comparaison identifie le
scénario. Kafka ne fournit pas l’identité de l’opérateur qui l’a lancé.

| Source | Résultat |
| --- | --- |
| `orders.events` | 17 confirmations EUR distinctes, 134 930 centimes. |
| PostgreSQL | 0 commande, 0 paiement et 0 entrée Outbox sur les 20 identifiants. Le type SQL `integer` ne peut pas porter ces identifiants horodatés. |
| Delta Raw v6 | Les offsets Kafka relevés sont présents pour les trois partitions. |
| Delta Staging v7 | 20 créations, 17 confirmations, 3 refus. Les offsets des 17 confirmations correspondent à Kafka. |
| Delta Quarantaine v6 | Les 12 événements invalides du scénario sont présents aux offsets relevés. |
| Delta Consumption v6 | À 06:26 UTC, 17 commandes et 134 930 centimes. À 06:43 UTC, une commande et 2 990 centimes. |
| API Dashboard le 17 décembre UTC | 18 commandes et 137 920 centimes, la somme des deux fenêtres. |
| API Dashboard le 16 décembre UTC | Une commande et 2 990 centimes malgré les deux confirmations Kafka de la commande 1. |

Le [relevé Kafka et Delta](preuves-kpi-soutenance.json) fournit les offsets
et les montants de chaque confirmation.

Le KPI est un agrégat des confirmations EUR du topic, dédupliquées par
`order_id`. La recette a accepté les messages de test valides, quelle que
soit la présence d’une ligne PostgreSQL correspondante. Aucun événement
n’a été supprimé ou réécrit. Les prochains tests producteurs doivent viser
un broker jetable pour préserver la lisibilité de la recette.

## Rejouer les tests Data

La suite collecte 312 cas. Le premier passage a confirmé 205 cas et
ignoré le test Kafka faute de broker. Le processus Spark a ensuite
perdu sa JVM lors de la création de threads natifs, ce qui a laissé
106 cas à reprendre. Le repli par petits lots redémarre la JVM,
réutilise les JAR de l’image et laisse la mémoire et le nombre de
threads sous contrôle. Le checkout reste en lecture seule et les
tables ainsi que les checkpoints de test restent dans le conteneur.

| Passage | Cas validés | Cas reportés |
| --- | ---: | --- |
| Suite Data intégrale, premier passage | 205 | 106 cas affectés par l’arrêt de la JVM et un test Kafka ignoré hors réseau |
| Reprise Spark par petits lots | 106 | Aucun |
| Test producteur avec Kafka KRaft jetable | 1 | Aucun |
| **Bilan sur les cas uniques** | **312 sur 312** | **Aucun** |

Les journaux et rapports JUnit locaux conservent les trois passages.
Les deux flux de copie Raw et Staging de la recette ont été suspendus
pendant la reprise pour libérer de la mémoire, puis relancés sur leurs
checkpoints d’origine. Les tests de purge ont utilisé leurs propres
fichiers jetables.

```bash
run_data_batch() {
  local evidence status=0
  evidence=$(mktemp -d) || return
  docker run --rm --network none \
    --hostname aquasave-spark-offline --add-host aquasave-spark-offline:127.0.0.1 \
    --cpus=2.5 --memory=2300m --memory-swap=2300m --pids-limit=1200 \
    -e SPARK_LOCAL_IP=127.0.0.1 -e SPARK_MASTER='local[2]' \
    -e SPARK_DRIVER_MEMORY=1g -e JAVA_TOOL_OPTIONS='-XX:ActiveProcessorCount=2' \
    -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 \
    -e 'PYSPARK_SUBMIT_ARGS=--driver-class-path /root/.ivy2/jars/* --conf spark.executor.extraClassPath=/root/.ivy2/jars/* --conf spark.databricks.delta.snapshotPartitions=2 pyspark-shell' \
    -v "$PWD/data:/sources:ro" -v "$evidence:/evidence" -w /sources \
    aquasave-verify-final-data python -c 'import spark, pytest, sys; spark.PACKAGES = []; raise SystemExit(pytest.main(sys.argv[1:]))' \
    -vv -rs --tb=short --junitxml=/evidence/tests.xml "$@" || status=$?
  printf '%s\n' "$evidence"
  return "$status"
}
run_data_batch tests/test_stream_orders.py
```

Passer des identifiants pytest individuels pour subdiviser les modules
lourds. Ici, les reprises ont utilisé jusqu’à quatre cas par JVM pour
`test_curate_events.py` et huit pour les autres modules concernés.

En réseau désactivé, le test `test_events_reach_kafka` cherche un broker
local absent et s’ignore. Pour le couvrir, utiliser un Kafka KRaft
jetable sans ports publics, créer explicitement `orders.events` avec
trois partitions, puis lancer ce seul test avec `KAFKA_BOOTSTRAP` pointant
vers ce broker. Le test a réussi avec cette configuration. Réserver ce
test à un broker jetable.

## Références Git

`feature/technical-finalization` descend de `d0feaf5`, qui inclut
`4745184`, le frontend illustré `a4bf98d` et le parcours client
`b502a51`. La référence de recette `integration/aquasave` reste à
`4745184`. Après actualisation des références, la branche contient
`origin/main` à `6177892` et la tête d’Ameni `7952227`. Le commit
Data `0f25584` sur la conservation des données reste hors de la candidate
et doit être arbitré avec l’équipe si son inclusion dans la PR est
souhaitée.
