# Droits par zone du lake (D6a)

Exécution UTC : 20261216T183905Z. Statut : **OK**.

Chaque compte tente de lire un objet témoin posé par root, d'écrire le sien puis de le supprimer, sur un chemin de chaque table. 558 tentatives au total, comparées à un tableau des droits écrit à part des politiques MinIO. L = lire, E = écrire, S = supprimer, — = refusé (403).

| Vérification | Statut |
|---|---|
| minio-init crée les 9 comptes et leurs politiques | OK |
| aucun service, à part minio et minio-init, ne reçoit le compte root | OK |
| chaque service du lake utilise le compte prévu | OK |
| lecture, écriture et suppression conformes au tableau (9 comptes, 19 chemins) | OK |
| listes des buckets conformes au tableau | OK |
| sans compte : liste, lecture et écriture refusées (403) | OK |
| l'API Dashboard lit son KPI et se voit refuser la zone raw | OK |
| un job de flux écrit une table Delta en consumption et se voit refuser curated | OK |
| aucun objet témoin laissé dans le lake | OK |

| Compte | Services | `raw/kafka_events` | `raw/olist` | `staging/events` | `staging/olist` | `curated/olist` | `curated/events` | `consumption/orders_per_minute` | `consumption/alerts` | `consumption/warehouse_fill` | `consumption/payment_failures` | `consumption/payment_peaks` | `consumption/cart_sessions` | `consumption/olist_quality` | `consumption/olist_sales_daily` | `consumption/sales_daily` | `consumption/data_catalog` | `consumption/features/olist_products` | `consumption/reco/olist_evaluation` | `checkpoints/orders_per_minute` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| lake-ingest | ingest-raw, load-catalog, load-olist | LES | LES | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | LES |
| lake-staging | quality-olist, stage-catalog, stage-events, stage-olist | L | L | LES | LES | — | — | — | — | — | — | — | — | LES | — | — | — | — | — | LES |
| lake-curated | curate-events, curate-olist | — | — | L | L | LES | LES | — | — | — | — | — | — | — | LES | LES | — | — | — | — |
| lake-streaming | payment-failures, spark-alerts, spark-orders, spark-payments | — | — | — | — | — | — | LES | LES | LES | LES | LES | LES | — | — | — | — | — | — | LES |
| lake-api | dashboard-api | — | — | — | — | — | — | L | L | L | L | L | L | L | L | L | L | L | L | — |
| lake-exporter | data-exporter | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | L |
| lake-maintenance | build-catalog, compact-lake, purge-lake | LES | LES | LES | LES | LES | LES | LES | LES | LES | LES | LES | LES | LES | LES | LES | LES | LES | LES | LES |
| analyst | démo | — | — | — | — | L | L | L | L | L | L | L | L | L | L | L | L | L | L | — |
| lake-features | features-olist, reco-aquasave, reco-olist | — | — | — | — | L | L | — | — | — | — | — | — | — | — | — | — | LES | LES | — |

Sans compte : lister un bucket → 403, lire un objet → 403, écrire un objet → 403.

API Dashboard (compte lake-api) : `consumption/orders_per_minute` → 372 lignes, `raw/kafka_events` → refusé.
Job de flux (compte lake-streaming) : table Delta en consumption → 3 lignes, en curated → refusé.

Fichiers : `results.json`, un `.log` par commande (secrets masqués).
