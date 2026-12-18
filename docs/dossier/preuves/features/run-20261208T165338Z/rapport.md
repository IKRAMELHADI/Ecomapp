# Feature store Olist (E1)

Exécution UTC : 20261208T165338Z. Statut : **OK**.

Les deux tables de variables sont recalculées depuis les CSV d'origine, en Python pur, avec une copie indépendante des règles (ventes, UTC, centavos, instantanés au 1er du mois), puis comparées ligne à ligne.

| Vérification | Statut |
|---|---|
| le job features-olist passe ses 6 contrôles | OK |
| olist_products identique au recalcul depuis les CSV (339143 lignes, 25 instantanés) | OK |
| olist_copurchase identique au recalcul depuis les CSV (76502 lignes) | OK |
| contre-épreuve : des instantanés qui voient un jour de trop sont détectés | OK |
| l'API Dashboard (compte lake-api) lit les variables et les co-achats d'un produit, p95 < 500 ms | OK |

Source : 98199 commandes vendues, 101953 lignes (commande, produit). 25 instantanés, du 2016-10-01 au 2018-10-01.

| Table | Recalcul | Lake | Absentes | En trop | Différentes |
|---|---|---|---|---|---|
| `olist_products` | 339143 | 339143 | 0 | 0 | 0 |
| `olist_copurchase` | 76502 | 76502 | 0 | 0 | 0 |
| contre-épreuve, `olist_products` | 339143 | 340134 | 0 | 991 | 8297 |
| contre-épreuve, `olist_copurchase` | 76502 | 76728 | 0 | 226 | 14 |

Contre-épreuve : les fonctions du job, avec des instantanés calculés au 2 du mois mais datés du 1er, c'est-à-dire qui voient un jour de ventes futures.

| Coupure de l'évaluation | Produits | Paires | Produits avec au moins un co-achat |
|---|---|---|---|
| 2018-03-01 | 20967 | 4716 | 3009 |
| 2018-06-01 | 26708 | 6380 | 3967 |

Exemple (['2018-06-01', '00066f42aeeb9f3007548bb9d3f33c38']) : lake ['perfumery', 10165, 1, 1, 1, 1, '2018-05-20T21:45:21'], recalcul ['perfumery', 10165, 1, 1, 1, 1, '2018-05-20T21:45:21'].

Lecture en ligne par le compte de l'API (instantané 2018-10-01, 200 produits tirés au hasard, tables ouvertes une fois) : p50 27.3 ms, p95 31.6 ms, max 46.5 ms. Ouverture des tables : {'olist_products': 89.3, 'olist_copurchase': 8.4}. Versions lues : {'olist_products': 1, 'olist_copurchase': 1}. 30 produits sur 200 ont au moins un co-achat.

Exemple servi : {'produit': {'as_of': '2018-10-01', 'product_id': 'c25174e1e4fd7fe5c3420869d61fe2a6', 'category': 'toys', 'avg_price_cents': 5164, 'orders_30d': 0, 'orders_90d': 0, 'orders_365d': 7, 'orders_total': 11, 'first_sale_ts': '2017-05-18 13:58:08+00:00', 'currency': 'BRL', 'curated_run_ts': '2026-12-03 23:50:41.127868+00:00', 'computed_at': '2026-12-08 16:53:54.630807+00:00'}, 'co_achats': [{'as_of': '2018-10-01', 'product_id': 'c25174e1e4fd7fe5c3420869d61fe2a6', 'other_product_id': 'a9f480bfc49f0b85e8394e1cdf685b4e', 'orders': 1, 'curated_run_ts': '2026-12-03 23:50:41.127868+00:00', 'computed_at': '2026-12-08 16:53:54.630807+00:00'}]}.

Durées : build 1.0 s, minio 0.3 s, comptes 1.7 s, job 24.1 s, recalcul 37.4 s, lecture-api 6.8 s.

Fichiers : `results.json`, un `.log` par commande.
