# Rapport de qualité Olist

Généré le 2026-12-03 23:50:11 à partir du staging du 2026-12-03 23:48:16.639421.
État global : **OK** (63 contrôles OK, 0 en alerte).

## Bilan des lignes

| Table | Lues | Copies écartées | Chargées | Quarantaine | Signalées |
|---|---|---|---|---|---|
| categories | 71 | 0 | 71 | 0 | 0 |
| customers | 99441 | 0 | 99441 | 0 | 0 |
| sellers | 3095 | 0 | 3095 | 0 | 0 |
| products | 32951 | 0 | 32951 | 0 | 628 |
| orders | 99441 | 0 | 99441 | 0 | 203 |
| order_items | 112650 | 0 | 112650 | 0 | 0 |
| payments | 103886 | 0 | 103886 | 0 | 11 |
| reviews | 99224 | 0 | 99224 | 0 | 0 |
| geolocation | 1000163 | 261831 | 738305 | 27 | 0 |

## Contrôles

| Table | Contrôle | Valeur | Seuil | État |
|---|---|---|---|---|
| categories | bilan exact | 71 = 71 + 0 + 0 | lues = chargées + quarantaine + copies | OK |
| categories | chargées présentes en staging | 71 | 71 | OK |
| categories | rejets présents en quarantaine | 0 | 0 | OK |
| categories | clé unique | 71 distinctes sur 71 | 100 % | OK |
| categories | colonnes obligatoires renseignées | aucune valeur absente | aucune valeur absente | OK |
| categories | taux de quarantaine | 0.0000% | ≤ 1% | OK |
| categories | tables issues du même lancement | 2026-12-03 23:48:16.639421 | 2026-12-03 23:48:16.639421 | OK |
| categories | taux de signalement | 0.00% |  | INFO |
| customers | bilan exact | 99441 = 99441 + 0 + 0 | lues = chargées + quarantaine + copies | OK |
| customers | chargées présentes en staging | 99441 | 99441 | OK |
| customers | rejets présents en quarantaine | 0 | 0 | OK |
| customers | clé unique | 99441 distinctes sur 99441 | 100 % | OK |
| customers | colonnes obligatoires renseignées | aucune valeur absente | aucune valeur absente | OK |
| customers | taux de quarantaine | 0.0000% | ≤ 1% | OK |
| customers | tables issues du même lancement | 2026-12-03 23:48:16.639421 | 2026-12-03 23:48:16.639421 | OK |
| customers | taux de signalement | 0.00% |  | INFO |
| sellers | bilan exact | 3095 = 3095 + 0 + 0 | lues = chargées + quarantaine + copies | OK |
| sellers | chargées présentes en staging | 3095 | 3095 | OK |
| sellers | rejets présents en quarantaine | 0 | 0 | OK |
| sellers | clé unique | 3095 distinctes sur 3095 | 100 % | OK |
| sellers | colonnes obligatoires renseignées | aucune valeur absente | aucune valeur absente | OK |
| sellers | taux de quarantaine | 0.0000% | ≤ 1% | OK |
| sellers | tables issues du même lancement | 2026-12-03 23:48:16.639421 | 2026-12-03 23:48:16.639421 | OK |
| sellers | taux de signalement | 0.00% |  | INFO |
| products | bilan exact | 32951 = 32951 + 0 + 0 | lues = chargées + quarantaine + copies | OK |
| products | chargées présentes en staging | 32951 | 32951 | OK |
| products | rejets présents en quarantaine | 0 | 0 | OK |
| products | clé unique | 32951 distinctes sur 32951 | 100 % | OK |
| products | colonnes obligatoires renseignées | aucune valeur absente | aucune valeur absente | OK |
| products | taux de quarantaine | 0.0000% | ≤ 1% | OK |
| products | tables issues du même lancement | 2026-12-03 23:48:16.639421 | 2026-12-03 23:48:16.639421 | OK |
| products | taux de signalement | 1.91% |  | INFO |
| orders | bilan exact | 99441 = 99441 + 0 + 0 | lues = chargées + quarantaine + copies | OK |
| orders | chargées présentes en staging | 99441 | 99441 | OK |
| orders | rejets présents en quarantaine | 0 | 0 | OK |
| orders | clé unique | 99441 distinctes sur 99441 | 100 % | OK |
| orders | colonnes obligatoires renseignées | aucune valeur absente | aucune valeur absente | OK |
| orders | taux de quarantaine | 0.0000% | ≤ 1% | OK |
| orders | tables issues du même lancement | 2026-12-03 23:48:16.639421 | 2026-12-03 23:48:16.639421 | OK |
| orders | taux de signalement | 0.20% |  | INFO |
| order_items | bilan exact | 112650 = 112650 + 0 + 0 | lues = chargées + quarantaine + copies | OK |
| order_items | chargées présentes en staging | 112650 | 112650 | OK |
| order_items | rejets présents en quarantaine | 0 | 0 | OK |
| order_items | clé unique | 112650 distinctes sur 112650 | 100 % | OK |
| order_items | colonnes obligatoires renseignées | aucune valeur absente | aucune valeur absente | OK |
| order_items | taux de quarantaine | 0.0000% | ≤ 1% | OK |
| order_items | tables issues du même lancement | 2026-12-03 23:48:16.639421 | 2026-12-03 23:48:16.639421 | OK |
| order_items | taux de signalement | 0.00% |  | INFO |
| payments | bilan exact | 103886 = 103886 + 0 + 0 | lues = chargées + quarantaine + copies | OK |
| payments | chargées présentes en staging | 103886 | 103886 | OK |
| payments | rejets présents en quarantaine | 0 | 0 | OK |
| payments | clé unique | 103886 distinctes sur 103886 | 100 % | OK |
| payments | colonnes obligatoires renseignées | aucune valeur absente | aucune valeur absente | OK |
| payments | taux de quarantaine | 0.0000% | ≤ 1% | OK |
| payments | tables issues du même lancement | 2026-12-03 23:48:16.639421 | 2026-12-03 23:48:16.639421 | OK |
| payments | taux de signalement | 0.01% |  | INFO |
| reviews | bilan exact | 99224 = 99224 + 0 + 0 | lues = chargées + quarantaine + copies | OK |
| reviews | chargées présentes en staging | 99224 | 99224 | OK |
| reviews | rejets présents en quarantaine | 0 | 0 | OK |
| reviews | clé unique | 99224 distinctes sur 99224 | 100 % | OK |
| reviews | colonnes obligatoires renseignées | aucune valeur absente | aucune valeur absente | OK |
| reviews | taux de quarantaine | 0.0000% | ≤ 1% | OK |
| reviews | tables issues du même lancement | 2026-12-03 23:48:16.639421 | 2026-12-03 23:48:16.639421 | OK |
| reviews | taux de signalement | 0.00% |  | INFO |
| geolocation | bilan exact | 1000163 = 738305 + 27 + 261831 | lues = chargées + quarantaine + copies | OK |
| geolocation | chargées présentes en staging | 738305 | 738305 | OK |
| geolocation | rejets présents en quarantaine | 27 | 27 | OK |
| geolocation | clé unique | 738305 distinctes sur 738305 | 100 % | OK |
| geolocation | colonnes obligatoires renseignées | aucune valeur absente | aucune valeur absente | OK |
| geolocation | taux de quarantaine | 0.0037% | ≤ 1% | OK |
| geolocation | tables issues du même lancement | 2026-12-03 23:48:16.639421 | 2026-12-03 23:48:16.639421 | OK |
| geolocation | taux de signalement | 0.00% |  | INFO |

