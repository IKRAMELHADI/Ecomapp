# Compaction du lake

Lancée le 2026-12-18 03:57:59 UTC. État : **OK**.

Règle : au moins 10 fichiers et une taille moyenne sous 32 Mo. Lecture complète de chaque version, médiane de 3 lectures après une lecture de chauffe.

Durées : compaction et mesures 170 s, VACUUM 1501 s.

## Tables compactées

| Table | Versions | Fichiers | Taille moyenne | Lecture (médiane) | Lignes | Contenu | État |
|---|---|---|---|---|---|---|---|
| `consumption/preuve-paiements/essai-a3-20261214T162738Z/payment_failures` | 521 → 522 | 201 → 1 | 4.7 Ko → 107.3 Ko | 695 → 176 ms | 10500 | identique | OK |

## Tables laissées telles quelles

| Table | Fichiers | Taille moyenne | Raison |
|---|---|---|---|
| `consumption/alerts` | 1 | 4.3 Ko | compactée par son flux |
| `consumption/alerts_stock` | 1 | 12.8 Ko | compactée par son flux |
| `consumption/cart_sessions` | 1 | 67.5 Ko | compactée par son flux |
| `consumption/data_catalog` | 1 | 33.8 Ko | sous le seuil |
| `consumption/features/aquasave_embeddings` | 1 | 43.6 Ko | sous le seuil |
| `consumption/features/aquasave_products` | 1 | 4.0 Ko | sous le seuil |
| `consumption/features/olist_copurchase` | 1 | 564.0 Ko | sous le seuil |
| `consumption/features/olist_products` | 1 | 6405.9 Ko | sous le seuil |
| `consumption/olist_quality` | 2 | 4.0 Ko | sous le seuil |
| `consumption/olist_sales_daily` | 1 | 252.6 Ko | sous le seuil |
| `consumption/orders_per_minute` | 1 | 25.6 Ko | compactée par son flux |
| `consumption/payment_failures` | 17 | 10.9 Ko | compactée par son flux |
| `consumption/payment_peaks` | 1 | 11.5 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261203T092726Z/alerts` | 1 | 3.4 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261204T001329Z/alerts` | 1 | 3.4 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261204T091655Z/alerts` | 1 | 3.4 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261213T183642Z/alerts` | 2 | 3.4 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261213T183642Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261213T183642Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261214T000827Z/alerts` | 1 | 3.4 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261214T000827Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261214T000827Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261214T000827Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261214T185110Z/alerts` | 1 | 3.4 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261214T185110Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261214T185110Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261214T185110Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T133721Z/alerts` | 1 | 3.4 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T133721Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T133721Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T133721Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T144131Z/alerts` | 1 | 3.4 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T144131Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T144131Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T144131Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T190010Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T190010Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T190010Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T190010Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T191634Z/alerts` | 2 | 3.4 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T191634Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T191634Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261216T191634Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261218T022501Z/alerts` | 2 | 3.4 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261218T022501Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261218T022501Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-alertes/20261218T022501Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-curated-events/20261213T220011Z/orders_per_minute` | 3 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-curated-events/20261213T220208Z/orders_per_minute` | 27 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-curated-events/20261213T220208Z/sales_daily` | 1 | 2.7 Ko | sous le seuil |
| `consumption/preuve-curated-events/20261216T123046Z/orders_per_minute` | 25 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-curated-events/20261216T123046Z/sales_daily` | 1 | 2.7 Ko | sous le seuil |
| `consumption/preuve-curated-events/20261216T123046Z/sales_daily_category` | 1 | 2.6 Ko | sous le seuil |
| `consumption/preuve-curated-events/20261216T161147Z/orders_per_minute` | 28 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-curated-events/20261216T161147Z/sales_daily` | 1 | 2.7 Ko | sous le seuil |
| `consumption/preuve-curated-events/20261216T161147Z/sales_daily_category` | 1 | 2.6 Ko | sous le seuil |
| `consumption/preuve-curated-events/20261216T181321Z/orders_per_minute` | 25 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-curated-events/20261216T181321Z/sales_daily` | 1 | 2.7 Ko | sous le seuil |
| `consumption/preuve-curated-events/20261216T181321Z/sales_daily_category` | 1 | 2.6 Ko | sous le seuil |
| `consumption/preuve-entrepots/20261213T181555Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261213T181555Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261213T181555Z/warehouse_fill` | 1 | 20.4 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261213T182618Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261213T182618Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261213T182618Z/warehouse_fill` | 1 | 21.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261214T002006Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261214T002006Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261214T002006Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261214T002006Z/warehouse_fill` | 1 | 20.6 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261214T191642Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261214T191642Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261214T191642Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261214T191642Z/warehouse_fill` | 3 | 4.5 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261214T212012Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261214T212012Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261214T212012Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261214T212012Z/warehouse_fill` | 1 | 21.1 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261216T125435Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261216T125435Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261216T125435Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261216T125435Z/warehouse_fill` | 1 | 21.2 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261216T222251Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261216T222251Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261216T222251Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261216T222251Z/warehouse_fill` | 1 | 21.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261218T031203Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261218T031203Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261218T031203Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-entrepots/20261218T031203Z/warehouse_fill` | 1 | 20.7 Ko | compactée par son flux |
| `consumption/preuve-lag/20261204T101907Z-p12-2s/orders_per_minute` | 43 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261204T101907Z-p3-10s/orders_per_minute` | 14 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261204T101907Z-p3-2s/orders_per_minute` | 44 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261204T102815Z-p12-2s/orders_per_minute` | 39 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261204T102815Z-p3-10s/orders_per_minute` | 12 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261204T102815Z-p3-2s/orders_per_minute` | 44 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261212T211452Z-p12-2s/orders_per_minute` | 44 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261212T211452Z-p3-10s/orders_per_minute` | 12 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261212T211452Z-p3-2s/orders_per_minute` | 42 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261214T220810Z-p12-2s/orders_per_minute` | 43 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261214T220810Z-p3-10s/orders_per_minute` | 11 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261214T220810Z-p3-2s/orders_per_minute` | 45 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261216T134805Z-p12-2s/orders_per_minute` | 44 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261216T134805Z-p3-10s/orders_per_minute` | 11 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261216T134805Z-p3-2s/orders_per_minute` | 43 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261217T230527Z-p12-2s/orders_per_minute` | 44 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261217T230527Z-p3-10s/orders_per_minute` | 12 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-lag/20261217T230527Z-p3-2s/orders_per_minute` | 43 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261213T223739Z/lot-2000ms/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261213T223739Z/lot-2000ms/payment_failures` | 28 | 5.2 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261213T223739Z/lot-2000ms/payment_peaks` | 24 | 2.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261213T223739Z/lot-500ms/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261213T223739Z/lot-500ms/payment_failures` | 1 | 200.9 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261213T223739Z/lot-500ms/payment_peaks` | 1 | 5.2 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T141043Z/leviers-1000ms/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T141043Z/leviers-1000ms/payment_failures` | 188 | 4.7 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T141043Z/leviers-1000ms/payment_peaks` | 85 | 2.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T141043Z/leviers-2000ms/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T141043Z/leviers-2000ms/payment_failures` | 195 | 4.7 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T141043Z/leviers-2000ms/payment_peaks` | 83 | 2.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T141043Z/leviers-500ms/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T141043Z/leviers-500ms/payment_failures` | 1 | 201.4 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T141043Z/leviers-500ms/payment_peaks` | 1 | 4.3 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T141043Z/ref-2000ms/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T141043Z/ref-2000ms/payment_failures` | 30 | 5.2 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T141043Z/ref-2000ms/payment_peaks` | 25 | 2.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T155708Z/leviers-1000ms/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T155708Z/leviers-1000ms/payment_failures` | 64 | 4.9 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T155708Z/leviers-1000ms/payment_peaks` | 175 | 2.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T155708Z/leviers-2000ms/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T155708Z/leviers-2000ms/payment_failures` | 28 | 5.2 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T155708Z/leviers-2000ms/payment_peaks` | 121 | 2.5 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T155708Z/leviers-500ms/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T155708Z/leviers-500ms/payment_failures` | 1 | 199.5 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T155708Z/leviers-500ms/payment_peaks` | 1 | 5.5 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T155708Z/ref-2000ms/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T155708Z/ref-2000ms/payment_failures` | 30 | 5.1 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T155708Z/ref-2000ms/payment_peaks` | 24 | 2.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T165804Z/consommateur-arret/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T165804Z/consommateur-arret/payment_failures` | 15 | 18.4 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T165804Z/consommateur-arret/payment_peaks` | 1 | 5.0 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T165804Z/consommateur-arret/spark/payment_failures` | 1 | 200.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T165804Z/consommateur/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T165804Z/consommateur/payment_failures` | 5 | 7.1 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T165804Z/consommateur/payment_peaks` | 23 | 2.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T165804Z/consommateur/spark/payment_failures` | 37 | 5.0 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T165804Z/spark-leviers/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T165804Z/spark-leviers/payment_failures` | 38 | 5.1 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T165804Z/spark-leviers/payment_peaks` | 121 | 2.5 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T165804Z/spark-ref/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T165804Z/spark-ref/payment_failures` | 27 | 5.3 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T165804Z/spark-ref/payment_peaks` | 24 | 2.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T174421Z/arret-brutal/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T174421Z/arret-brutal/payment_failures` | 17 | 17.5 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T174421Z/arret-brutal/payment_peaks` | 1 | 5.2 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T174421Z/sans-arret/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T174421Z/sans-arret/payment_failures` | 16 | 6.0 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T174421Z/sans-arret/payment_peaks` | 22 | 2.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T182427Z/panne-longue/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T182427Z/panne-longue/payment_failures` | 8 | 8.2 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T182427Z/panne-longue/payment_peaks` | 1 | 4.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T183019Z/arret-brutal/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T183019Z/arret-brutal/payment_failures` | 15 | 18.7 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T183019Z/arret-brutal/payment_peaks` | 1 | 5.2 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T183019Z/panne-longue/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T183019Z/panne-longue/payment_failures` | 7 | 8.7 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T183019Z/panne-longue/payment_peaks` | 1 | 4.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T183019Z/sans-arret/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261214T183019Z/sans-arret/payment_failures` | 16 | 6.0 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261214T183019Z/sans-arret/payment_peaks` | 22 | 2.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261216T130427Z/arret-brutal/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261216T130427Z/arret-brutal/payment_failures` | 14 | 8.1 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261216T130427Z/arret-brutal/payment_peaks` | 1 | 5.4 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261216T130427Z/panne-longue/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261216T130427Z/panne-longue/payment_failures` | 11 | 5.8 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261216T130427Z/panne-longue/payment_peaks` | 1 | 4.5 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261216T130427Z/sans-arret/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261216T130427Z/sans-arret/payment_failures` | 11 | 5.9 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261216T130427Z/sans-arret/payment_peaks` | 23 | 2.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261216T225320Z/arret-brutal/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261216T225320Z/arret-brutal/payment_failures` | 14 | 8.1 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261216T225320Z/arret-brutal/payment_peaks` | 1 | 5.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261216T225320Z/panne-longue/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261216T225320Z/panne-longue/payment_failures` | 11 | 5.8 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261216T225320Z/panne-longue/payment_peaks` | 1 | 4.4 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261216T225320Z/sans-arret/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261216T225320Z/sans-arret/payment_failures` | 11 | 6.0 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261216T225320Z/sans-arret/payment_peaks` | 24 | 2.6 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261218T033808Z/arret-brutal/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261218T033808Z/arret-brutal/payment_failures` | 15 | 8.0 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261218T033808Z/arret-brutal/payment_peaks` | 1 | 5.2 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261218T033808Z/panne-longue/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261218T033808Z/panne-longue/payment_failures` | 11 | 5.8 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261218T033808Z/panne-longue/payment_peaks` | 1 | 4.1 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261218T033808Z/sans-arret/alerts` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paiements/20261218T033808Z/sans-arret/payment_failures` | 11 | 5.9 Ko | compactée par son flux |
| `consumption/preuve-paiements/20261218T033808Z/sans-arret/payment_peaks` | 21 | 2.8 Ko | compactée par son flux |
| `consumption/preuve-paiements/essai-a3-20261214T164103Z/payment_failures` | 5 | 8.4 Ko | compactée par son flux |
| `consumption/preuve-paiements/essai-a3-20261214T164315Z/payment_failures` | 11 | 6.4 Ko | compactée par son flux |
| `consumption/preuve-paiements/essai-a33-20261214T173518Z/payment_failures` | 12 | 68.8 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261213T234321Z/lot-15s/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261213T234321Z/lot-15s/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261213T234321Z/lot-15s/cart_sessions` | 42 | 5.1 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261213T234321Z/lot-15s/orders_per_minute` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paniers/20261213T234321Z/lot-15s/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261213T234321Z/lot-30s/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261213T234321Z/lot-30s/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261213T234321Z/lot-30s/cart_sessions` | 22 | 5.6 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261213T234321Z/lot-30s/orders_per_minute` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paniers/20261213T234321Z/lot-30s/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261214T213026Z/lot-15s/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261214T213026Z/lot-15s/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261214T213026Z/lot-15s/cart_sessions` | 42 | 5.1 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261214T213026Z/lot-15s/orders_per_minute` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paniers/20261214T213026Z/lot-15s/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261214T213026Z/lot-30s/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261214T213026Z/lot-30s/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261214T213026Z/lot-30s/cart_sessions` | 22 | 5.6 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261214T213026Z/lot-30s/orders_per_minute` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paniers/20261214T213026Z/lot-30s/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T132208Z/lot-15s/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T132208Z/lot-15s/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T132208Z/lot-15s/cart_sessions` | 41 | 5.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T132208Z/lot-15s/orders_per_minute` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paniers/20261216T132208Z/lot-15s/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T132208Z/lot-30s/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T132208Z/lot-30s/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T132208Z/lot-30s/cart_sessions` | 24 | 5.5 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T132208Z/lot-30s/orders_per_minute` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paniers/20261216T132208Z/lot-30s/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T223801Z/lot-15s/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T223801Z/lot-15s/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T223801Z/lot-15s/cart_sessions` | 42 | 5.1 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T223801Z/lot-15s/orders_per_minute` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paniers/20261216T223801Z/lot-15s/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T223801Z/lot-30s/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T223801Z/lot-30s/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T223801Z/lot-30s/cart_sessions` | 22 | 5.6 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261216T223801Z/lot-30s/orders_per_minute` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paniers/20261216T223801Z/lot-30s/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261218T032316Z/lot-15s/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261218T032316Z/lot-15s/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261218T032316Z/lot-15s/cart_sessions` | 41 | 5.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261218T032316Z/lot-15s/orders_per_minute` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paniers/20261218T032316Z/lot-15s/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261218T032316Z/lot-30s/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261218T032316Z/lot-30s/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261218T032316Z/lot-30s/cart_sessions` | 1 | 31.0 Ko | compactée par son flux |
| `consumption/preuve-paniers/20261218T032316Z/lot-30s/orders_per_minute` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-paniers/20261218T032316Z/lot-30s/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-raw-staging/20261203T214420Z/orders_per_minute` | 1 | 4.2 Ko | compactée par son flux |
| `consumption/preuve-raw-staging/20261203T214835Z/orders_per_minute` | 1 | 4.2 Ko | compactée par son flux |
| `consumption/preuve-raw-staging/20261203T215228Z/orders_per_minute` | 1 | 4.3 Ko | compactée par son flux |
| `consumption/preuve-raw-staging/20261203T215658Z/orders_per_minute` | 1 | 4.4 Ko | compactée par son flux |
| `consumption/preuve-raw-staging/20261203T220057Z/orders_per_minute` | 1 | 4.4 Ko | compactée par son flux |
| `consumption/preuve-raw-staging/20261203T220451Z/orders_per_minute` | 1 | 4.5 Ko | compactée par son flux |
| `consumption/preuve-raw-staging/20261204T085729Z/orders_per_minute` | 0 | 0.0 Ko | sous le seuil |
| `consumption/preuve-raw-staging/20261204T092255Z/orders_per_minute` | 1 | 4.7 Ko | compactée par son flux |
| `consumption/preuve-raw-staging/20261204T092955Z/orders_per_minute` | 1 | 4.8 Ko | compactée par son flux |
| `consumption/preuve-raw-staging/20261213T220709Z/orders_per_minute` | 1 | 2.2 Ko | compactée par son flux |
| `consumption/preuve-raw-staging/20261213T222133Z/orders_per_minute` | 1 | 2.5 Ko | compactée par son flux |
| `consumption/preuve-raw-staging/20261216T122805Z/orders_per_minute` | 1 | 5.8 Ko | compactée par son flux |
| `consumption/preuve-raw-staging/20261217T224221Z/orders_per_minute` | 1 | 8.4 Ko | compactée par son flux |
| `consumption/preuve-raw-staging/20261217T232725Z/orders_per_minute` | 1 | 8.9 Ko | compactée par son flux |
| `consumption/preuve-replication/20261215T104639Z/orders_per_minute` | 22 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-replication/20261215T105757Z/orders_per_minute` | 32 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-replication/20261215T123335Z-defaut/orders_per_minute` | 31 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-replication/20261215T123335Z-delai-court/orders_per_minute` | 42 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-replication/20261215T161952Z-defaut/orders_per_minute` | 38 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-replication/20261215T161952Z-delai-court/orders_per_minute` | 15 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-replication/20261215T165256Z/orders_per_minute` | 41 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-replication/20261216T140426Z/orders_per_minute` | 41 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261213T152452Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261213T152452Z/alerts_stock` | 1 | 7.5 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261213T153132Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261213T153132Z/alerts_stock` | 1 | 8.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261213T184208Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261213T184208Z/alerts_stock` | 1 | 7.4 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261213T184208Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261214T001357Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261214T001357Z/alerts_stock` | 1 | 7.5 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261214T001357Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261214T001357Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261214T185623Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261214T185623Z/alerts_stock` | 1 | 7.6 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261214T185623Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261214T185623Z/warehouse_fill` | 11 | 4.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261214T211414Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261214T211414Z/alerts_stock` | 1 | 7.5 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261214T211414Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261214T211414Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261216T124836Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261216T124836Z/alerts_stock` | 1 | 8.4 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261216T124836Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261216T124836Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261216T144641Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261216T144641Z/alerts_stock` | 1 | 8.4 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261216T144641Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261216T144641Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261216T221652Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261216T221652Z/alerts_stock` | 1 | 8.3 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261216T221652Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261216T221652Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261218T023014Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261218T023014Z/alerts_stock` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261218T023014Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261218T023014Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261218T030303Z/alerts` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261218T030303Z/alerts_stock` | 1 | 8.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261218T030303Z/cart_sessions` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-stock-alertes/20261218T030303Z/warehouse_fill` | 0 | 0.0 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261203T095841Z-10s/orders_per_minute` | 1 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261203T095841Z-2s/orders_per_minute` | 1 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261203T124202Z-10s/orders_per_minute` | 15 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261203T124202Z-2s/orders_per_minute` | 7 | 1.8 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261203T124923Z-10s/orders_per_minute` | 16 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261203T124923Z-2s/orders_per_minute` | 5 | 1.8 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261214T220240Z-10s/orders_per_minute` | 14 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261214T220240Z-2s/orders_per_minute` | 11 | 1.7 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261215T004849Z-10s/orders_per_minute` | 13 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261215T004849Z-2s/orders_per_minute` | 14 | 1.7 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261216T134232Z-10s/orders_per_minute` | 15 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261216T134232Z-2s/orders_per_minute` | 12 | 1.7 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261216T223226Z-10s/orders_per_minute` | 14 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261216T223226Z-2s/orders_per_minute` | 13 | 1.7 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261217T225823Z-10s/orders_per_minute` | 13 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261217T225823Z-2s/orders_per_minute` | 35 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261217T232145Z-10s/orders_per_minute` | 13 | 1.6 Ko | compactée par son flux |
| `consumption/preuve-streaming/20261217T232145Z-2s/orders_per_minute` | 13 | 1.7 Ko | compactée par son flux |
| `consumption/preuve-streaming/diag-20261203T122224Z/orders_per_minute` | 1 | 1.5 Ko | compactée par son flux |
| `consumption/preuve-streaming/diag-20261203T122442Z/orders_per_minute` | 1 | 1.5 Ko | compactée par son flux |
| `consumption/preuve-streaming/diag-20261203T122704Z/orders_per_minute` | 1 | 1.5 Ko | sous le seuil |
| `consumption/preuve-streaming/diag-20261203T122904Z/orders_per_minute` | 31 | 1.6 Ko | compactée par son flux |
| `consumption/reco/aquasave_catalog` | 1 | 1.5 Ko | sous le seuil |
| `consumption/reco/aquasave_recommendations` | 1 | 5.0 Ko | sous le seuil |
| `consumption/reco/olist_evaluation` | 1 | 6.9 Ko | sous le seuil |
| `consumption/reco/olist_recommendations` | 1 | 1594.6 Ko | sous le seuil |
| `consumption/sales_daily` | 1 | 2.8 Ko | sous le seuil |
| `consumption/sales_daily_category` | 1 | 2.8 Ko | sous le seuil |
| `consumption/t09/20261130T151743Z/orders_per_minute` | 1 | 1.6 Ko | sous le seuil |
| `consumption/t09/20261130T155635Z/orders_per_minute` | 1 | 1.6 Ko | sous le seuil |
| `consumption/t09/20261203T125605Z/orders_per_minute` | 1 | 1.7 Ko | compactée par son flux |
| `consumption/t09/20261212T193016Z/orders_per_minute` | 1 | 2.3 Ko | compactée par son flux |
| `consumption/t09/20261214T184826Z/orders_per_minute` | 1 | 2.4 Ko | compactée par son flux |
| `consumption/t09/20261216T122515Z/orders_per_minute` | 1 | 2.4 Ko | compactée par son flux |
| `consumption/t09/20261217T223924Z/orders_per_minute` | 1 | 2.2 Ko | compactée par son flux |
| `consumption/warehouse_fill` | 1 | 26.0 Ko | compactée par son flux |
| `curated/events/order_items` | 3 | 330.9 Ko | sous le seuil |
| `curated/events/orders` | 3 | 367.1 Ko | sous le seuil |
| `curated/events/payments` | 1 | 272.1 Ko | sous le seuil |
| `curated/events/products` | 1 | 8.0 Ko | sous le seuil |
| `curated/events/quarantine` | 2 | 4.2 Ko | sous le seuil |
| `curated/events/stock_movements` | 1 | 3416.0 Ko | sous le seuil |
| `curated/events/warehouse_states` | 1 | 867.1 Ko | sous le seuil |
| `curated/olist/orders` | 3 | 6052.0 Ko | sous le seuil |
| `curated/olist/products` | 3 | 465.5 Ko | sous le seuil |
| `curated/olist/sales` | 3 | 2975.5 Ko | sous le seuil |
| `curated/preuve-curated-events/20261213T220208Z/order_items` | 1 | 45.9 Ko | sous le seuil |
| `curated/preuve-curated-events/20261213T220208Z/orders` | 1 | 68.8 Ko | sous le seuil |
| `curated/preuve-curated-events/20261213T220208Z/payments` | 1 | 46.3 Ko | sous le seuil |
| `curated/preuve-curated-events/20261213T220208Z/quarantine` | 4 | 8.5 Ko | sous le seuil |
| `curated/preuve-curated-events/20261213T220208Z/stock_movements` | 2 | 37.2 Ko | sous le seuil |
| `curated/preuve-curated-events/20261213T220208Z/warehouse_states` | 1 | 17.8 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T123046Z/order_items` | 1 | 46.7 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T123046Z/orders` | 1 | 68.0 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T123046Z/payments` | 1 | 45.7 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T123046Z/products` | 1 | 3.8 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T123046Z/quarantine` | 4 | 9.3 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T123046Z/stock_movements` | 2 | 37.7 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T123046Z/warehouse_states` | 2 | 10.2 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T161147Z/order_items` | 1 | 46.9 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T161147Z/orders` | 1 | 67.5 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T161147Z/payments` | 1 | 45.1 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T161147Z/products` | 1 | 3.8 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T161147Z/quarantine` | 4 | 9.3 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T161147Z/stock_movements` | 1 | 70.9 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T161147Z/warehouse_states` | 2 | 10.5 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T181321Z/order_items` | 1 | 47.2 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T181321Z/orders` | 1 | 68.0 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T181321Z/payments` | 1 | 45.8 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T181321Z/products` | 1 | 8.2 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T181321Z/quarantine` | 4 | 9.3 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T181321Z/stock_movements` | 2 | 37.8 Ko | sous le seuil |
| `curated/preuve-curated-events/20261216T181321Z/warehouse_states` | 2 | 10.4 Ko | sous le seuil |
| `raw/kafka_events` | 24 | 1308.2 Ko | compactée par son flux |
| `raw/preuve-curated-events/20261213T220011Z/kafka_events` | 2 | 54.5 Ko | compactée par son flux |
| `raw/preuve-curated-events/20261213T220208Z/kafka_events` | 20 | 46.0 Ko | compactée par son flux |
| `raw/preuve-curated-events/20261216T123046Z/kafka_events` | 18 | 51.3 Ko | compactée par son flux |
| `raw/preuve-curated-events/20261216T161147Z/kafka_events` | 24 | 39.2 Ko | compactée par son flux |
| `raw/preuve-curated-events/20261216T181321Z/kafka_events` | 20 | 46.5 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261203T214420Z/kafka_events` | 6 | 1846.4 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261203T214835Z/kafka_events` | 6 | 1921.8 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261203T215228Z/kafka_events` | 6 | 3797.2 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261203T215658Z/kafka_events` | 6 | 2084.6 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261203T220057Z/kafka_events` | 7 | 1857.5 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261203T220451Z/kafka_events` | 6 | 4298.6 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261204T085729Z/kafka_events` | 17 | 823.6 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261204T092255Z/kafka_events` | 8 | 1862.7 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261204T092955Z/kafka_events` | 9 | 1709.0 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261213T220709Z/kafka_events` | 6 | 3678.0 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261213T222133Z/kafka_events` | 7 | 3258.0 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261216T122805Z/kafka_events` | 14 | 5059.8 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261217T224221Z/kafka_events` | 24 | 4664.5 Ko | compactée par son flux |
| `raw/preuve-raw-staging/20261217T232725Z/kafka_events` | 23 | 4910.9 Ko | compactée par son flux |
| `staging/catalog_products` | 1 | 8.8 Ko | sous le seuil |
| `staging/events` | 1 | 32573.5 Ko | compactée par son flux |
| `staging/olist/_bilan` | 2 | 5.3 Ko | sous le seuil |
| `staging/olist/_quarantine` | 3 | 3.8 Ko | sous le seuil |
| `staging/olist/categories` | 3 | 3.4 Ko | sous le seuil |
| `staging/olist/customers` | 3 | 3438.7 Ko | sous le seuil |
| `staging/olist/geolocation` | 3 | 4667.2 Ko | sous le seuil |
| `staging/olist/order_items` | 3 | 2452.7 Ko | sous le seuil |
| `staging/olist/orders` | 3 | 3559.2 Ko | sous le seuil |
| `staging/olist/payments` | 3 | 1231.9 Ko | sous le seuil |
| `staging/olist/products` | 3 | 455.2 Ko | sous le seuil |
| `staging/olist/reviews` | 3 | 3159.8 Ko | sous le seuil |
| `staging/olist/sellers` | 3 | 47.0 Ko | sous le seuil |
| `staging/preuve-curated-events/20261213T220011Z/events` | 0 | 0.0 Ko | compactée par son flux |
| `staging/preuve-curated-events/20261213T220011Z/quarantine_events` | 0 | 0.0 Ko | compactée par son flux |
| `staging/preuve-curated-events/20261213T220208Z/events` | 4 | 175.5 Ko | compactée par son flux |
| `staging/preuve-curated-events/20261213T220208Z/quarantine_events` | 7 | 3.9 Ko | compactée par son flux |
| `staging/preuve-curated-events/20261216T123046Z/events` | 4 | 178.8 Ko | compactée par son flux |
| `staging/preuve-curated-events/20261216T123046Z/quarantine_events` | 4 | 4.4 Ko | compactée par son flux |
| `staging/preuve-curated-events/20261216T161147Z/events` | 4 | 177.5 Ko | compactée par son flux |
| `staging/preuve-curated-events/20261216T161147Z/quarantine_events` | 7 | 4.1 Ko | compactée par son flux |
| `staging/preuve-curated-events/20261216T181321Z/events` | 4 | 177.8 Ko | compactée par son flux |
| `staging/preuve-curated-events/20261216T181321Z/quarantine_events` | 4 | 4.3 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261203T214420Z/events` | 1 | 10006.0 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261203T214420Z/quarantine_events` | 1 | 21.5 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261203T214835Z/events` | 1 | 10398.0 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261203T214835Z/quarantine_events` | 1 | 33.9 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261203T215228Z/events` | 1 | 10791.4 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261203T215228Z/quarantine_events` | 1 | 48.1 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261203T215658Z/events` | 1 | 11241.5 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261203T215658Z/quarantine_events` | 1 | 57.9 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261203T220057Z/events` | 1 | 11633.6 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261203T220057Z/quarantine_events` | 1 | 70.6 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261203T220451Z/events` | 1 | 11983.7 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261203T220451Z/quarantine_events` | 1 | 85.8 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261204T092255Z/events` | 1 | 13173.5 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261204T092255Z/quarantine_events` | 1 | 95.1 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261204T092955Z/events` | 1 | 13550.3 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261204T092955Z/quarantine_events` | 1 | 107.4 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261213T220709Z/events` | 1 | 25760.9 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261213T220709Z/quarantine_events` | 1 | 7.5 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261213T222133Z/events` | 1 | 26418.2 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261213T222133Z/quarantine_events` | 1 | 20.0 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261216T122805Z/events` | 2 | 40343.9 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261216T122805Z/quarantine_events` | 1 | 32.1 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261217T224221Z/events` | 0 | 0.0 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261217T224221Z/quarantine_events` | 0 | 0.0 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261217T232725Z/events` | 5 | 26883.3 Ko | compactée par son flux |
| `staging/preuve-raw-staging/20261217T232725Z/quarantine_events` | 1 | 67.9 Ko | compactée par son flux |
| `staging/quarantine_catalog` | 0 | 0.0 Ko | sous le seuil |
| `staging/quarantine_events` | 1 | 29.4 Ko | compactée par son flux |

## VACUUM (rétention de 7 jours)

Les fichiers non référencés restent sur le disque tant qu'une version de moins de 7 jours peut en avoir besoin.

| Table | Non référencés | Supprimés |
|---|---|---|
| `consumption/alerts` | 72 (0.24 Mo) | 0 (0.00 Mo) |
| `consumption/alerts_stock` | 482 (2.67 Mo) | 0 (0.00 Mo) |
| `consumption/cart_sessions` | 70 (1.41 Mo) | 0 (0.00 Mo) |
| `consumption/data_catalog` | 105 (1.60 Mo) | 79 (0.76 Mo) |
| `consumption/features/aquasave_embeddings` | 30 (1.31 Mo) | 0 (0.00 Mo) |
| `consumption/features/aquasave_products` | 30 (0.12 Mo) | 0 (0.00 Mo) |
| `consumption/features/olist_copurchase` | 4 (2.26 Mo) | 3 (1.70 Mo) |
| `consumption/features/olist_products` | 4 (25.62 Mo) | 3 (19.22 Mo) |
| `consumption/olist_quality` | 49 (0.12 Mo) | 49 (0.12 Mo) |
| `consumption/olist_sales_daily` | 4 (1.01 Mo) | 3 (0.76 Mo) |
| `consumption/orders_per_minute` | 2714 (15.25 Mo) | 0 (0.00 Mo) |
| `consumption/payment_failures` | 740 (6.38 Mo) | 0 (0.00 Mo) |
| `consumption/payment_peaks` | 1063 (4.41 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261203T092726Z/alerts` | 4 (0.01 Mo) | 4 (0.01 Mo) |
| `consumption/preuve-alertes/20261204T001329Z/alerts` | 4 (0.01 Mo) | 4 (0.01 Mo) |
| `consumption/preuve-alertes/20261204T091655Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261213T183642Z/alerts` | 3 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261213T183642Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261213T183642Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261214T000827Z/alerts` | 3 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261214T000827Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261214T000827Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261214T000827Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261214T185110Z/alerts` | 4 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261214T185110Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261214T185110Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261214T185110Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T133721Z/alerts` | 4 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T133721Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T133721Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T133721Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T144131Z/alerts` | 3 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T144131Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T144131Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T144131Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T190010Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T190010Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T190010Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T190010Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T191634Z/alerts` | 2 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T191634Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T191634Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261216T191634Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261218T022501Z/alerts` | 2 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261218T022501Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261218T022501Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-alertes/20261218T022501Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-curated-events/20261213T220011Z/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-curated-events/20261213T220208Z/orders_per_minute` | 26 (0.02 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-curated-events/20261213T220208Z/sales_daily` | 1 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-curated-events/20261216T123046Z/orders_per_minute` | 25 (0.02 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-curated-events/20261216T123046Z/sales_daily` | 2 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-curated-events/20261216T123046Z/sales_daily_category` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-curated-events/20261216T161147Z/orders_per_minute` | 27 (0.02 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-curated-events/20261216T161147Z/sales_daily` | 1 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-curated-events/20261216T161147Z/sales_daily_category` | 1 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-curated-events/20261216T181321Z/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-curated-events/20261216T181321Z/sales_daily` | 1 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-curated-events/20261216T181321Z/sales_daily_category` | 1 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261213T181555Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261213T181555Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261213T181555Z/warehouse_fill` | 622 (2.63 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261213T182618Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261213T182618Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261213T182618Z/warehouse_fill` | 617 (2.52 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261214T002006Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261214T002006Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261214T002006Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261214T002006Z/warehouse_fill` | 651 (2.72 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261214T191642Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261214T191642Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261214T191642Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261214T191642Z/warehouse_fill` | 51 (0.19 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261214T212012Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261214T212012Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261214T212012Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261214T212012Z/warehouse_fill` | 671 (2.82 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261216T125435Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261216T125435Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261216T125435Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261216T125435Z/warehouse_fill` | 623 (2.81 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261216T222251Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261216T222251Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261216T222251Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261216T222251Z/warehouse_fill` | 622 (2.83 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261218T031203Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261218T031203Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261218T031203Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-entrepots/20261218T031203Z/warehouse_fill` | 615 (2.61 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-lag/20261204T101907Z-p12-2s/orders_per_minute` | 10 (0.01 Mo) | 10 (0.01 Mo) |
| `consumption/preuve-lag/20261204T101907Z-p3-10s/orders_per_minute` | 5 (0.00 Mo) | 5 (0.00 Mo) |
| `consumption/preuve-lag/20261204T101907Z-p3-2s/orders_per_minute` | 43 (0.03 Mo) | 43 (0.03 Mo) |
| `consumption/preuve-lag/20261204T102815Z-p12-2s/orders_per_minute` | 12 (0.01 Mo) | 12 (0.01 Mo) |
| `consumption/preuve-lag/20261204T102815Z-p3-10s/orders_per_minute` | 12 (0.01 Mo) | 12 (0.01 Mo) |
| `consumption/preuve-lag/20261204T102815Z-p3-2s/orders_per_minute` | 30 (0.02 Mo) | 30 (0.02 Mo) |
| `consumption/preuve-lag/20261212T211452Z-p12-2s/orders_per_minute` | 25 (0.02 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-lag/20261212T211452Z-p3-10s/orders_per_minute` | 6 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-lag/20261212T211452Z-p3-2s/orders_per_minute` | 41 (0.03 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-lag/20261214T220810Z-p12-2s/orders_per_minute` | 42 (0.03 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-lag/20261214T220810Z-p3-10s/orders_per_minute` | 11 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-lag/20261214T220810Z-p3-2s/orders_per_minute` | 12 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-lag/20261216T134805Z-p12-2s/orders_per_minute` | 43 (0.03 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-lag/20261216T134805Z-p3-10s/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-lag/20261216T134805Z-p3-2s/orders_per_minute` | 29 (0.02 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-lag/20261217T230527Z-p12-2s/orders_per_minute` | 28 (0.02 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-lag/20261217T230527Z-p3-10s/orders_per_minute` | 7 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-lag/20261217T230527Z-p3-2s/orders_per_minute` | 42 (0.03 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261213T223739Z/lot-2000ms/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261213T223739Z/lot-2000ms/payment_failures` | 241 (1.03 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261213T223739Z/lot-2000ms/payment_peaks` | 160 (0.32 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261213T223739Z/lot-500ms/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261213T223739Z/lot-500ms/payment_failures` | 295 (1.98 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261213T223739Z/lot-500ms/payment_peaks` | 211 (0.56 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T141043Z/leviers-1000ms/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T141043Z/leviers-1000ms/payment_failures` | 24 (0.03 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T141043Z/leviers-1000ms/payment_peaks` | 52 (0.05 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T141043Z/leviers-2000ms/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T141043Z/leviers-2000ms/payment_failures` | 18 (0.03 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T141043Z/leviers-2000ms/payment_peaks` | 27 (0.03 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T141043Z/leviers-500ms/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T141043Z/leviers-500ms/payment_failures` | 173 (1.24 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T141043Z/leviers-500ms/payment_peaks` | 109 (0.27 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T141043Z/ref-2000ms/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T141043Z/ref-2000ms/payment_failures` | 168 (0.76 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T141043Z/ref-2000ms/payment_peaks` | 112 (0.19 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T155708Z/leviers-1000ms/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T155708Z/leviers-1000ms/payment_failures` | 270 (1.05 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T155708Z/leviers-1000ms/payment_peaks` | 43 (0.04 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T155708Z/leviers-2000ms/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T155708Z/leviers-2000ms/payment_failures` | 232 (1.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T155708Z/leviers-2000ms/payment_peaks` | 65 (0.07 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T155708Z/leviers-500ms/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T155708Z/leviers-500ms/payment_failures` | 336 (2.26 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T155708Z/leviers-500ms/payment_peaks` | 312 (0.73 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T155708Z/ref-2000ms/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T155708Z/ref-2000ms/payment_failures` | 241 (1.02 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T155708Z/ref-2000ms/payment_peaks` | 189 (0.35 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/consommateur-arret/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/consommateur-arret/payment_failures` | 380 (2.25 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/consommateur-arret/payment_peaks` | 229 (0.57 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/consommateur-arret/spark/payment_failures` | 295 (2.08 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/consommateur/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/consommateur/payment_failures` | 360 (2.04 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/consommateur/payment_peaks` | 190 (0.35 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/consommateur/spark/payment_failures` | 246 (1.04 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/spark-leviers/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/spark-leviers/payment_failures` | 235 (1.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/spark-leviers/payment_peaks` | 87 (0.09 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/spark-ref/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/spark-ref/payment_failures` | 249 (1.04 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T165804Z/spark-ref/payment_peaks` | 204 (0.36 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T174421Z/arret-brutal/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T174421Z/arret-brutal/payment_failures` | 380 (2.22 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T174421Z/arret-brutal/payment_peaks` | 232 (0.62 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T174421Z/sans-arret/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T174421Z/sans-arret/payment_failures` | 360 (2.04 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T174421Z/sans-arret/payment_peaks` | 139 (0.30 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T182427Z/panne-longue/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T182427Z/panne-longue/payment_failures` | 400 (2.47 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T182427Z/panne-longue/payment_peaks` | 126 (0.39 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T183019Z/arret-brutal/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T183019Z/arret-brutal/payment_failures` | 380 (2.25 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T183019Z/arret-brutal/payment_peaks` | 238 (0.62 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T183019Z/panne-longue/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T183019Z/panne-longue/payment_failures` | 400 (2.49 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T183019Z/panne-longue/payment_peaks` | 176 (0.46 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T183019Z/sans-arret/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T183019Z/sans-arret/payment_failures` | 360 (2.04 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261214T183019Z/sans-arret/payment_peaks` | 170 (0.33 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T130427Z/arret-brutal/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T130427Z/arret-brutal/payment_failures` | 260 (1.47 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T130427Z/arret-brutal/payment_peaks` | 213 (0.63 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T130427Z/panne-longue/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T130427Z/panne-longue/payment_failures` | 60 (0.34 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T130427Z/panne-longue/payment_peaks` | 169 (0.45 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T130427Z/sans-arret/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T130427Z/sans-arret/payment_failures` | 260 (1.45 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T130427Z/sans-arret/payment_peaks` | 161 (0.35 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T225320Z/arret-brutal/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T225320Z/arret-brutal/payment_failures` | 260 (1.47 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T225320Z/arret-brutal/payment_peaks` | 277 (0.72 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T225320Z/panne-longue/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T225320Z/panne-longue/payment_failures` | 60 (0.34 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T225320Z/panne-longue/payment_peaks` | 184 (0.46 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T225320Z/sans-arret/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T225320Z/sans-arret/payment_failures` | 260 (1.46 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261216T225320Z/sans-arret/payment_peaks` | 199 (0.39 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261218T033808Z/arret-brutal/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261218T033808Z/arret-brutal/payment_failures` | 260 (1.47 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261218T033808Z/arret-brutal/payment_peaks` | 230 (0.56 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261218T033808Z/panne-longue/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261218T033808Z/panne-longue/payment_failures` | 60 (0.34 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261218T033808Z/panne-longue/payment_peaks` | 117 (0.30 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261218T033808Z/sans-arret/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261218T033808Z/sans-arret/payment_failures` | 260 (1.45 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/20261218T033808Z/sans-arret/payment_peaks` | 160 (0.35 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/essai-a3-20261214T162738Z/payment_failures` | 521 (2.48 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/essai-a3-20261214T164103Z/payment_failures` | 80 (0.45 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/essai-a3-20261214T164315Z/payment_failures` | 160 (0.92 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paiements/essai-a33-20261214T173518Z/payment_failures` | 100 (2.90 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261213T234321Z/lot-15s/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261213T234321Z/lot-15s/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261213T234321Z/lot-15s/cart_sessions` | 3 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261213T234321Z/lot-15s/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261213T234321Z/lot-15s/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261213T234321Z/lot-30s/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261213T234321Z/lot-30s/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261213T234321Z/lot-30s/cart_sessions` | 3 (0.02 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261213T234321Z/lot-30s/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261213T234321Z/lot-30s/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261214T213026Z/lot-15s/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261214T213026Z/lot-15s/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261214T213026Z/lot-15s/cart_sessions` | 3 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261214T213026Z/lot-15s/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261214T213026Z/lot-15s/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261214T213026Z/lot-30s/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261214T213026Z/lot-30s/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261214T213026Z/lot-30s/cart_sessions` | 3 (0.02 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261214T213026Z/lot-30s/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261214T213026Z/lot-30s/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T132208Z/lot-15s/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T132208Z/lot-15s/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T132208Z/lot-15s/cart_sessions` | 2 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T132208Z/lot-15s/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T132208Z/lot-15s/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T132208Z/lot-30s/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T132208Z/lot-30s/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T132208Z/lot-30s/cart_sessions` | 3 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T132208Z/lot-30s/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T132208Z/lot-30s/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T223801Z/lot-15s/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T223801Z/lot-15s/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T223801Z/lot-15s/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T223801Z/lot-15s/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T223801Z/lot-15s/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T223801Z/lot-30s/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T223801Z/lot-30s/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T223801Z/lot-30s/cart_sessions` | 3 (0.02 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T223801Z/lot-30s/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261216T223801Z/lot-30s/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261218T032316Z/lot-15s/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261218T032316Z/lot-15s/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261218T032316Z/lot-15s/cart_sessions` | 2 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261218T032316Z/lot-15s/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261218T032316Z/lot-15s/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261218T032316Z/lot-30s/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261218T032316Z/lot-30s/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261218T032316Z/lot-30s/cart_sessions` | 34 (0.29 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261218T032316Z/lot-30s/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-paniers/20261218T032316Z/lot-30s/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-raw-staging/20261203T214420Z/orders_per_minute` | 24 (0.04 Mo) | 24 (0.04 Mo) |
| `consumption/preuve-raw-staging/20261203T214835Z/orders_per_minute` | 17 (0.04 Mo) | 17 (0.04 Mo) |
| `consumption/preuve-raw-staging/20261203T215228Z/orders_per_minute` | 24 (0.04 Mo) | 24 (0.04 Mo) |
| `consumption/preuve-raw-staging/20261203T215658Z/orders_per_minute` | 28 (0.05 Mo) | 28 (0.05 Mo) |
| `consumption/preuve-raw-staging/20261203T220057Z/orders_per_minute` | 27 (0.05 Mo) | 27 (0.05 Mo) |
| `consumption/preuve-raw-staging/20261203T220451Z/orders_per_minute` | 26 (0.04 Mo) | 26 (0.04 Mo) |
| `consumption/preuve-raw-staging/20261204T085729Z/orders_per_minute` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-raw-staging/20261204T092255Z/orders_per_minute` | 16 (0.03 Mo) | 16 (0.03 Mo) |
| `consumption/preuve-raw-staging/20261204T092955Z/orders_per_minute` | 21 (0.04 Mo) | 21 (0.04 Mo) |
| `consumption/preuve-raw-staging/20261213T220709Z/orders_per_minute` | 3 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-raw-staging/20261213T222133Z/orders_per_minute` | 48 (0.07 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-raw-staging/20261216T122805Z/orders_per_minute` | 57 (0.13 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-raw-staging/20261217T224221Z/orders_per_minute` | 19 (0.06 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-raw-staging/20261217T232725Z/orders_per_minute` | 31 (0.08 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-replication/20261215T104639Z/orders_per_minute` | 10 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-replication/20261215T105757Z/orders_per_minute` | 17 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-replication/20261215T123335Z-defaut/orders_per_minute` | 23 (0.02 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-replication/20261215T123335Z-delai-court/orders_per_minute` | 21 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-replication/20261215T161952Z-defaut/orders_per_minute` | 38 (0.03 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-replication/20261215T161952Z-delai-court/orders_per_minute` | 15 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-replication/20261215T165256Z/orders_per_minute` | 6 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-replication/20261216T140426Z/orders_per_minute` | 21 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261213T152452Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261213T152452Z/alerts_stock` | 276 (0.98 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261213T153132Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261213T153132Z/alerts_stock` | 325 (1.16 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261213T184208Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261213T184208Z/alerts_stock` | 251 (0.94 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261213T184208Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261214T001357Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261214T001357Z/alerts_stock` | 260 (0.97 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261214T001357Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261214T001357Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261214T185623Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261214T185623Z/alerts_stock` | 278 (0.99 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261214T185623Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261214T185623Z/warehouse_fill` | 51 (0.19 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261214T211414Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261214T211414Z/alerts_stock` | 295 (1.05 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261214T211414Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261214T211414Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261216T124836Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261216T124836Z/alerts_stock` | 285 (1.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261216T124836Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261216T124836Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261216T144641Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261216T144641Z/alerts_stock` | 291 (1.04 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261216T144641Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261216T144641Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261216T221652Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261216T221652Z/alerts_stock` | 275 (0.99 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261216T221652Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261216T221652Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261218T023014Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261218T023014Z/alerts_stock` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261218T023014Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261218T023014Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261218T030303Z/alerts` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261218T030303Z/alerts_stock` | 257 (0.91 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261218T030303Z/cart_sessions` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-stock-alertes/20261218T030303Z/warehouse_fill` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-streaming/20261203T095841Z-10s/orders_per_minute` | 12 (0.02 Mo) | 12 (0.02 Mo) |
| `consumption/preuve-streaming/20261203T095841Z-2s/orders_per_minute` | 29 (0.05 Mo) | 29 (0.05 Mo) |
| `consumption/preuve-streaming/20261203T124202Z-10s/orders_per_minute` | 8 (0.01 Mo) | 8 (0.01 Mo) |
| `consumption/preuve-streaming/20261203T124202Z-2s/orders_per_minute` | 78 (0.10 Mo) | 78 (0.10 Mo) |
| `consumption/preuve-streaming/20261203T124923Z-10s/orders_per_minute` | 7 (0.00 Mo) | 7 (0.00 Mo) |
| `consumption/preuve-streaming/20261203T124923Z-2s/orders_per_minute` | 68 (0.09 Mo) | 68 (0.09 Mo) |
| `consumption/preuve-streaming/20261214T220240Z-10s/orders_per_minute` | 12 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-streaming/20261214T220240Z-2s/orders_per_minute` | 105 (0.12 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-streaming/20261215T004849Z-10s/orders_per_minute` | 13 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-streaming/20261215T004849Z-2s/orders_per_minute` | 111 (0.12 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-streaming/20261216T134232Z-10s/orders_per_minute` | 5 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-streaming/20261216T134232Z-2s/orders_per_minute` | 111 (0.12 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-streaming/20261216T223226Z-10s/orders_per_minute` | 13 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-streaming/20261216T223226Z-2s/orders_per_minute` | 99 (0.12 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-streaming/20261217T225823Z-10s/orders_per_minute` | 7 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-streaming/20261217T225823Z-2s/orders_per_minute` | 15 (0.01 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-streaming/20261217T232145Z-10s/orders_per_minute` | 6 (0.00 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-streaming/20261217T232145Z-2s/orders_per_minute` | 111 (0.12 Mo) | 0 (0.00 Mo) |
| `consumption/preuve-streaming/diag-20261203T122224Z/orders_per_minute` | 17 (0.03 Mo) | 17 (0.03 Mo) |
| `consumption/preuve-streaming/diag-20261203T122442Z/orders_per_minute` | 12 (0.02 Mo) | 12 (0.02 Mo) |
| `consumption/preuve-streaming/diag-20261203T122704Z/orders_per_minute` | 16 (0.03 Mo) | 16 (0.03 Mo) |
| `consumption/preuve-streaming/diag-20261203T122904Z/orders_per_minute` | 19 (0.01 Mo) | 19 (0.01 Mo) |
| `consumption/reco/aquasave_catalog` | 30 (0.04 Mo) | 0 (0.00 Mo) |
| `consumption/reco/aquasave_recommendations` | 30 (0.15 Mo) | 0 (0.00 Mo) |
| `consumption/reco/olist_evaluation` | 3 (0.02 Mo) | 2 (0.01 Mo) |
| `consumption/reco/olist_recommendations` | 3 (4.78 Mo) | 2 (3.19 Mo) |
| `consumption/sales_daily` | 32 (0.08 Mo) | 0 (0.00 Mo) |
| `consumption/sales_daily_category` | 31 (0.08 Mo) | 0 (0.00 Mo) |
| `consumption/t09/20261130T151743Z/orders_per_minute` | 11 (0.02 Mo) | 11 (0.02 Mo) |
| `consumption/t09/20261130T155635Z/orders_per_minute` | 11 (0.02 Mo) | 11 (0.02 Mo) |
| `consumption/t09/20261203T125605Z/orders_per_minute` | 25 (0.03 Mo) | 25 (0.03 Mo) |
| `consumption/t09/20261212T193016Z/orders_per_minute` | 109 (0.15 Mo) | 0 (0.00 Mo) |
| `consumption/t09/20261214T184826Z/orders_per_minute` | 93 (0.15 Mo) | 0 (0.00 Mo) |
| `consumption/t09/20261216T122515Z/orders_per_minute` | 105 (0.16 Mo) | 0 (0.00 Mo) |
| `consumption/t09/20261217T223924Z/orders_per_minute` | 76 (0.11 Mo) | 0 (0.00 Mo) |
| `consumption/warehouse_fill` | 962 (6.79 Mo) | 0 (0.00 Mo) |
| `curated/events/order_items` | 50 (16.93 Mo) | 0 (0.00 Mo) |
| `curated/events/orders` | 52 (18.88 Mo) | 0 (0.00 Mo) |
| `curated/events/payments` | 32 (6.36 Mo) | 0 (0.00 Mo) |
| `curated/events/products` | 31 (0.25 Mo) | 0 (0.00 Mo) |
| `curated/events/quarantine` | 88 (9.36 Mo) | 0 (0.00 Mo) |
| `curated/events/stock_movements` | 98 (91.08 Mo) | 0 (0.00 Mo) |
| `curated/events/warehouse_states` | 98 (23.53 Mo) | 0 (0.00 Mo) |
| `curated/olist/orders` | 3 (18.16 Mo) | 3 (18.16 Mo) |
| `curated/olist/products` | 3 (1.40 Mo) | 3 (1.40 Mo) |
| `curated/olist/sales` | 3 (8.93 Mo) | 3 (8.93 Mo) |
| `curated/preuve-curated-events/20261213T220208Z/order_items` | 1 (0.05 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261213T220208Z/orders` | 1 (0.07 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261213T220208Z/payments` | 1 (0.05 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261213T220208Z/quarantine` | 4 (0.03 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261213T220208Z/stock_movements` | 4 (0.08 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261213T220208Z/warehouse_states` | 3 (0.02 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T123046Z/order_items` | 2 (0.09 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T123046Z/orders` | 2 (0.14 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T123046Z/payments` | 2 (0.09 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T123046Z/products` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T123046Z/quarantine` | 8 (0.07 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T123046Z/stock_movements` | 7 (0.15 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T123046Z/warehouse_states` | 7 (0.04 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T161147Z/order_items` | 1 (0.05 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T161147Z/orders` | 1 (0.07 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T161147Z/payments` | 1 (0.05 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T161147Z/products` | 1 (0.00 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T161147Z/quarantine` | 4 (0.04 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T161147Z/stock_movements` | 3 (0.07 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T161147Z/warehouse_states` | 4 (0.02 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T181321Z/order_items` | 1 (0.05 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T181321Z/orders` | 1 (0.07 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T181321Z/payments` | 1 (0.05 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T181321Z/products` | 1 (0.01 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T181321Z/quarantine` | 4 (0.04 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T181321Z/stock_movements` | 4 (0.08 Mo) | 0 (0.00 Mo) |
| `curated/preuve-curated-events/20261216T181321Z/warehouse_states` | 4 (0.02 Mo) | 0 (0.00 Mo) |
| `raw/kafka_events` | 1411 (253.14 Mo) | 0 (0.00 Mo) |
| `raw/preuve-curated-events/20261213T220011Z/kafka_events` | 6 (0.12 Mo) | 0 (0.00 Mo) |
| `raw/preuve-curated-events/20261213T220208Z/kafka_events` | 15 (0.21 Mo) | 0 (0.00 Mo) |
| `raw/preuve-curated-events/20261216T123046Z/kafka_events` | 14 (0.50 Mo) | 0 (0.00 Mo) |
| `raw/preuve-curated-events/20261216T161147Z/kafka_events` | 14 (0.34 Mo) | 0 (0.00 Mo) |
| `raw/preuve-curated-events/20261216T181321Z/kafka_events` | 14 (0.49 Mo) | 0 (0.00 Mo) |
| `raw/preuve-raw-staging/20261203T214420Z/kafka_events` | 20 (22.38 Mo) | 20 (22.38 Mo) |
| `raw/preuve-raw-staging/20261203T214835Z/kafka_events` | 22 (23.48 Mo) | 22 (23.48 Mo) |
| `raw/preuve-raw-staging/20261203T215228Z/kafka_events` | 40 (47.90 Mo) | 40 (47.90 Mo) |
| `raw/preuve-raw-staging/20261203T215658Z/kafka_events` | 26 (33.76 Mo) | 26 (33.76 Mo) |
| `raw/preuve-raw-staging/20261203T220057Z/kafka_events` | 27 (35.75 Mo) | 27 (35.75 Mo) |
| `raw/preuve-raw-staging/20261203T220451Z/kafka_events` | 40 (55.28 Mo) | 40 (55.28 Mo) |
| `raw/preuve-raw-staging/20261204T085729Z/kafka_events` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `raw/preuve-raw-staging/20261204T092255Z/kafka_events` | 22 (15.87 Mo) | 22 (15.87 Mo) |
| `raw/preuve-raw-staging/20261204T092955Z/kafka_events` | 22 (16.85 Mo) | 22 (16.85 Mo) |
| `raw/preuve-raw-staging/20261213T220709Z/kafka_events` | 18 (22.11 Mo) | 0 (0.00 Mo) |
| `raw/preuve-raw-staging/20261213T222133Z/kafka_events` | 29 (27.42 Mo) | 0 (0.00 Mo) |
| `raw/preuve-raw-staging/20261216T122805Z/kafka_events` | 49 (72.77 Mo) | 0 (0.00 Mo) |
| `raw/preuve-raw-staging/20261217T224221Z/kafka_events` | 166 (178.99 Mo) | 0 (0.00 Mo) |
| `raw/preuve-raw-staging/20261217T232725Z/kafka_events` | 77 (126.62 Mo) | 0 (0.00 Mo) |
| `staging/catalog_products` | 32 (0.27 Mo) | 0 (0.00 Mo) |
| `staging/events` | 428 (4280.51 Mo) | 0 (0.00 Mo) |
| `staging/olist/_bilan` | 21 (0.08 Mo) | 21 (0.08 Mo) |
| `staging/olist/_quarantine` | 21 (0.06 Mo) | 21 (0.06 Mo) |
| `staging/olist/categories` | 15 (0.05 Mo) | 15 (0.05 Mo) |
| `staging/olist/customers` | 15 (51.58 Mo) | 15 (51.58 Mo) |
| `staging/olist/geolocation` | 15 (70.01 Mo) | 15 (70.01 Mo) |
| `staging/olist/order_items` | 15 (36.79 Mo) | 15 (36.79 Mo) |
| `staging/olist/orders` | 15 (53.39 Mo) | 15 (53.39 Mo) |
| `staging/olist/payments` | 15 (18.48 Mo) | 15 (18.48 Mo) |
| `staging/olist/products` | 15 (6.83 Mo) | 15 (6.83 Mo) |
| `staging/olist/reviews` | 15 (47.39 Mo) | 15 (47.39 Mo) |
| `staging/olist/sellers` | 15 (0.71 Mo) | 15 (0.71 Mo) |
| `staging/preuve-curated-events/20261213T220011Z/events` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `staging/preuve-curated-events/20261213T220011Z/quarantine_events` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `staging/preuve-curated-events/20261213T220208Z/events` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `staging/preuve-curated-events/20261213T220208Z/quarantine_events` | 1 (0.00 Mo) | 0 (0.00 Mo) |
| `staging/preuve-curated-events/20261216T123046Z/events` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `staging/preuve-curated-events/20261216T123046Z/quarantine_events` | 5 (0.01 Mo) | 0 (0.00 Mo) |
| `staging/preuve-curated-events/20261216T161147Z/events` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `staging/preuve-curated-events/20261216T161147Z/quarantine_events` | 5 (0.01 Mo) | 0 (0.00 Mo) |
| `staging/preuve-curated-events/20261216T181321Z/events` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `staging/preuve-curated-events/20261216T181321Z/quarantine_events` | 5 (0.01 Mo) | 0 (0.00 Mo) |
| `staging/preuve-raw-staging/20261203T214420Z/events` | 7 (29.77 Mo) | 7 (29.77 Mo) |
| `staging/preuve-raw-staging/20261203T214420Z/quarantine_events` | 12 (0.08 Mo) | 12 (0.08 Mo) |
| `staging/preuve-raw-staging/20261203T214835Z/events` | 7 (30.74 Mo) | 7 (30.74 Mo) |
| `staging/preuve-raw-staging/20261203T214835Z/quarantine_events` | 13 (0.11 Mo) | 13 (0.11 Mo) |
| `staging/preuve-raw-staging/20261203T215228Z/events` | 10 (32.16 Mo) | 10 (32.16 Mo) |
| `staging/preuve-raw-staging/20261203T215228Z/quarantine_events` | 21 (0.22 Mo) | 21 (0.22 Mo) |
| `staging/preuve-raw-staging/20261203T215658Z/events` | 7 (33.40 Mo) | 7 (33.40 Mo) |
| `staging/preuve-raw-staging/20261203T215658Z/quarantine_events` | 16 (0.20 Mo) | 16 (0.20 Mo) |
| `staging/preuve-raw-staging/20261203T220057Z/events` | 8 (34.59 Mo) | 8 (34.59 Mo) |
| `staging/preuve-raw-staging/20261203T220057Z/quarantine_events` | 19 (0.25 Mo) | 19 (0.25 Mo) |
| `staging/preuve-raw-staging/20261203T220451Z/events` | 8 (23.72 Mo) | 8 (23.72 Mo) |
| `staging/preuve-raw-staging/20261203T220451Z/quarantine_events` | 20 (0.28 Mo) | 20 (0.28 Mo) |
| `staging/preuve-raw-staging/20261204T092255Z/events` | 7 (38.97 Mo) | 7 (38.97 Mo) |
| `staging/preuve-raw-staging/20261204T092255Z/quarantine_events` | 12 (0.21 Mo) | 12 (0.21 Mo) |
| `staging/preuve-raw-staging/20261204T092955Z/events` | 7 (40.14 Mo) | 7 (40.14 Mo) |
| `staging/preuve-raw-staging/20261204T092955Z/quarantine_events` | 15 (0.34 Mo) | 15 (0.34 Mo) |
| `staging/preuve-raw-staging/20261213T220709Z/events` | 3 (26.02 Mo) | 0 (0.00 Mo) |
| `staging/preuve-raw-staging/20261213T220709Z/quarantine_events` | 3 (0.01 Mo) | 0 (0.00 Mo) |
| `staging/preuve-raw-staging/20261213T222133Z/events` | 8 (78.69 Mo) | 0 (0.00 Mo) |
| `staging/preuve-raw-staging/20261213T222133Z/quarantine_events` | 15 (0.08 Mo) | 0 (0.00 Mo) |
| `staging/preuve-raw-staging/20261216T122805Z/events` | 9 (81.32 Mo) | 0 (0.00 Mo) |
| `staging/preuve-raw-staging/20261216T122805Z/quarantine_events` | 15 (0.09 Mo) | 0 (0.00 Mo) |
| `staging/preuve-raw-staging/20261217T224221Z/events` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `staging/preuve-raw-staging/20261217T224221Z/quarantine_events` | 0 (0.00 Mo) | 0 (0.00 Mo) |
| `staging/preuve-raw-staging/20261217T232725Z/events` | 6 (132.72 Mo) | 0 (0.00 Mo) |
| `staging/preuve-raw-staging/20261217T232725Z/quarantine_events` | 19 (0.24 Mo) | 0 (0.00 Mo) |
| `staging/quarantine_catalog` | 33 (0.05 Mo) | 0 (0.00 Mo) |
| `staging/quarantine_events` | 270 (0.51 Mo) | 0 (0.00 Mo) |