## Motifs de quarantaine et d'anomalie

| Table | Type | Motif | Lignes |
|---|---|---|---|
| products | anomalies | poids ou dimensions absents | 2 |
| products | anomalies | catégorie absente | 610 |
| products | anomalies | product_category_name inconnu dans categories | 13 |
| products | anomalies | poids nul | 4 |
| orders | anomalies | annulée avec une date de livraison | 6 |
| orders | anomalies | remise au transporteur avant l'achat | 166 |
| orders | anomalies | livrée sans date de livraison | 8 |
| orders | anomalies | livrée avant la remise au transporteur | 23 |
| payments | anomalies | type de paiement non défini | 3 |
| payments | anomalies | zéro mensualité | 2 |
| payments | anomalies | paiement à zéro | 9 |
| geolocation | rejets | point hors du Brésil | 27 |

## Valeurs absentes dans les colonnes facultatives

| Table | Colonne | Lignes sans valeur |
|---|---|---|
| products | product_category_name | 610 |
| products | product_name_length | 610 |
| products | product_description_length | 610 |
| products | product_photos_qty | 610 |
| products | product_weight_g | 2 |
| products | product_length_cm | 2 |
| products | product_height_cm | 2 |
| products | product_width_cm | 2 |
| orders | order_approved_ts | 160 |
| orders | order_delivered_carrier_ts | 1783 |
| orders | order_delivered_customer_ts | 2965 |
| reviews | review_comment_title | 87658 |
| reviews | review_comment_message | 58274 |

## Cohérence entre tables (informatif)

Montant des articles et des frais de port comparé aux paiements, par commande, à un centavo près :

| Cas | Commandes |
|---|---|
| montants égaux | 98362 |
| paiement inférieur aux articles | 39 |
| paiement supérieur aux articles | 264 |
| sans articles | 775 |
| sans paiement | 1 |

Écart médian quand les montants diffèrent : 590 centavos.

| Statut | Commandes | Dont sans articles |
|---|---|---|
| delivered | 96478 | 0 |
| shipped | 1107 | 1 |
| canceled | 625 | 164 |
| unavailable | 609 | 603 |
| invoiced | 314 | 2 |
| processing | 301 | 0 |
| created | 5 | 5 |
| approved | 2 | 0 |

Clients avec un champ absent : 0. Commandes dont le client est inconnu : 0.

## Provenance

| Table | Fichier source | Ingestion (UTC) | Staging (UTC) |
|---|---|---|---|
| categories | s3a://raw/olist/ingestion_ts=20261201T130409Z/product_category_name_translation.csv | 2026-12-01 13:04:09 | 2026-12-03 23:48:16.639421 |
| customers | s3a://raw/olist/ingestion_ts=20261201T130409Z/olist_customers_dataset.csv | 2026-12-01 13:04:09 | 2026-12-03 23:48:16.639421 |
| sellers | s3a://raw/olist/ingestion_ts=20261201T130409Z/olist_sellers_dataset.csv | 2026-12-01 13:04:09 | 2026-12-03 23:48:16.639421 |
| products | s3a://raw/olist/ingestion_ts=20261201T130409Z/olist_products_dataset.csv | 2026-12-01 13:04:09 | 2026-12-03 23:48:16.639421 |
| orders | s3a://raw/olist/ingestion_ts=20261201T130409Z/olist_orders_dataset.csv | 2026-12-01 13:04:09 | 2026-12-03 23:48:16.639421 |
| order_items | s3a://raw/olist/ingestion_ts=20261201T130409Z/olist_order_items_dataset.csv | 2026-12-01 13:04:09 | 2026-12-03 23:48:16.639421 |
| payments | s3a://raw/olist/ingestion_ts=20261201T130409Z/olist_order_payments_dataset.csv | 2026-12-01 13:04:09 | 2026-12-03 23:48:16.639421 |
| reviews | s3a://raw/olist/ingestion_ts=20261201T130409Z/olist_order_reviews_dataset.csv | 2026-12-01 13:04:09 | 2026-12-03 23:48:16.639421 |
| geolocation | s3a://raw/olist/ingestion_ts=20261201T130409Z/olist_geolocation_dataset.csv | 2026-12-01 13:04:09 | 2026-12-03 23:48:16.639421 |
