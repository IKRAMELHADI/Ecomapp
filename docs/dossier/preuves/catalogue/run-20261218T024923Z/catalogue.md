# Catalogue de données du lake

Généré le 2026-12-18 02:49:23 UTC. État des contrôles : **OK**.

## Contrôles de recette

| Contrôle | Valeur | État |
|---|---|---|
| toute table Delta du lake est décrite | 428 tables, toutes décrites | OK |
| toute entrée attendue au démarrage existe dans le lake | 27 entrées présentes | OK |
| entrées produites à la demande (profil olist, scripts de preuve) | 62 présentes sur 62 | INFO |
| origine, responsable, fréquence, exposition et conservation renseignés | tous renseignés | OK |

## Vue d'ensemble

| Zone | Jeu de données | Description | Origine | Responsable | Fréquence | Lignes | Dernière écriture (UTC) |
|---|---|---|---|---|---|---|---|
| raw | `raw/kafka_events` | Tous les messages Kafka tels quels, un par ligne, avec leur position dans Kafka. | Topics orders, payments, inventory, logistics, catalog et web.events. Publiés par les services (Commandes, Stock, Paiement : Ameni ; Catalogue : Ikram) et, en attendant leurs événements, par le producteur de test data/produce_orders.py. | Idriss | En continu, un lot toutes les 30 secondes. | 186026 | 2026-12-18 02:47:31 |
| raw | `raw/olist` | Les 9 fichiers CSV du jeu Olist, déposés tels quels, avec un manifeste par dépôt. | Brazilian E-Commerce Public Dataset by Olist, Kaggle (licence CC BY-NC-SA 4.0). Dates en heure de São Paulo, montants en BRL. | Idriss | Batch à la demande : historique chargé une fois, nouveau dépôt seulement si un fichier change. | 1550922 | 2026-12-01 13:04:09 |
| staging | `staging/events` | Événements Kafka valides, typés et dédupliqués, tous types confondus. | raw/kafka_events | Idriss | En continu, un lot toutes les 30 secondes. | 176766 | 2026-12-18 02:48:02 |
| staging | `staging/quarantine_events` | Messages Kafka rejetés par le contrôle de staging, avec leurs motifs. | raw/kafka_events | Idriss | En continu, un lot toutes les 30 secondes. | 306 | 2026-12-18 02:48:00 |
| staging | `staging/olist/categories` | Catégories de produits Olist et leur traduction en anglais. | raw/olist (product_category_name_translation.csv) | Idriss | Batch à la demande, après load-olist. | 71 | 2026-12-03 23:48:33 |
| staging | `staging/olist/customers` | Clients Olist, un identifiant par commande et une clé pseudonymisée par personne. | raw/olist (olist_customers_dataset.csv) | Idriss | Batch à la demande, après load-olist. | 99441 | 2026-12-03 23:48:39 |
| staging | `staging/olist/sellers` | Vendeurs Olist. | raw/olist (olist_sellers_dataset.csv) | Idriss | Batch à la demande, après load-olist. | 3095 | 2026-12-03 23:48:42 |
| staging | `staging/olist/products` | Produits Olist avec leur catégorie et leurs dimensions. | raw/olist (olist_products_dataset.csv) | Idriss | Batch à la demande, après load-olist. | 32951 | 2026-12-03 23:48:47 |
| staging | `staging/olist/orders` | Commandes Olist avec leur statut d'origine et leurs dates en UTC. | raw/olist (olist_orders_dataset.csv) | Idriss | Batch à la demande, après load-olist. | 99441 | 2026-12-03 23:48:55 |
| staging | `staging/olist/order_items` | Articles des commandes Olist. | raw/olist (olist_order_items_dataset.csv) | Idriss | Batch à la demande, après load-olist. | 112650 | 2026-12-03 23:49:02 |
| staging | `staging/olist/payments` | Paiements des commandes Olist. | raw/olist (olist_order_payments_dataset.csv) | Idriss | Batch à la demande, après load-olist. | 103886 | 2026-12-03 23:49:06 |
| staging | `staging/olist/reviews` | Avis clients sur les commandes Olist. | raw/olist (olist_order_reviews_dataset.csv) | Idriss | Batch à la demande, après load-olist. | 99224 | 2026-12-03 23:49:10 |
| staging | `staging/olist/geolocation` | Coordonnées des préfixes de codes postaux brésiliens. | raw/olist (olist_geolocation_dataset.csv) | Idriss | Batch à la demande, après load-olist. | 738305 | 2026-12-03 23:49:19 |
| staging | `staging/olist/_quarantine` | Lignes Olist rejetées par le staging, toutes tables confondues, avec leurs motifs. | raw/olist | Idriss | Batch à la demande, réécrite à chaque staging. | 27 | 2026-12-03 23:49:21 |
| staging | `staging/olist/_bilan` | Bilan de chaque lancement du staging Olist : lues, copies, chargées, quarantaine, signalées et motifs. | data/stage_olist.py | Idriss | Une ligne par table à chaque staging, historique conservé. | 36 | 2026-12-03 23:49:26 |
| raw | `raw/catalog` | Le catalogue AquaSave lu dans le service Catalogue, déposé tel quel, avec un manifeste par dépôt. | Service Catalogue (Ikram), lecture GraphQL publique de tous les produits, actifs et inactifs. Au premier démarrage, tant que le catalogue est vide, le fichier data/seed/aquasave_catalog.json chargé par le seed ; si le service ne répond pas, le dernier dépôt est gardé. | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES) ; nouveau dépôt seulement si le catalogue a changé depuis le dernier. | 24 | 2026-12-17 20:02:08 |
| staging | `staging/catalog_products` | Produits du catalogue AquaSave retenus par le contrôle : identifiant, référence, nom, catégorie, prix en centimes, devise, statut, description et attributs. | raw/catalog (dernier dépôt) | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), après load-catalog. | 24 | 2026-12-18 02:38:57 |
| staging | `staging/quarantine_catalog` | Fiches produit écartées par le contrôle, avec leurs valeurs d'origine et leur motif. | raw/catalog (dernier dépôt) | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), avec stage-catalog. | 0 | 2026-12-16 16:59:45 |
| curated | `curated/olist/orders` | Une ligne par commande Olist, avec ses totaux et ses indicateurs métier. | staging/olist/orders, customers, order_items et payments | Idriss | Batch à la demande, après stage-olist. | 99441 | 2026-12-03 23:50:52 |
| curated | `curated/olist/sales` | Une ligne par article commandé, avec la commande et la catégorie du produit. | staging/olist/order_items, curated/olist/orders et curated/olist/products | Idriss | Batch à la demande, après stage-olist. | 112650 | 2026-12-03 23:50:56 |
| curated | `curated/olist/products` | Produits Olist avec leur catégorie en anglais. | staging/olist/products et categories | Idriss | Batch à la demande, après stage-olist. | 32951 | 2026-12-03 23:50:46 |
| curated | `curated/events/orders` | Une ligne par commande publiée dans orders.events, avec son statut, son issue et son dernier paiement. | staging/events (orders.events et payments.events) | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), après stage-catalog ; stage-events tourne en continu. | 47388 | 2026-12-18 02:39:17 |
| curated | `curated/events/order_items` | Une ligne par ligne de commande retenue, avec son montant. | staging/events (orders.events) | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), après stage-catalog ; stage-events tourne en continu. | 94083 | 2026-12-18 02:39:20 |
| curated | `curated/events/products` | Produits du catalogue AquaSave, référence des lignes de commande : référence, nom, catégorie, prix du jour, devise, statut, description et attributs. | staging/catalog_products | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), avec curate-events, après stage-catalog. | 24 | 2026-12-18 02:39:32 |
| curated | `curated/events/payments` | Un paiement par payment_id, rattaché à une commande retenue. | staging/events (payments.events et orders.events) | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), après stage-catalog ; stage-events tourne en continu. | 14939 | 2026-12-18 02:39:23 |
| curated | `curated/events/stock_movements` | Un mouvement par événement stock_reserved, stock_released, stock_confirmed ou stock_adjusted. | staging/events (inventory.events) | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), après stage-catalog ; stage-events tourne en continu. | 40892 | 2026-12-18 02:39:25 |
| curated | `curated/events/warehouse_states` | Un état d'entrepôt par événement warehouse_stock_updated, avec son taux de remplissage. | staging/events (logistics.events) | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), après stage-catalog ; stage-events tourne en continu. | 21882 | 2026-12-18 02:39:26 |
| curated | `curated/events/quarantine` | Événements valides en staging mais contraires à une règle métier, avec leur motif. | staging/events | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), après stage-catalog ; stage-events tourne en continu. | 6 | 2026-12-18 02:39:29 |
| consumption | `consumption/orders_per_minute` | KPI temps réel : nombre de commandes payées et confirmées, et leur chiffre d'affaires, par minute. | Topic orders.events (Kafka), lu directement. | Idriss | En continu, un lot toutes les 10 secondes. | 1076 | 2026-12-18 02:46:30 |
| consumption | `consumption/t09/*/orders_per_minute` | Tables de preuve T09 (arrêt brutal et reprise), une par run. | Commandes de test envoyées dans orders.events par data/validation/T09/validate.py. | Idriss | Une table à chaque run de la preuve T09. | 188 | 2026-12-17 22:41:49 |
| consumption | `consumption/alerts` | Alertes temps réel servies par l'API Dashboard. Aujourd'hui : pic de commandes par minute. | Topic orders.events (Kafka), lu directement. | Idriss | En continu, un lot toutes les 10 secondes ; une ligne seulement quand un seuil est dépassé. | 22 | 2026-12-18 02:30:03 |
| consumption | `consumption/alerts_stock` | Alertes temps réel « rupture proche » : lignes produit/entrepôt dont le disponible passe au seuil ou en dessous dans une minute. | Topic inventory.events (Kafka), lu directement. | Idriss | En continu, un lot toutes les 2 secondes ; une ligne seulement quand une ligne de stock est au seuil ou en dessous. | 306 | 2026-12-18 02:44:59 |
| consumption | `consumption/preuve-alertes/*/alerts` | Tables de preuve des alertes (pic, arrêt brutal et reprise), une par run. | Commandes de test envoyées dans orders.events par data/validation/alerts/validate.py. | Idriss | Une table à chaque run de la preuve des alertes. | 13 | 2026-12-18 02:30:03 |
| consumption | `consumption/preuve-alertes/*/alerts_stock` | Tables des alertes de stock créées par la preuve des alertes de pic, une par run, pour isoler la requête de stock des tables réelles. | Topic inventory.events (Kafka), lu à partir de la fin au démarrage de la preuve. | Idriss | Une table à chaque run de la preuve des alertes. | 0 | 2026-12-18 02:25:22 |
| consumption | `consumption/preuve-stock-alertes/*/alerts_stock` | Tables de preuve de l'alerte « rupture proche » (exactitude, arrêt brutal et reprise, délai, débit), une par run. | Mouvements de stock de test envoyés dans inventory.events par data/validation/stock-alerts/validate.py. | Idriss | Une table à chaque run de la preuve. | 3340 | 2026-12-18 02:30:27 |
| consumption | `consumption/preuve-stock-alertes/*/alerts` | Tables des alertes de pic créées par la preuve de l'alerte « rupture proche », une par run, pour isoler la requête du pic des tables réelles. Vides : aucune commande n'est envoyée. | Topic orders.events (Kafka), lu à partir de la fin au démarrage de la preuve. | Idriss | Une table à chaque run de la preuve. | 0 | 2026-12-18 02:30:26 |
| consumption | `consumption/warehouse_fill` | Remplissage des entrepôts minute par minute, avec l'alerte « saturation proche » quand le pic de la minute dépasse le seuil. Sert l'onglet Logistique et les alertes. | Topic logistics.events (Kafka), événements warehouse_stock_updated, lu directement. | Idriss | En continu, un lot toutes les 2 secondes ; une ligne par lot et par minute d'entrepôt mise à jour. | 177 | 2026-12-18 02:46:03 |
| consumption | `consumption/payment_failures` | Une alerte « échec de paiement » par paiement refusé. | Topic payments.events (Kafka), publié par le service Payments (Ameni) et, en attendant, par data/produce_orders.py --payments. | Idriss | En continu, par paquets de 0,1 seconde au plus ; une ligne par paiement refusé. | 1737 | 2026-12-18 02:39:45 |
| consumption | `consumption/payment_peaks` | Paiements et refus par minute, avec l'alerte « pic d'échecs de paiement » quand les refus dépassent le seuil. | Topic payments.events (Kafka), publié par le service Payments (Ameni) et, en attendant, par data/produce_orders.py --payments. | Idriss | En continu, un lot toutes les 2 secondes ; une ligne par lot et par minute mise à jour. | 72 | 2026-12-18 02:46:03 |
| consumption | `consumption/cart_sessions` | Une ligne par session de panier close, payée ou abandonnée, avec l'alerte « panier abandonné » pour une session sans passage en caisse. Sert les alertes et le taux d'abandon du jour. | Topic web.events (Kafka), événements cart_updated et checkout_started, publiés par l'interface (Ikram) et, en attendant, par data/produce_web.py. | Idriss | En continu, un lot toutes les 15 secondes ; une session est écrite une fois close, 30 minutes après son dernier événement de panier, quand le watermark a dépassé cette fin. | 556 | 2026-12-17 21:28:18 |
| consumption | `consumption/preuve-alertes/*/warehouse_fill` | Tables du remplissage des entrepôts créées par la preuve des alertes de pic, une par run, pour isoler la requête du remplissage des tables réelles. | Topic logistics.events (Kafka), lu à partir de la fin au démarrage de la preuve. | Idriss | Une table à chaque run de la preuve des alertes. | 0 | 2026-12-18 02:25:23 |
| consumption | `consumption/preuve-alertes/*/cart_sessions` | Tables des sessions de panier créées par la preuve des alertes de pic, une par run, pour isoler la requête des paniers des tables réelles. | Topic web.events (Kafka), lu à partir de la fin au démarrage de la preuve. | Idriss | Une table à chaque run de la preuve des alertes. | 0 | 2026-12-18 02:25:23 |
| consumption | `consumption/preuve-stock-alertes/*/warehouse_fill` | Tables du remplissage des entrepôts créées par la preuve de l'alerte « rupture proche », une par run, pour isoler la requête du remplissage des tables réelles. | Topic logistics.events (Kafka), lu à partir de la fin au démarrage de la preuve. | Idriss | Une table à chaque run de la preuve. | 125 | 2026-12-18 02:30:27 |
| consumption | `consumption/preuve-stock-alertes/*/cart_sessions` | Tables des sessions de panier créées par la preuve de l'alerte « rupture proche », une par run, pour isoler la requête des paniers des tables réelles. | Topic web.events (Kafka), lu à partir de la fin au démarrage de la preuve. | Idriss | Une table à chaque run de la preuve. | 0 | 2026-12-18 02:30:28 |
| consumption | `consumption/preuve-entrepots/*/warehouse_fill` | Tables de preuve de l'alerte « saturation proche » et du remplissage des entrepôts (exactitude, arrêt brutal et reprise, délai, débit), une par run. | États d'entrepôt de test envoyés dans logistics.events par data/validation/warehouse-fill/validate.py. | Idriss | Une table à chaque run de la preuve. | 5435 | 2026-12-16 22:32:06 |
| consumption | `consumption/preuve-entrepots/*/alerts` | Tables des alertes de pic créées par la preuve du remplissage des entrepôts, une par run, pour isoler la requête du pic des tables réelles. Vides : aucune commande n'est envoyée. | Topic orders.events (Kafka), lu à partir de la fin au démarrage de la preuve. | Idriss | Une table à chaque run de la preuve. | 0 | 2026-12-16 22:23:02 |
| consumption | `consumption/preuve-entrepots/*/alerts_stock` | Tables des alertes de stock créées par la preuve du remplissage des entrepôts, une par run, pour isoler la requête de stock des tables réelles. Vides : aucun mouvement de stock n'est envoyé. | Topic inventory.events (Kafka), lu à partir de la fin au démarrage de la preuve. | Idriss | Une table à chaque run de la preuve. | 0 | 2026-12-16 22:23:02 |
| consumption | `consumption/preuve-entrepots/*/cart_sessions` | Tables des sessions de panier créées par la preuve de l'alerte « saturation proche », une par run, pour isoler la requête des paniers des tables réelles. | Topic web.events (Kafka), lu à partir de la fin au démarrage de la preuve. | Idriss | Une table à chaque run de la preuve. | 0 | 2026-12-16 22:23:04 |
| consumption | `consumption/preuve-streaming/*/orders_per_minute` | Tables de preuve du délai entre l'événement et le KPI, une par run et par intervalle de lot. | Commandes de test envoyées dans orders.events par data/validation/streaming/validate.py. | Idriss | Deux tables à chaque run de la preuve (lot toutes les 10 s, puis toutes les 2 s). | 613 | 2026-12-17 23:27:05 |
| consumption | `consumption/preuve-lag/*/orders_per_minute` | Tables de preuve de l'effet d'un réglage sur le lag, une par run et par configuration (partitions, intervalle de lot). | Commandes de test envoyées dans un topic créé pour le run par data/validation/lag/validate.py. | Idriss | Trois tables à chaque run de la preuve du lag. | 595 | 2026-12-17 23:11:36 |
| consumption | `consumption/preuve-replication/*/orders_per_minute` | Tables de preuve du KPI calculé sur un cluster Kafka à trois brokers pendant la perte d'un broker, une par run. | Commandes de test envoyées dans orders.events sur le cluster de la preuve par data/validation/kafka-replication/validate.py. | Idriss | Une table à chaque run de la preuve de réplication. | 267 | 2026-12-16 14:10:13 |
| raw | `raw/preuve-raw-staging/*/kafka_events` | Tables de preuve de la zone raw (arrêt brutal et reprise), une par run. | Historique complet des topics Kafka, plus les messages de test envoyés par data/validation/raw-staging/validate.py. | Idriss | Une table à chaque run de la preuve A1 à A3. | 4234225 | 2026-12-17 23:30:05 |
| staging | `staging/preuve-raw-staging/*/events` | Tables de preuve du staging des événements, une par run. | Historique complet des topics Kafka, plus les messages de test envoyés par data/validation/raw-staging/validate.py. | Idriss | Une table à chaque run de la preuve A1 à A3. | 2757172 | 2026-12-17 23:30:34 |
| staging | `staging/preuve-raw-staging/*/quarantine_events` | Tables de preuve de la quarantaine des événements, une par run. | Historique complet des topics Kafka, plus les messages de test envoyés par data/validation/raw-staging/validate.py. | Idriss | Une table à chaque run de la preuve A1 à A3. | 8387 | 2026-12-17 23:30:32 |
| consumption | `consumption/preuve-raw-staging/*/orders_per_minute` | Tables de preuve du KPI, dont les rejets sont comparés à la quarantaine, une par run. | Historique complet des topics Kafka, plus les messages de test envoyés par data/validation/raw-staging/validate.py. | Idriss | Une table à chaque run de la preuve A1 à A3. | 1733 | 2026-12-17 23:29:39 |
| consumption | `consumption/olist_sales_daily` | KPI Olist par date d'achat (UTC) et catégorie : commandes, articles, chiffre d'affaires et frais de port. | curated/olist/sales | Idriss | Batch à la demande, après curate-olist. | 18928 | 2026-12-18 02:49:06 |
| consumption | `consumption/sales_daily` | Ventes par jour de l'issue (UTC) et devise : commandes confirmées, chiffre d'affaires, panier moyen, commandes échouées et leur part. | curated/events/orders | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), avec curate-events. | 3 | 2026-12-18 02:39:31 |
| consumption | `consumption/sales_daily_category` | Ventes AquaSave par jour de l'issue (UTC), catégorie et devise : commandes, unités et chiffre d'affaires. Croise les événements de commande et le catalogue par product_id. | curated/events/orders, curated/events/order_items et curated/events/products | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), avec curate-events. | 18 | 2026-12-18 02:39:35 |
| consumption | `consumption/features/olist_products` | Feature store Olist : variables de chaque produit vendu, un instantané par mois (as_of) : catégorie, prix moyen, commandes sur 30, 90 et 365 jours et au total, première vente. | curated/olist/sales | Idriss | Batch à la demande, après curate-olist. | 339143 | 2026-12-16 18:18:51 |
| consumption | `consumption/features/olist_copurchase` | Feature store Olist : paires de produits achetés dans une même commande, avec leur nombre de commandes, un instantané par mois (as_of). | curated/olist/sales | Idriss | Batch à la demande, après curate-olist. | 76502 | 2026-12-16 18:18:54 |
| consumption | `consumption/reco/olist_evaluation` | Évaluation des modèles de recommandation sur une fiche produit Olist, face à la popularité : taux de réussite à 4 et 10 produits, intervalle de confiance, catégorie, couverture, décision. | consumption/features (instantanés aux coupures), curated/olist/sales (commandes de test) et curated/olist/products (catégories) | Idriss | Batch à la demande, après features-olist. | 12 | 2026-12-16 18:19:41 |
| consumption | `consumption/reco/olist_recommendations` | Les 10 produits recommandés sur la fiche de chaque produit du catalogue Olist, avec leur raison (co_achat, categorie, populaire), au dernier instantané. product_id vide : la liste servie sans produit consulté. | consumption/features (dernier instantané), curated/olist/products (catégories), modèle retenu par consumption/reco/olist_evaluation | Idriss | Batch à la demande, après features-olist. | 329520 | 2026-12-16 18:19:47 |
| consumption | `consumption/features/aquasave_products` | Variables de chaque produit du catalogue AquaSave à la date de l'instantané : catégorie, prix moyen de vente, commandes confirmées sur 30, 90 et 365 jours et au total. | curated/events/products, curated/events/orders et curated/events/order_items | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), après curate-events. | 24 | 2026-12-18 02:40:07 |
| consumption | `consumption/features/aquasave_embeddings` | Vecteur de chaque fiche produit AquaSave (384 nombres), avec le texte dont il est tiré et le nom du modèle. | curated/events/products (nom, description, attributs) | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), après curate-events. | 24 | 2026-12-18 02:40:11 |
| consumption | `consumption/reco/aquasave_recommendations` | Les produits recommandés sur la fiche de chaque produit du catalogue AquaSave, avec leur raison (similaire, categorie, populaire) et la similarité des fiches. product_id vide : la liste servie sans produit consulté. | consumption/features/aquasave_products et consumption/features/aquasave_embeddings | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), après curate-events. | 250 | 2026-12-18 02:40:14 |
| consumption | `consumption/reco/aquasave_catalog` | Statut (active ou inactive) de chaque produit du catalogue AquaSave, pour ne servir que des produits actifs. | curated/events/products | Idriss | Batch automatique : conteneur batch, au démarrage puis toutes les 15 min (BATCH_INTERVAL_MINUTES), après curate-events. | 24 | 2026-12-18 02:40:15 |
| consumption | `consumption/olist_quality` | Résultats de chaque contrôle du rapport de qualité Olist, avec leur seuil et leur état. | staging/olist (tables, quarantaine et bilan) | Idriss | Batch à la demande, après stage-olist ; historique conservé. | 372 | 2026-12-03 23:50:18 |
| consumption | `consumption/data_catalog` | Ce catalogue : description et métadonnées de chaque jeu de données du lake. | data/catalog.json et métadonnées Delta lues dans le lake. | Idriss | Batch automatique : conteneur batch, à la fin de chaque passe (toutes les 15 min) ; à la demande après un chargement Olist ; versions conservées par Delta. | 89 | 2026-12-18 02:53:14 |
| raw | `raw/preuve-curated-events/*/kafka_events` | Tables raw de la preuve de la zone curated des événements, une par run. | Messages de test envoyés par data/validation/curated-events/validate.py, lus à partir de la fin au démarrage de la preuve. | Idriss | À chaque run de la preuve. | 31394 | 2026-12-16 18:16:02 |
| staging | `staging/preuve-curated-events/*/events` | Tables de staging de la preuve de la zone curated des événements, une par run. | Messages de test envoyés par data/validation/curated-events/validate.py, lus à partir de la fin au démarrage de la preuve. | Idriss | À chaque run de la preuve. | 28871 | 2026-12-16 18:16:32 |
| staging | `staging/preuve-curated-events/*/quarantine_events` | Tables de quarantaine du staging de la preuve de la zone curated des événements, une par run. | Messages de test envoyés par data/validation/curated-events/validate.py, lus à partir de la fin au démarrage de la preuve. | Idriss | À chaque run de la preuve. | 143 | 2026-12-16 18:16:31 |
| curated | `curated/preuve-curated-events/*/orders` | Tables orders de la preuve de la zone curated des événements, une par run. | staging/preuve-curated-events/*/events du même run. | Idriss | À chaque run de la preuve. | 7774 | 2026-12-16 18:17:54 |
| curated | `curated/preuve-curated-events/*/order_items` | Tables order_items de la preuve de la zone curated des événements, une par run. | staging/preuve-curated-events/*/events du même run. | Idriss | À chaque run de la preuve. | 15508 | 2026-12-16 18:17:56 |
| curated | `curated/preuve-curated-events/*/products` | Tables products de la preuve de la zone curated des événements, une par run. | staging/catalog_products. | Idriss | À chaque run de la preuve. | 72 | 2026-12-16 18:18:06 |
| curated | `curated/preuve-curated-events/*/payments` | Tables payments de la preuve de la zone curated des événements, une par run. | staging/preuve-curated-events/*/events du même run. | Idriss | À chaque run de la preuve. | 7706 | 2026-12-16 18:17:58 |
| curated | `curated/preuve-curated-events/*/stock_movements` | Tables stock_movements de la preuve de la zone curated des événements, une par run. | staging/preuve-curated-events/*/events du même run. | Idriss | À chaque run de la preuve. | 3082 | 2026-12-16 18:17:59 |
| curated | `curated/preuve-curated-events/*/warehouse_states` | Tables warehouse_states de la preuve de la zone curated des événements, une par run. | staging/preuve-curated-events/*/events du même run. | Idriss | À chaque run de la preuve. | 1204 | 2026-12-16 18:18:00 |
| curated | `curated/preuve-curated-events/*/quarantine` | Tables quarantine de la preuve de la zone curated des événements, une par run. | staging/preuve-curated-events/*/events du même run. | Idriss | À chaque run de la preuve. | 1033 | 2026-12-16 18:18:02 |
| consumption | `consumption/preuve-curated-events/*/sales_daily` | Tables des ventes par jour de la preuve de la zone curated, une par run. | curated/preuve-curated-events/*/orders du même run. | Idriss | À chaque run de la preuve. | 4 | 2026-12-16 18:18:04 |
| consumption | `consumption/preuve-curated-events/*/sales_daily_category` | Tables des ventes par jour et catégorie de la preuve de la zone curated, une par run. | curated/preuve-curated-events/*/orders, order_items et products du même run. | Idriss | À chaque run de la preuve. | 20 | 2026-12-16 18:18:08 |
| consumption | `consumption/preuve-curated-events/*/orders_per_minute` | Tables du KPI temps réel de la preuve de la zone curated, comparées aux ventes par jour, une par run. | Messages de test envoyés par data/validation/curated-events/validate.py, lus à partir de la fin au démarrage de la preuve. | Idriss | À chaque run de la preuve. | 108 | 2026-12-16 18:15:35 |
| consumption | `consumption/preuve-paiements/*/payment_failures` | Tables de preuve de l'alerte « échec de paiement » (exactitude, arrêt brutal et reprise, délai), une par run et par phase ; jusqu'au 14/12, aussi les tables écrites par l'ancienne requête Spark et les tables d'essai du consommateur. | Commandes et paiements de test envoyés dans payments.events par data/validation/payment-alerts/validate.py. | Idriss | Deux tables à chaque run de la preuve (sans puis avec arrêt brutal). | 88007 | 2026-12-16 23:10:47 |
| consumption | `consumption/preuve-paiements/*/payment_peaks` | Tables de preuve de l'alerte « pic d'échecs de paiement », une par run et par phase. | Commandes et paiements de test envoyés dans payments.events par data/validation/payment-alerts/validate.py. | Idriss | Deux tables à chaque run de la preuve (sans puis avec arrêt brutal). | 2781 | 2026-12-16 23:10:50 |
| consumption | `consumption/preuve-paiements/*/alerts` | Table vide au schéma de consumption/alerts, une par phase de la preuve des paiements : l'API Dashboard lit toujours la table des pics de commandes, et la preuve ne doit lui servir que ses propres alertes. | Créée vide par data/validation/payment-alerts/validate.py. | Idriss | Deux tables vides à chaque run de la preuve. | 0 | 2026-12-16 23:05:28 |
| consumption | `consumption/preuve-paniers/*/cart_sessions` | Tables de preuve de l'alerte « panier abandonné » et du taux d'abandon (exactitude, retards, arrêt brutal et reprise, fraîcheur avant et après), une par run et par intervalle de lot. | Sessions de navigation de test envoyées dans web.events par data/produce_web.py, lancé par la preuve. | Idriss | Deux tables à chaque run de la preuve (lot toutes les 30 s, puis toutes les 15 s). | 2224 | 2026-12-16 22:51:30 |
| consumption | `consumption/preuve-paniers/*/alerts` | Tables des pics de commandes de la preuve des paniers : le job lance ses quatre requêtes, isolées des tables réelles ; l'API de la preuve lit celle-ci. | Topic orders.events (Kafka), lu à partir de la fin au démarrage de la preuve. | Idriss | Deux tables à chaque run de la preuve. | 0 | 2026-12-16 22:46:05 |
| consumption | `consumption/preuve-paniers/*/alerts_stock` | Tables des ruptures proches de la preuve des paniers, pour isoler la requête du stock des tables réelles. | Topic inventory.events (Kafka), lu à partir de la fin au démarrage de la preuve. | Idriss | Deux tables à chaque run de la preuve. | 0 | 2026-12-16 22:46:05 |
| consumption | `consumption/preuve-paniers/*/warehouse_fill` | Tables du remplissage des entrepôts de la preuve des paniers, pour isoler la requête du remplissage des tables réelles. | Topic logistics.events (Kafka), lu à partir de la fin au démarrage de la preuve. | Idriss | Deux tables à chaque run de la preuve. | 0 | 2026-12-16 22:46:06 |
| consumption | `consumption/preuve-paniers/*/orders_per_minute` | Table vide au schéma de consumption/orders_per_minute, une par phase de la preuve des paniers : /summary exige la table des KPI, et la preuve ne doit lire que ses propres données. | Créée vide par data/validation/cart-abandonment/validate.py. | Idriss | Deux tables vides à chaque run de la preuve. | 0 | 2026-12-16 22:45:54 |

## Détail

### `raw/kafka_events`

- Format : delta. Produit par : data/ingest_raw.py (service ingest-raw).
- Transformations : Aucune sur le contenu : la valeur reste en octets. Ajout du topic, de la partition, de l'offset, de l'heure Kafka, de la version de schéma et de l'heure d'ingestion. Partitionnée par topic et date Kafka.
- Clé : topic, partition, offset.
- Données personnelles : Contenu des événements en clair, tel que publié par les services.
- Exposition : Interne, jamais exposée : lue seulement par le staging (lake-staging) et la maintenance.
- Conservation : 30 jours après l'arrivée dans Kafka (kafka_date), par purge-lake ; fichiers effacés par le VACUUM suivant, au plus 7 jours plus tard.
- Tables : 1, version 239, 16 fichiers, 20.1 Mo, partitions : topic, kafka_date.
- Schéma : topic string, partition int, offset bigint, kafka_ts timestamp, key binary, value binary, schema_version int, ingested_at timestamp, kafka_date date

### `raw/olist`

- Format : csv. Produit par : data/load_olist_raw.py (service load-olist).
- Transformations : Aucune. Un dossier horodaté par dépôt (ingestion_ts=...) et un _manifest.json : empreinte SHA-256, colonnes, nombre d'enregistrements, source, licence, devise et fuseau.
- Clé : aucune (ligne entière).
- Données personnelles : customer_unique_id en clair dans le fichier des clients ; commentaires d'avis libres.
- Exposition : Interne, jamais exposée : lue seulement par le staging (lake-staging) et la maintenance.
- Conservation : Sans limite : jeu public historique, source de toute reprise d'Olist.
- Tables : 1, version 1, 9 fichiers, 126.2 Mo, partitions : ingestion_ts.
- Schéma : olist_customers_dataset.csv (99441 enregistrements), olist_geolocation_dataset.csv (1000163 enregistrements), olist_order_items_dataset.csv (112650 enregistrements), olist_order_payments_dataset.csv (103886 enregistrements), olist_order_reviews_dataset.csv (99224 enregistrements), olist_orders_dataset.csv (99441 enregistrements), olist_products_dataset.csv (32951 enregistrements), olist_sellers_dataset.csv (3095 enregistrements), product_category_name_translation.csv (71 enregistrements)

### `staging/events`

- Format : delta. Produit par : data/stage_events.py (service stage-events).
- Transformations : Contrôle de l'enveloppe (UUID, date UTC, montants en centimes entiers) par la même règle que le producteur ; dates converties en timestamp ; insertion seulement des event_id inconnus. Le payload reste en JSON.
- Clé : event_id.
- Données personnelles : Selon le payload des événements ; pas encore de format d'équipe.
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : 1 an après l'arrivée dans Kafka (kafka_ts), par purge-lake ; fichiers effacés par le VACUUM suivant.
- Tables : 1, version 238, 1 fichiers, 20.9 Mo, partitions : aucune.
- Schéma : event_id string, event_type string, schema_version int, event_time timestamp, aggregate_id string, correlation_id string, payload string, topic string, partition int, offset bigint, kafka_ts timestamp, staged_at timestamp

### `staging/quarantine_events`

- Format : delta. Produit par : data/stage_events.py (service stage-events).
- Transformations : Message gardé en octets, avec sa position Kafka, la liste des motifs de rejet et l'heure de mise en quarantaine.
- Clé : topic, partition, offset.
- Données personnelles : Contenu des messages rejetés, en clair.
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : 30 jours après l'arrivée dans Kafka (kafka_ts), comme raw, par purge-lake ; fichiers effacés par le VACUUM suivant.
- Tables : 1, version 147, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : topic string, partition int, offset bigint, kafka_ts timestamp, key binary, value binary, errors array<string>, quarantined_at timestamp

### `staging/olist/categories`

- Format : delta. Produit par : data/stage_olist.py (service stage-olist).
- Transformations : Valeurs vides mises à null, contrôles de présence, copies exactes écartées, lignes invalides en quarantaine.
- Clé : product_category_name.
- Données personnelles : Aucune.
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Sans limite : historique Olist, clients pseudonymisés.
- Tables : 1, version 5, 3 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : product_category_name string, product_category_name_english string, anomalies array<string>, ingestion_ts timestamp, source_file string, staged_at timestamp

### `staging/olist/customers`

- Format : delta. Produit par : data/stage_olist.py (service stage-olist).
- Transformations : customer_unique_id remplacé par customer_key = HMAC-SHA256 avec PSEUDO_KEY, avant tout tri ; formats du code postal et de l'État contrôlés ; lignes invalides en quarantaine.
- Clé : customer_id.
- Données personnelles : customer_key pseudonymisé ; code postal (5 premiers chiffres), ville et État en clair.
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Sans limite : historique Olist, clients pseudonymisés.
- Tables : 1, version 5, 3 fichiers, 10.3 Mo, partitions : aucune.
- Schéma : customer_id string, customer_key string, customer_zip_code_prefix string, customer_city string, customer_state string, anomalies array<string>, ingestion_ts timestamp, source_file string, staged_at timestamp

### `staging/olist/sellers`

- Format : delta. Produit par : data/stage_olist.py (service stage-olist).
- Transformations : Formats de l'identifiant, du code postal et de l'État contrôlés ; lignes invalides en quarantaine.
- Clé : seller_id.
- Données personnelles : Aucune (vendeurs professionnels).
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Sans limite : historique Olist, clients pseudonymisés.
- Tables : 1, version 5, 3 fichiers, 0.1 Mo, partitions : aucune.
- Schéma : seller_id string, seller_zip_code_prefix string, seller_city string, seller_state string, anomalies array<string>, ingestion_ts timestamp, source_file string, staged_at timestamp

### `staging/olist/products`

- Format : delta. Produit par : data/stage_olist.py (service stage-olist).
- Transformations : Dimensions en entiers, faute « lenght » de la source corrigée dans les noms ; catégorie absente, sans traduction, poids nul ou dimensions absentes signalés dans anomalies.
- Clé : product_id.
- Données personnelles : Aucune.
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Sans limite : historique Olist, clients pseudonymisés.
- Tables : 1, version 5, 3 fichiers, 1.4 Mo, partitions : aucune.
- Schéma : product_id string, product_category_name string, product_name_length int, product_description_length int, product_photos_qty int, product_weight_g int, product_length_cm int, product_height_cm int, product_width_cm int, anomalies array<string>, ingestion_ts timestamp, source_file string, staged_at timestamp

### `staging/olist/orders`

- Format : delta. Produit par : data/stage_olist.py (service stage-olist).
- Transformations : Dates converties de São Paulo en UTC (date de livraison prévue gardée comme date) ; client vérifié dans customers ; chronologie et statuts incohérents signalés dans anomalies.
- Clé : order_id.
- Données personnelles : Aucune directe (customer_id est un identifiant de commande).
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Sans limite : historique Olist, clients pseudonymisés.
- Tables : 1, version 5, 3 fichiers, 10.7 Mo, partitions : aucune.
- Schéma : order_id string, customer_id string, order_status string, order_purchase_ts timestamp, order_approved_ts timestamp, order_delivered_carrier_ts timestamp, order_delivered_customer_ts timestamp, order_estimated_delivery_date date, anomalies array<string>, ingestion_ts timestamp, source_file string, staged_at timestamp

### `staging/olist/order_items`

- Format : delta. Produit par : data/stage_olist.py (service stage-olist).
- Transformations : Prix et frais de port en centavos entiers (via décimal), devise BRL ; date limite d'expédition en UTC ; commande, produit et vendeur vérifiés.
- Clé : order_id, order_item_id.
- Données personnelles : Aucune.
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Sans limite : historique Olist, clients pseudonymisés.
- Tables : 1, version 5, 3 fichiers, 7.4 Mo, partitions : aucune.
- Schéma : order_id string, order_item_id int, product_id string, seller_id string, shipping_limit_ts timestamp, price_cents bigint, freight_cents bigint, currency string, anomalies array<string>, ingestion_ts timestamp, source_file string, staged_at timestamp

### `staging/olist/payments`

- Format : delta. Produit par : data/stage_olist.py (service stage-olist).
- Transformations : Montants en centavos entiers, devise BRL ; commande vérifiée ; type non défini, paiement à zéro et zéro mensualité signalés dans anomalies.
- Clé : order_id, payment_sequential.
- Données personnelles : Aucune.
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Sans limite : historique Olist, clients pseudonymisés.
- Tables : 1, version 5, 3 fichiers, 3.7 Mo, partitions : aucune.
- Schéma : order_id string, payment_sequential int, payment_type string, payment_installments int, payment_cents bigint, currency string, anomalies array<string>, ingestion_ts timestamp, source_file string, staged_at timestamp

### `staging/olist/reviews`

- Format : delta. Produit par : data/stage_olist.py (service stage-olist).
- Transformations : Lecture multiligne ; note contrôlée entre 1 et 5 ; date de réponse en UTC ; commande vérifiée. review_id seul n'est pas unique dans Olist.
- Clé : review_id, order_id.
- Données personnelles : Commentaires libres, gardés tels quels : ils peuvent contenir un nom ou un téléphone.
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Sans limite : jeu public Olist (CC BY-NC-SA 4.0), déjà diffusé tel quel, commentaires compris ; ils peuvent contenir un nom ou un téléphone, mais une purge sur leurs dates (2016 à 2018) viderait la table. Gardée interne, jamais exposée.
- Tables : 1, version 5, 3 fichiers, 9.5 Mo, partitions : aucune.
- Schéma : review_id string, order_id string, review_score int, review_comment_title string, review_comment_message string, review_creation_date date, review_answer_ts timestamp, anomalies array<string>, ingestion_ts timestamp, source_file string, staged_at timestamp

### `staging/olist/geolocation`

- Format : delta. Produit par : data/stage_olist.py (service stage-olist).
- Transformations : Copies exactes écartées (261 831 sur 1 000 163) ; points hors du Brésil, îles comprises, en quarantaine.
- Clé : aucune (ligne entière).
- Données personnelles : Aucune (niveau du préfixe de code postal).
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Sans limite : historique Olist, clients pseudonymisés.
- Tables : 1, version 5, 3 fichiers, 14.0 Mo, partitions : aucune.
- Schéma : geolocation_zip_code_prefix string, geolocation_lat double, geolocation_lng double, geolocation_city string, geolocation_state string, anomalies array<string>, ingestion_ts timestamp, source_file string, staged_at timestamp

### `staging/olist/_quarantine`

- Format : delta. Produit par : data/stage_olist.py (service stage-olist).
- Transformations : Ligne source en JSON (après pseudonymisation), table d'origine et motifs de rejet.
- Clé : aucune (ligne entière).
- Données personnelles : Comme les tables d'origine, identifiant client déjà pseudonymisé.
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Sans limite : historique Olist, clients pseudonymisés.
- Tables : 1, version 5, 3 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : table string, record string, errors array<string>, ingestion_ts timestamp, source_file string, staged_at timestamp

### `staging/olist/_bilan`

- Format : delta. Produit par : data/stage_olist.py (service stage-olist).
- Transformations : Écrit en dernier : un lancement interrompu ne laisse pas de bilan.
- Clé : run_ts, table.
- Données personnelles : Aucune.
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Sans limite : historique Olist, clients pseudonymisés.
- Tables : 1, version 4, 2 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : run_ts timestamp, table string, ingestion_ts timestamp, source_file string, lus bigint, copies bigint, chargees bigint, quarantaine bigint, signalees bigint, rejets map<string,bigint>, anomalies map<string,bigint>

### `raw/catalog`

- Format : json. Produit par : data/load_catalog.py (conteneur batch).
- Transformations : Aucune. Un dossier horodaté par dépôt (ingestion_ts=...) et un _manifest.json : empreinte SHA-256, version du fichier, champs présents et nombre de produits.
- Clé : aucune (ligne entière).
- Données personnelles : Aucune.
- Exposition : Interne, jamais exposée : lue seulement par le staging (lake-staging) et la maintenance.
- Conservation : Sans limite : donnée de référence sans donnée personnelle, source de toute reprise du catalogue.
- Tables : 1, version 4, 1 fichiers, 0.0 Mo, partitions : ingestion_ts.
- Schéma : aquasave_catalog.json (24 enregistrements)

### `staging/catalog_products`

- Format : delta. Produit par : data/stage_catalog.py (service stage-catalog).
- Transformations : Champs lus en texte puis typés ; product_id et price_cents en entiers positifs ; statut active ou inactive ; description gardée telle quelle et attributs libres en texte JSON ; images laissées en zone raw. Bilan contrôlé à chaque lancement : lus = retenus + quarantaine.
- Clé : product_id.
- Données personnelles : Aucune.
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Recalculée en entier à chaque lancement depuis le dernier dépôt ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 31, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : product_id bigint, sku string, name string, category string, price_cents bigint, currency string, status string, description string, attributes string, ingestion_ts timestamp, source_file string, staged_at timestamp

### `staging/quarantine_catalog`

- Format : delta. Produit par : data/stage_catalog.py (service stage-catalog).
- Transformations : Un motif par fiche : champ obligatoire absent, product_id ou price_cents qui n'est pas un entier positif, statut inconnu, product_id en double (aucune des copies n'est retenue).
- Clé : aucune (ligne entière).
- Données personnelles : Aucune.
- Exposition : Interne, jamais exposée : équipe data seulement.
- Conservation : Recalculée en entier à chaque lancement ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 1, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : product_id string, sku string, name string, category string, price_cents string, currency string, status string, description string, attributes string, motif string, ingestion_ts timestamp, source_file string, staged_at timestamp

### `curated/olist/orders`

- Format : delta. Produit par : data/curate_olist.py (service curate-olist).
- Transformations : Nombre d'articles, montants articles, frais de port et payé ; amount_check (articles + port comparés au payé, à un centavo près) ; is_sale (ni canceled ni unavailable, avec articles) ; client pseudonymisé et État.
- Clé : order_id.
- Données personnelles : customer_key pseudonymisé et État du client.
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Sans limite : pas de donnée personnelle directe ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 1, 3 fichiers, 18.2 Mo, partitions : aucune.
- Schéma : order_id string, customer_id string, order_status string, order_purchase_ts timestamp, order_approved_ts timestamp, order_delivered_carrier_ts timestamp, order_delivered_customer_ts timestamp, order_estimated_delivery_date date, anomalies array<string>, customer_key string, customer_state string, items_count bigint, items_cents bigint, freight_cents bigint, paid_cents bigint, amount_check string, is_sale boolean, currency string, staging_run_ts timestamp, curated_at timestamp

### `curated/olist/sales`

- Format : delta. Produit par : data/curate_olist.py (service curate-olist).
- Transformations : Croisement commandes et catalogue par product_id ; date d'achat en UTC ; is_sale repris de la commande.
- Clé : order_id, order_item_id.
- Données personnelles : Aucune.
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Sans limite : pas de donnée personnelle directe ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 1, 3 fichiers, 8.9 Mo, partitions : aucune.
- Schéma : product_id string, order_id string, order_item_id int, seller_id string, shipping_limit_ts timestamp, price_cents bigint, freight_cents bigint, currency string, order_status string, order_purchase_ts timestamp, is_sale boolean, product_category_name string, category string, purchase_date date, staging_run_ts timestamp, curated_at timestamp

### `curated/olist/products`

- Format : delta. Produit par : data/curate_olist.py (service curate-olist).
- Transformations : category = traduction anglaise, sinon nom portugais, sinon unknown ; anomalies du staging gardées.
- Clé : product_id.
- Données personnelles : Aucune.
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Sans limite : pas de donnée personnelle directe ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 1, 3 fichiers, 1.4 Mo, partitions : aucune.
- Schéma : product_category_name string, product_id string, product_name_length int, product_description_length int, product_photos_qty int, product_weight_g int, product_length_cm int, product_height_cm int, product_width_cm int, anomalies array<string>, category string, staging_run_ts timestamp, curated_at timestamp

### `curated/events/orders`

- Format : delta. Produit par : data/curate_events.py (service curate-events).
- Transformations : Première création et première issue par commande (event_time puis event_id) : une confirmation republiée ne compte qu'une fois. Statut confirmee, paiement_refuse, echouee ou en_attente ; annulee (avec cancelled_at) quand order_cancelled suit une confirmation, une annulation sans commande payée part en quarantaine ; dernier paiement retenu. Une commande qui viole une règle métier part entière en quarantaine.
- Clé : order_id.
- Données personnelles : customer_id, identifiant interne du client, sans nom ni adresse.
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Recalculée en entier à chaque lancement depuis staging/events : suit sa conservation (1 an) ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 29, 3 fichiers, 1.1 Mo, partitions : aucune.
- Schéma : order_id string, customer_id string, currency string, total_cents bigint, items_count int, created_at timestamp, status string, outcome_at timestamp, outcome_status string, reason string, cancelled_at timestamp, payment_id string, payment_status string, source_events bigint, staging_run_ts timestamp, curated_at timestamp

### `curated/events/order_items`

- Format : delta. Produit par : data/curate_events.py (service curate-events).
- Transformations : Lignes de la création, numérotées dans l'ordre ; line_cents = quantité × prix unitaire ; leur somme égale total_cents (contrôlé à chaque lancement).
- Clé : order_id, line_no.
- Données personnelles : Aucune.
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Recalculée en entier à chaque lancement depuis staging/events : suit sa conservation (1 an) ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 29, 3 fichiers, 1.0 Mo, partitions : aucune.
- Schéma : order_id string, line_no int, product_id string, quantity bigint, unit_price_cents bigint, line_cents bigint, created_at timestamp, staging_run_ts timestamp, curated_at timestamp

### `curated/events/products`

- Format : delta. Produit par : data/curate_events.py (service curate-events).
- Transformations : product_id en texte, comme dans les lignes de commande. Table vide si le catalogue n'a pas encore été chargé en staging.
- Clé : product_id.
- Données personnelles : Aucune.
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Recalculée en entier à chaque lancement depuis staging/catalog_products ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 30, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : product_id string, sku string, name string, category string, price_cents bigint, currency string, status string, description string, attributes string, staging_run_ts timestamp, curated_at timestamp

### `curated/events/payments`

- Format : delta. Produit par : data/curate_events.py (service curate-events).
- Transformations : Premier événement par payment_id : un paiement republié est fusionné. payment_refunded passe un paiement accepté au statut refunded (avec refunded_at) ; un remboursement sans paiement accepté part en quarantaine. Le montant doit égaler le total de la commande, et la commande doit être connue et retenue, sinon quarantaine.
- Clé : payment_id.
- Données personnelles : Aucune : ni carte ni client.
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Recalculée en entier à chaque lancement depuis staging/events : suit sa conservation (1 an) ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 29, 1 fichiers, 0.3 Mo, partitions : aucune.
- Schéma : order_id string, payment_id string, amount_cents bigint, currency string, status string, reason string, event_type string, paid_at timestamp, refunded_at timestamp, source_events bigint, staging_run_ts timestamp, curated_at timestamp

### `curated/events/stock_movements`

- Format : delta. Produit par : data/curate_events.py (service curate-events).
- Transformations : Champs du payload en colonnes ; produit, entrepôt et disponible obligatoires, sinon quarantaine.
- Clé : event_id.
- Données personnelles : Aucune.
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Recalculée en entier à chaque lancement depuis staging/events : suit sa conservation (1 an) ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 29, 1 fichiers, 3.4 Mo, partitions : aucune.
- Schéma : event_id string, event_type string, event_time timestamp, product_id string, warehouse_id string, available_quantity bigint, quantity bigint, reservation_id string, order_id string, correlation_id string, staging_run_ts timestamp, curated_at timestamp

### `curated/events/warehouse_states`

- Format : delta. Produit par : data/curate_events.py (service curate-events).
- Transformations : fill_pct arrondi au-dessus, comme l'alerte de saturation ; un stock au-delà de la capacité part en quarantaine.
- Clé : event_id.
- Données personnelles : Aucune.
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Recalculée en entier à chaque lancement depuis staging/events : suit sa conservation (1 an) ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 29, 1 fichiers, 0.9 Mo, partitions : aucune.
- Schéma : event_id string, event_time timestamp, warehouse_id string, stock_quantity bigint, capacity_units bigint, fill_pct bigint, staging_run_ts timestamp, curated_at timestamp

### `curated/events/quarantine`

- Format : delta. Produit par : data/curate_events.py (service curate-events).
- Transformations : Motifs : champ obligatoire absent, issue sans création, somme des lignes différente du total, issues contradictoires, montant de l'issue différent de la création, paiement sans commande, commande en quarantaine, montant du paiement différent de la commande, stock au-delà de la capacité. Tous les événements d'une commande écartée y figurent avec le même motif.
- Clé : event_id.
- Données personnelles : Contenu des événements écartés, en clair.
- Exposition : Équipe data : lue par le compte analyst pour le contrôle qualité ; pas d'API.
- Conservation : Recalculée en entier à chaque lancement depuis staging/events : suit sa conservation (1 an) ; versions précédentes gardées 7 jours pour le time travel. Écart assumé avec les 30 jours de raw et de staging/quarantine_events : ceux-ci gardent des messages mal formés au contenu non contrôlé, alors que cette table ne contient que des événements valides en staging, un sous-ensemble de staging/events gardé 1 an. Elle est lisible par analyst, contrairement à staging/events ; dans le format des événements, la seule donnée client est customer_id, identifiant interne sans nom ni adresse.
- Tables : 1, version 28, 2 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : event_id string, event_type string, aggregate_id string, event_time timestamp, motif string, payload string, topic string, partition int, offset bigint, staging_run_ts timestamp, curated_at timestamp

### `consumption/orders_per_minute`

- Format : delta. Produit par : data/stream_orders.py (service spark-orders).
- Transformations : Contrôle des événements, seuls les order_confirmed en EUR (une autre devise ou une devise absente est écartée et comptée), déduplication par order_id dans le watermark de 10 minutes (un doublon ou une confirmation republiée ne compte qu'une fois), fenêtre d'une minute. Une ligne ajoutée à chaque mise à jour d'une minute, de façon idempotente par lot : la valeur courante d'une minute est le maximum enregistré. Chiffre d'affaires compté dès order_created (provisoire).
- Clé : window_start, updated_at.
- Données personnelles : Aucune.
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Sans limite : pas de donnée personnelle directe ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 1481, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : window_start timestamp, window_end timestamp, orders bigint, revenue_cents bigint, updated_at timestamp

### `consumption/t09/*/orders_per_minute`

- Format : delta. Produit par : data/validation/T09/validate.py.
- Transformations : Mêmes traitements que consumption/orders_per_minute.
- Clé : window_start.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 7, version 74, 7 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : window_start timestamp, window_end timestamp, orders bigint, revenue_cents bigint, updated_at timestamp

### `consumption/alerts`

- Format : delta. Produit par : data/alerts.py (service spark-alerts).
- Transformations : Mêmes contrôles (dont la devise EUR), déduplication par order_id et fenêtre d'une minute que consumption/orders_per_minute, mais sur les order_created (la charge, pas les ventes) ; une alerte par type et par minute au-delà de ORDER_PEAK_PER_MINUTE, mise à jour par MERGE idempotent tant que la minute se remplit.
- Clé : alert_id.
- Données personnelles : Aucune.
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Sans limite : pas de donnée personnelle directe ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 58, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : alert_id string, type string, severity string, window_start timestamp, window_end timestamp, value bigint, threshold bigint, message string, detected_at timestamp, updated_at timestamp

### `consumption/alerts_stock`

- Format : delta. Produit par : data/alerts.py (service spark-alerts, requête alerts_stock).
- Transformations : Mêmes contrôles que la quarantaine du staging, seuls les mouvements stock_reserved, stock_released, stock_confirmed et stock_adjusted ; déduplication par event_id dans un watermark de 2 minutes ; minimum du disponible par minute, produit et entrepôt ; alerte « attention » de 1 au seuil LOW_STOCK_THRESHOLD, « critique » à 0. Une ligne ajoutée à chaque mise à jour d'une minute, de façon idempotente par lot : la valeur courante d'une alerte est le minimum enregistré.
- Clé : alert_id, updated_at.
- Données personnelles : Aucune.
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Sans limite : pas de donnée personnelle directe ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 54, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : alert_id string, type string, severity string, product_id bigint, warehouse_id bigint, window_start timestamp, window_end timestamp, value bigint, threshold bigint, message string, updated_at timestamp

### `consumption/preuve-alertes/*/alerts`

- Format : delta. Produit par : data/validation/alerts/validate.py.
- Transformations : Mêmes traitements que consumption/alerts.
- Clé : alert_id.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 11, version 5, 13 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : alert_id string, type string, severity string, window_start timestamp, window_end timestamp, value bigint, threshold bigint, message string, detected_at timestamp, updated_at timestamp

### `consumption/preuve-alertes/*/alerts_stock`

- Format : delta. Produit par : data/validation/alerts/validate.py.
- Transformations : Mêmes traitements que consumption/alerts_stock.
- Clé : alert_id, updated_at.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 8, version 0, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : alert_id string, type string, severity string, product_id bigint, warehouse_id bigint, window_start timestamp, window_end timestamp, value bigint, threshold bigint, message string, updated_at timestamp

### `consumption/preuve-stock-alertes/*/alerts_stock`

- Format : delta. Produit par : data/validation/stock-alerts/validate.py.
- Transformations : Mêmes traitements que consumption/alerts_stock.
- Clé : alert_id, updated_at.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 10, version 146, 9 fichiers, 0.1 Mo, partitions : aucune.
- Schéma : alert_id string, type string, severity string, product_id bigint, warehouse_id bigint, window_start timestamp, window_end timestamp, value bigint, threshold bigint, message string, updated_at timestamp

### `consumption/preuve-stock-alertes/*/alerts`

- Format : delta. Produit par : data/validation/stock-alerts/validate.py.
- Transformations : Mêmes traitements que consumption/alerts.
- Clé : alert_id.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 10, version 1, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : alert_id string, type string, severity string, window_start timestamp, window_end timestamp, value bigint, threshold bigint, message string, detected_at timestamp, updated_at timestamp

### `consumption/warehouse_fill`

- Format : delta. Produit par : data/alerts.py (service spark-alerts, requête warehouse_fill).
- Transformations : Mêmes contrôles que la quarantaine du staging, seuls les warehouse_stock_updated avec warehouse_id, stock_quantity et capacity_units ; déduplication par event_id dans un watermark de 2 minutes ; taux = stock ÷ capacité arrondi au pourcent supérieur ; par minute et entrepôt, pic du taux et dernier état par event_ts ; alerte « attention » au-dessus de WAREHOUSE_FILL_THRESHOLD_PCT, « critique » à 100 %. Une ligne ajoutée à chaque mise à jour d'une minute, de façon idempotente par lot : l'état courant d'une minute est la ligne la plus récente.
- Clé : warehouse_id, window_start, updated_at.
- Données personnelles : Aucune.
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Sans limite : pas de donnée personnelle directe ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 66, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : warehouse_id bigint, window_start timestamp, window_end timestamp, peak_fill_pct bigint, stock_quantity bigint, capacity_units bigint, last_event_at timestamp, threshold bigint, alert_id string, severity string, message string, updated_at timestamp

### `consumption/payment_failures`

- Format : delta. Produit par : data/payment_failures.py (service payment-failures, consommateur Kafka hors Spark, seul écrivain de la table).
- Transformations : Contrôle de l'enveloppe comme le staging ; déduplication par payment_id dans un watermark de 2 minutes (un paiement republié avec un nouvel event_id ne compte qu'une fois, un paiement en retard de plus de 2 minutes est écarté) ; montant en value, minute du refus en fenêtre ; compaction par le consommateur au-delà de 20 fichiers.
- Clé : alert_id.
- Données personnelles : Aucune : identifiants de paiement et de commande, sans client.
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Sans limite : pas de donnée personnelle directe ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 47, 7 fichiers, 0.1 Mo, partitions : aucune.
- Schéma : alert_id string, type string, severity string, payment_id string, order_id string, window_start timestamp, window_end timestamp, value bigint, threshold bigint, reason string, message string, event_at timestamp, updated_at timestamp

### `consumption/payment_peaks`

- Format : delta. Produit par : data/stream_payments.py (service spark-payments).
- Transformations : Mêmes contrôle et déduplication que consumption/payment_failures ; fenêtre d'une minute sur l'heure de l'événement ; alerte critique quand les refus dépassent PAYMENT_FAILURE_PEAK_PER_MINUTE (20).
- Clé : window_start, updated_at.
- Données personnelles : Aucune (agrégat).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Sans limite : pas de donnée personnelle directe ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 71, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : window_start timestamp, window_end timestamp, payments bigint, failures bigint, threshold bigint, alert_id string, severity string, message string, updated_at timestamp

### `consumption/cart_sessions`

- Format : delta. Produit par : data/alerts.py (service spark-alerts, requête cart_sessions).
- Transformations : Mêmes contrôles que la quarantaine du staging, seuls les cart_updated et checkout_started avec session_id, items_count et cart_total_cents ; déduplication par event_id dans un watermark de 10 minutes (un événement plus en retard est écarté et compté) ; fenêtre de session de CART_SESSION_GAP_MINUTES (30) par session_id ; nombre de mises à jour, passage en caisse, dernier panier par event_ts ; alerte « attention » pour une session avec au moins une mise à jour et sans passage en caisse. Ajout idempotent par lot.
- Clé : session_id, window_start.
- Données personnelles : customer_id, identifiant interne du client, null pour un visiteur ; session_id technique, sans nom ni adresse.
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : 1 an après le début de la session (window_start), par purge-lake, comme staging/events dont elle dérive : elle garde customer_id. Purge avec spark-alerts arrêté, seul écrivain de la table ; fichiers effacés par le VACUUM suivant.
- Tables : 1, version 6, 1 fichiers, 0.1 Mo, partitions : aucune.
- Schéma : session_id string, window_start timestamp, window_end timestamp, updates bigint, checked_out boolean, items_count bigint, cart_total_cents bigint, customer_id bigint, last_event_at timestamp, alert_id string, severity string, message string, updated_at timestamp

### `consumption/preuve-alertes/*/warehouse_fill`

- Format : delta. Produit par : data/validation/alerts/validate.py.
- Transformations : Mêmes traitements que consumption/warehouse_fill.
- Clé : warehouse_id, window_start, updated_at.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 8, version 0, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : warehouse_id bigint, window_start timestamp, window_end timestamp, peak_fill_pct bigint, stock_quantity bigint, capacity_units bigint, last_event_at timestamp, threshold bigint, alert_id string, severity string, message string, updated_at timestamp

### `consumption/preuve-alertes/*/cart_sessions`

- Format : delta. Produit par : data/validation/alerts/validate.py.
- Transformations : Mêmes traitements que consumption/cart_sessions.
- Clé : session_id, window_start.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 7, version 0, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : session_id string, window_start timestamp, window_end timestamp, updates bigint, checked_out boolean, items_count bigint, cart_total_cents bigint, customer_id bigint, last_event_at timestamp, alert_id string, severity string, message string, updated_at timestamp

### `consumption/preuve-stock-alertes/*/warehouse_fill`

- Format : delta. Produit par : data/validation/stock-alerts/validate.py.
- Transformations : Mêmes traitements que consumption/warehouse_fill.
- Clé : warehouse_id, window_start, updated_at.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 8, version 35, 11 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : warehouse_id bigint, window_start timestamp, window_end timestamp, peak_fill_pct bigint, stock_quantity bigint, capacity_units bigint, last_event_at timestamp, threshold bigint, alert_id string, severity string, message string, updated_at timestamp

### `consumption/preuve-stock-alertes/*/cart_sessions`

- Format : delta. Produit par : data/validation/stock-alerts/validate.py.
- Transformations : Mêmes traitements que consumption/cart_sessions.
- Clé : session_id, window_start.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 7, version 0, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : session_id string, window_start timestamp, window_end timestamp, updates bigint, checked_out boolean, items_count bigint, cart_total_cents bigint, customer_id bigint, last_event_at timestamp, alert_id string, severity string, message string, updated_at timestamp

### `consumption/preuve-entrepots/*/warehouse_fill`

- Format : delta. Produit par : data/validation/warehouse-fill/validate.py.
- Transformations : Mêmes traitements que consumption/warehouse_fill.
- Clé : warehouse_id, window_start, updated_at.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 7, version 277, 9 fichiers, 0.1 Mo, partitions : aucune.
- Schéma : warehouse_id bigint, window_start timestamp, window_end timestamp, peak_fill_pct bigint, stock_quantity bigint, capacity_units bigint, last_event_at timestamp, threshold bigint, alert_id string, severity string, message string, updated_at timestamp

### `consumption/preuve-entrepots/*/alerts`

- Format : delta. Produit par : data/validation/warehouse-fill/validate.py.
- Transformations : Mêmes traitements que consumption/alerts.
- Clé : alert_id.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 7, version 1, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : alert_id string, type string, severity string, window_start timestamp, window_end timestamp, value bigint, threshold bigint, message string, detected_at timestamp, updated_at timestamp

### `consumption/preuve-entrepots/*/alerts_stock`

- Format : delta. Produit par : data/validation/warehouse-fill/validate.py.
- Transformations : Mêmes traitements que consumption/alerts_stock.
- Clé : alert_id, updated_at.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 7, version 0, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : alert_id string, type string, severity string, product_id bigint, warehouse_id bigint, window_start timestamp, window_end timestamp, value bigint, threshold bigint, message string, updated_at timestamp

### `consumption/preuve-entrepots/*/cart_sessions`

- Format : delta. Produit par : data/validation/warehouse-fill/validate.py.
- Transformations : Mêmes traitements que consumption/cart_sessions.
- Clé : session_id, window_start.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 5, version 0, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : session_id string, window_start timestamp, window_end timestamp, updates bigint, checked_out boolean, items_count bigint, cart_total_cents bigint, customer_id bigint, last_event_at timestamp, alert_id string, severity string, message string, updated_at timestamp

### `consumption/preuve-streaming/*/orders_per_minute`

- Format : delta. Produit par : data/validation/streaming/validate.py.
- Transformations : Mêmes traitements que consumption/orders_per_minute.
- Clé : window_start.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 22, version 63, 259 fichiers, 0.4 Mo, partitions : aucune.
- Schéma : window_start timestamp, window_end timestamp, orders bigint, revenue_cents bigint, updated_at timestamp

### `consumption/preuve-lag/*/orders_per_minute`

- Format : delta. Produit par : data/validation/lag/validate.py.
- Transformations : Mêmes traitements que consumption/orders_per_minute.
- Clé : window_start.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 18, version 44, 590 fichiers, 1.0 Mo, partitions : aucune.
- Schéma : window_start timestamp, window_end timestamp, orders bigint, revenue_cents bigint, updated_at timestamp

### `consumption/preuve-replication/*/orders_per_minute`

- Format : delta. Produit par : data/validation/kafka-replication/validate.py.
- Transformations : Mêmes traitements que consumption/orders_per_minute.
- Clé : window_start.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 8, version 41, 262 fichiers, 0.4 Mo, partitions : aucune.
- Schéma : window_start timestamp, window_end timestamp, orders bigint, revenue_cents bigint, updated_at timestamp

### `raw/preuve-raw-staging/*/kafka_events`

- Format : delta. Produit par : data/validation/raw-staging/validate.py.
- Transformations : Mêmes traitements que raw/kafka_events.
- Clé : topic, partition, offset.
- Données personnelles : Aucune (données de test).
- Exposition : Interne, jamais exposée : lue seulement par le staging (lake-staging) et la maintenance.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 14, version 52, 145 fichiers, 481.6 Mo, partitions : topic, kafka_date.
- Schéma : topic string, partition int, offset bigint, kafka_ts timestamp, key binary, value binary, schema_version int, ingested_at timestamp, kafka_date date

### `staging/preuve-raw-staging/*/events`

- Format : delta. Produit par : data/validation/raw-staging/validate.py.
- Transformations : Mêmes traitements que staging/events.
- Clé : event_id.
- Données personnelles : Aucune (données de test).
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 13, version 8, 17 fichiers, 360.1 Mo, partitions : aucune.
- Schéma : event_id string, event_type string, schema_version int, event_time timestamp, aggregate_id string, correlation_id string, payload string, topic string, partition int, offset bigint, kafka_ts timestamp, staged_at timestamp

### `staging/preuve-raw-staging/*/quarantine_events`

- Format : delta. Produit par : data/validation/raw-staging/validate.py.
- Transformations : Mêmes traitements que staging/quarantine_events.
- Clé : topic, partition, offset.
- Données personnelles : Aucune (données de test).
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 13, version 8, 12 fichiers, 0.6 Mo, partitions : aucune.
- Schéma : topic string, partition int, offset bigint, kafka_ts timestamp, key binary, value binary, errors array<string>, quarantined_at timestamp

### `consumption/preuve-raw-staging/*/orders_per_minute`

- Format : delta. Produit par : data/validation/raw-staging/validate.py.
- Transformations : Mêmes traitements que consumption/orders_per_minute.
- Clé : window_start, updated_at.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 14, version 36, 13 fichiers, 0.1 Mo, partitions : aucune.
- Schéma : window_start timestamp, window_end timestamp, orders bigint, revenue_cents bigint, updated_at timestamp

### `consumption/olist_sales_daily`

- Format : delta. Produit par : data/curate_olist.py (service curate-olist).
- Transformations : Ventes seulement (is_sale) ; chiffre d'affaires = prix hors frais de port (définition provisoire) ; une commande sur deux catégories compte dans chacune.
- Clé : purchase_date, category.
- Données personnelles : Aucune (agrégat).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Sans limite : pas de donnée personnelle directe ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 7, 1 fichiers, 0.3 Mo, partitions : aucune.
- Schéma : purchase_date date, category string, orders bigint, items bigint, revenue_cents bigint, freight_cents bigint, currency string, staging_run_ts timestamp, curated_at timestamp

### `consumption/sales_daily`

- Format : delta. Produit par : data/curate_events.py (service curate-events).
- Transformations : Commandes confirmées et échouées de curated/events/orders, rangées au jour de leur issue comme le KPI temps réel ; panier moyen et part des échecs arrondis au plus proche, demi vers le haut.
- Clé : sales_date, currency.
- Données personnelles : Aucune (agrégat).
- Exposition : Exposable : lisible par l'API Dashboard (lake-api) et le compte analyst ; servie par aucune route.
- Conservation : Sans limite : agrégat sans donnée personnelle ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 29, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : sales_date date, currency string, orders bigint, revenue_cents bigint, failed_orders bigint, average_basket_cents bigint, failed_pct double, staging_run_ts timestamp, curated_at timestamp

### `consumption/sales_daily_category`

- Format : delta. Produit par : data/curate_events.py (service curate-events).
- Transformations : Lignes des commandes confirmées, rangées au jour de leur issue comme sales_daily ; catégorie lue dans le catalogue, unknown si le produit n'y est pas ; une commande sur deux catégories compte dans chacune. La somme des catégories d'un jour égale le chiffre d'affaires de sales_daily (contrôlé à chaque lancement).
- Clé : sales_date, category, currency.
- Données personnelles : Aucune (agrégat).
- Exposition : Exposable : lisible par l'API Dashboard (lake-api) et le compte analyst ; servie par aucune route.
- Conservation : Sans limite : agrégat sans donnée personnelle ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 29, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : sales_date date, category string, currency string, orders bigint, quantity bigint, revenue_cents bigint, staging_run_ts timestamp, curated_at timestamp

### `consumption/features/olist_products`

- Format : delta. Produit par : data/features_olist.py (service features-olist).
- Transformations : Ventes seulement (is_sale), une ligne par commande et produit. Un instantané au 1er de chaque mois, 0 h UTC, ne voit que les ventes strictement antérieures : un produit n'y apparaît qu'après sa première vente. Prix moyen par article, arrondi au centavo ; popularité en commandes distinctes.
- Clé : as_of, product_id.
- Données personnelles : Aucune (agrégat par produit).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Sans limite : historique Olist (une purge sur as_of effacerait tout, les dates datant de 2016 à 2018) ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 4, 1 fichiers, 6.4 Mo, partitions : aucune.
- Schéma : as_of date, product_id string, category string, avg_price_cents bigint, orders_30d bigint, orders_90d bigint, orders_365d bigint, orders_total bigint, first_sale_ts timestamp, currency string, curated_run_ts timestamp, computed_at timestamp

### `consumption/features/olist_copurchase`

- Format : delta. Produit par : data/features_olist.py (service features-olist).
- Transformations : Ventes seulement (is_sale), produits distincts d'une même commande ; chaque paire est rangée dans les deux sens. Même règle point-in-time que olist_products.
- Clé : as_of, product_id, other_product_id.
- Données personnelles : Aucune : paires de produits, sans identifiant de client ni de commande.
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Sans limite : historique Olist ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 4, 1 fichiers, 0.6 Mo, partitions : aucune.
- Schéma : as_of date, product_id string, other_product_id string, orders bigint, curated_run_ts timestamp, computed_at timestamp

### `consumption/reco/olist_evaluation`

- Format : delta. Produit par : data/reco_olist.py (service reco-olist).
- Transformations : Coupures au 1er mars et au 1er juin 2018, trois mois de test chacune. Un cas = un produit d'une commande d'au moins deux produits, les autres produits étant la cible. Le modèle ne lit que l'instantané de la coupure. Intervalle de Wilson à 95 % ; un modèle est retenu s'il bat la popularité aux deux coupures sans recouvrement des intervalles.
- Clé : cutoff, model, k.
- Données personnelles : Aucune (compteurs).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Réécrite à chaque lancement ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 3, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : cutoff date, test_end date, model string, k int, window_days int, cases bigint, hits bigint, hit_rate double, ci_low double, ci_high double, category_hits bigint, category_hit_rate double, recommended_products bigint, known_products bigint, coverage double, unreachable bigint, beats_popularity boolean, adopted boolean, served boolean, features_version int, copurchase_version int, computed_at timestamp

### `consumption/reco/olist_recommendations`

- Format : delta. Produit par : data/reco_olist.py (service reco-olist).
- Transformations : Co-achats les plus fréquents, puis produits populaires de la même catégorie, puis produits populaires, sans le produit lui-même ni doublon. Popularité sur la fenêtre choisie à la première coupure ; seuls les produits vendus dans cette fenêtre sont proposés par catégorie ou popularité.
- Clé : as_of, product_id, rank.
- Données personnelles : Aucune : identifiants de produits.
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Réécrite à chaque lancement ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 3, 1 fichiers, 1.6 Mo, partitions : aucune.
- Schéma : as_of date, product_id string, rank int, recommended_id string, reason string, model string, window_days int, features_version int, copurchase_version int, computed_at timestamp

### `consumption/features/aquasave_products`

- Format : delta. Produit par : data/reco_aquasave.py (service reco-aquasave).
- Transformations : Commandes confirmées strictement avant l'instantané (as_of, à 0 h UTC), dans la devise de la fiche ; un produit jamais vendu reste présent, à zéro, au prix du catalogue. Instantané daté du lendemain du calcul.
- Clé : as_of, product_id.
- Données personnelles : Aucune (compteurs par produit).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) pour GET /v1/recommendations, et par le compte analyst.
- Conservation : Réécrite à chaque lancement ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 29, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : as_of date, product_id bigint, category string, avg_price_cents bigint, currency string, orders_30d bigint, orders_90d bigint, orders_365d bigint, orders_total bigint, curated_run_ts timestamp, computed_at timestamp

### `consumption/features/aquasave_embeddings`

- Format : delta. Produit par : data/reco_aquasave.py (service reco-aquasave).
- Transformations : Texte = nom, description et attributs, sans la catégorie. Vecteur calculé par un modèle d'embedding multilingue embarqué dans l'image, sans appel réseau.
- Clé : as_of, product_id.
- Données personnelles : Aucune : texte des fiches produit.
- Exposition : Interne : lue par la preuve et le compte analyst ; pas d'API.
- Conservation : Réécrite à chaque lancement ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 29, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : as_of date, product_id bigint, text string, embedding array<float>, embedding_model string, curated_run_ts timestamp, computed_at timestamp

### `consumption/reco/aquasave_recommendations`

- Format : delta. Produit par : data/reco_aquasave.py (service reco-aquasave).
- Transformations : Les 4 fiches actives les plus proches par similarité cosinus des vecteurs, puis les produits vendus de la même catégorie, puis les plus vendus, sans le produit lui-même ni doublon. Popularité sur 365 jours, la fenêtre choisie sur Olist.
- Clé : as_of, product_id, rank.
- Données personnelles : Aucune : identifiants de produits.
- Exposition : Exposable : lue par l'API Dashboard (lake-api) pour GET /v1/recommendations, et par le compte analyst.
- Conservation : Réécrite à chaque lancement ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 29, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : as_of date, product_id bigint, rank int, recommended_id bigint, reason string, similarity double, model string, window_days int, embedding_model string, curated_run_ts timestamp, computed_at timestamp

### `consumption/reco/aquasave_catalog`

- Format : delta. Produit par : data/reco_aquasave.py (service reco-aquasave).
- Transformations : product_id en entier, statut repris tel quel.
- Clé : product_id.
- Données personnelles : Aucune.
- Exposition : Exposable : lue par l'API Dashboard (lake-api) pour GET /v1/recommendations.
- Conservation : Réécrite à chaque lancement ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 29, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : product_id bigint, status string, curated_run_ts timestamp, computed_at timestamp

### `consumption/olist_quality`

- Format : delta. Produit par : data/quality_olist.py (service quality-olist).
- Transformations : Bilan, présence, unicité des clés, colonnes obligatoires, taux de quarantaine, même lancement ; contrôles entre tables informatifs.
- Clé : run_ts, table, controle.
- Données personnelles : Aucune.
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Sans limite : pas de donnée personnelle directe ; versions précédentes gardées 7 jours pour le time travel.
- Tables : 1, version 4, 2 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : run_ts timestamp, staging_run_ts timestamp, table string, controle string, valeur string, seuil string, etat string

### `consumption/data_catalog`

- Format : delta. Produit par : data/build_catalog.py (service build-catalog).
- Transformations : Description écrite à la main, complétée par le schéma, le nombre de lignes, la version, la dernière écriture, les fichiers et la taille.
- Clé : chemin.
- Données personnelles : Aucune.
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Réécrite à chaque lancement ; versions précédentes gardées 30 jours par Delta.
- Tables : 1, version 36, 1 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : chemin string, zone string, format string, description string, origine string, responsable string, frequence string, produit_par string, transformations string, cle string, donnees_personnelles string, exposition string, conservation string, tables int, lignes bigint, version bigint, derniere_ecriture timestamp, fichiers bigint, octets bigint, partitions string, schema string, catalogue_le timestamp

### `raw/preuve-curated-events/*/kafka_events`

- Format : delta. Produit par : data/validation/curated-events/validate.py.
- Transformations : Mêmes traitements que raw/kafka_events.
- Clé : topic, partition, offset.
- Données personnelles : Aucune (données de test).
- Exposition : Interne, jamais exposée : lue seulement par le staging (lake-staging) et la maintenance.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 5, version 8, 84 fichiers, 3.8 Mo, partitions : topic, kafka_date.
- Schéma : topic string, partition int, offset bigint, kafka_ts timestamp, key binary, value binary, schema_version int, ingested_at timestamp, kafka_date date

### `staging/preuve-curated-events/*/events`

- Format : delta. Produit par : data/validation/curated-events/validate.py.
- Transformations : Mêmes traitements que staging/events.
- Clé : event_id.
- Données personnelles : Aucune (données de test).
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 5, version 5, 16 fichiers, 2.8 Mo, partitions : aucune.
- Schéma : event_id string, event_type string, schema_version int, event_time timestamp, aggregate_id string, correlation_id string, payload string, topic string, partition int, offset bigint, kafka_ts timestamp, staged_at timestamp

### `staging/preuve-curated-events/*/quarantine_events`

- Format : delta. Produit par : data/validation/curated-events/validate.py.
- Transformations : Mêmes traitements que staging/quarantine_events.
- Clé : topic, partition, offset.
- Données personnelles : Aucune (données de test).
- Exposition : Interne, jamais exposée : lue seulement par la zone curated (lake-curated) et la maintenance.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 5, version 6, 22 fichiers, 0.1 Mo, partitions : aucune.
- Schéma : topic string, partition int, offset bigint, kafka_ts timestamp, key binary, value binary, errors array<string>, quarantined_at timestamp

### `curated/preuve-curated-events/*/orders`

- Format : delta. Produit par : data/validation/curated-events/validate.py.
- Transformations : Mêmes traitements que curated/events/orders.
- Clé : order_id.
- Données personnelles : Aucune (données de test).
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 4, version 2, 4 fichiers, 0.3 Mo, partitions : aucune.
- Schéma : order_id string, customer_id string, currency string, total_cents bigint, items_count int, created_at timestamp, status string, outcome_at timestamp, outcome_status string, reason string, payment_id string, payment_status string, source_events bigint, staging_run_ts timestamp, curated_at timestamp

### `curated/preuve-curated-events/*/order_items`

- Format : delta. Produit par : data/validation/curated-events/validate.py.
- Transformations : Mêmes traitements que curated/events/order_items.
- Clé : order_id, line_no.
- Données personnelles : Aucune (données de test).
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 4, version 2, 4 fichiers, 0.2 Mo, partitions : aucune.
- Schéma : order_id string, line_no int, product_id string, quantity bigint, unit_price_cents bigint, line_cents bigint, created_at timestamp, staging_run_ts timestamp, curated_at timestamp

### `curated/preuve-curated-events/*/products`

- Format : delta. Produit par : data/validation/curated-events/validate.py.
- Transformations : Mêmes traitements que curated/events/products.
- Clé : product_id.
- Données personnelles : Aucune.
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 3, version 1, 3 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : product_id string, sku string, name string, category string, price_cents bigint, currency string, status string, staging_run_ts timestamp, curated_at timestamp

### `curated/preuve-curated-events/*/payments`

- Format : delta. Produit par : data/validation/curated-events/validate.py.
- Transformations : Mêmes traitements que curated/events/payments.
- Clé : payment_id.
- Données personnelles : Aucune (données de test).
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 4, version 2, 4 fichiers, 0.2 Mo, partitions : aucune.
- Schéma : order_id string, payment_id string, amount_cents bigint, currency string, status string, reason string, event_type string, paid_at timestamp, source_events bigint, staging_run_ts timestamp, curated_at timestamp

### `curated/preuve-curated-events/*/stock_movements`

- Format : delta. Produit par : data/validation/curated-events/validate.py.
- Transformations : Mêmes traitements que curated/events/stock_movements.
- Clé : event_id.
- Données personnelles : Aucune (données de test).
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 4, version 2, 7 fichiers, 0.3 Mo, partitions : aucune.
- Schéma : event_id string, event_type string, event_time timestamp, product_id string, warehouse_id string, available_quantity bigint, quantity bigint, reservation_id string, order_id string, correlation_id string, staging_run_ts timestamp, curated_at timestamp

### `curated/preuve-curated-events/*/warehouse_states`

- Format : delta. Produit par : data/validation/curated-events/validate.py.
- Transformations : Mêmes traitements que curated/events/warehouse_states.
- Clé : event_id.
- Données personnelles : Aucune (données de test).
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 4, version 2, 7 fichiers, 0.1 Mo, partitions : aucune.
- Schéma : event_id string, event_time timestamp, warehouse_id string, stock_quantity bigint, capacity_units bigint, fill_pct bigint, staging_run_ts timestamp, curated_at timestamp

### `curated/preuve-curated-events/*/quarantine`

- Format : delta. Produit par : data/validation/curated-events/validate.py.
- Transformations : Mêmes traitements que curated/events/quarantine.
- Clé : event_id.
- Données personnelles : Aucune (données de test).
- Exposition : Équipe data : lecture par le compte analyst ; pas d'API.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 4, version 2, 16 fichiers, 0.1 Mo, partitions : aucune.
- Schéma : event_id string, event_type string, aggregate_id string, event_time timestamp, motif string, payload string, topic string, partition int, offset bigint, staging_run_ts timestamp, curated_at timestamp

### `consumption/preuve-curated-events/*/sales_daily`

- Format : delta. Produit par : data/validation/curated-events/validate.py.
- Transformations : Mêmes traitements que consumption/sales_daily.
- Clé : sales_date, currency.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lisible par l'API Dashboard (lake-api) et le compte analyst ; servie par aucune route.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 4, version 2, 4 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : sales_date date, currency string, orders bigint, revenue_cents bigint, failed_orders bigint, average_basket_cents bigint, failed_pct double, staging_run_ts timestamp, curated_at timestamp

### `consumption/preuve-curated-events/*/sales_daily_category`

- Format : delta. Produit par : data/validation/curated-events/validate.py.
- Transformations : Mêmes traitements que consumption/sales_daily_category.
- Clé : sales_date, category, currency.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lisible par l'API Dashboard (lake-api) et le compte analyst ; servie par aucune route.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 3, version 1, 3 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : sales_date date, category string, currency string, orders bigint, quantity bigint, revenue_cents bigint, staging_run_ts timestamp, curated_at timestamp

### `consumption/preuve-curated-events/*/orders_per_minute`

- Format : delta. Produit par : data/validation/curated-events/validate.py.
- Transformations : Mêmes traitements que consumption/orders_per_minute.
- Clé : window_start, updated_at.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 5, version 28, 108 fichiers, 0.2 Mo, partitions : aucune.
- Schéma : window_start timestamp, window_end timestamp, orders bigint, revenue_cents bigint, updated_at timestamp

### `consumption/preuve-paiements/*/payment_failures`

- Format : delta. Produit par : data/validation/payment-alerts/validate.py.
- Transformations : Mêmes traitements que consumption/payment_failures.
- Clé : alert_id.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 32, version 521, 1069 fichiers, 7.6 Mo, partitions : aucune.
- Schéma : alert_id string, type string, severity string, payment_id string, order_id string, window_start timestamp, window_end timestamp, value bigint, threshold bigint, reason string, message string, event_at timestamp, updated_at timestamp

### `consumption/preuve-paiements/*/payment_peaks`

- Format : delta. Produit par : data/validation/payment-alerts/validate.py.
- Transformations : Mêmes traitements que consumption/payment_peaks.
- Clé : window_start, updated_at.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 26, version 185, 808 fichiers, 2.1 Mo, partitions : aucune.
- Schéma : window_start timestamp, window_end timestamp, payments bigint, failures bigint, threshold bigint, alert_id string, severity string, message string, updated_at timestamp

### `consumption/preuve-paiements/*/alerts`

- Format : delta. Produit par : data/validation/payment-alerts/validate.py.
- Transformations : Aucune : table vide.
- Clé : alert_id.
- Données personnelles : Aucune.
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 26, version 0, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : alert_id string, type string, severity string, window_start timestamp, window_end timestamp, value bigint, threshold bigint, message string, detected_at timestamp, updated_at timestamp

### `consumption/preuve-paniers/*/cart_sessions`

- Format : delta. Produit par : data/validation/cart-abandonment/validate.py.
- Transformations : Mêmes traitements que consumption/cart_sessions.
- Clé : session_id, window_start.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 8, version 16, 257 fichiers, 1.3 Mo, partitions : aucune.
- Schéma : session_id string, window_start timestamp, window_end timestamp, updates bigint, checked_out boolean, items_count bigint, cart_total_cents bigint, customer_id bigint, last_event_at timestamp, alert_id string, severity string, message string, updated_at timestamp

### `consumption/preuve-paniers/*/alerts`

- Format : delta. Produit par : data/validation/cart-abandonment/validate.py.
- Transformations : Mêmes traitements que consumption/alerts.
- Clé : alert_id.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 8, version 1, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : alert_id string, type string, severity string, window_start timestamp, window_end timestamp, value bigint, threshold bigint, message string, detected_at timestamp, updated_at timestamp

### `consumption/preuve-paniers/*/alerts_stock`

- Format : delta. Produit par : data/validation/cart-abandonment/validate.py.
- Transformations : Mêmes traitements que consumption/alerts_stock.
- Clé : alert_id, updated_at.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 8, version 0, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : alert_id string, type string, severity string, product_id bigint, warehouse_id bigint, window_start timestamp, window_end timestamp, value bigint, threshold bigint, message string, updated_at timestamp

### `consumption/preuve-paniers/*/warehouse_fill`

- Format : delta. Produit par : data/validation/cart-abandonment/validate.py.
- Transformations : Mêmes traitements que consumption/warehouse_fill.
- Clé : warehouse_id, window_start, updated_at.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 8, version 0, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : warehouse_id bigint, window_start timestamp, window_end timestamp, peak_fill_pct bigint, stock_quantity bigint, capacity_units bigint, last_event_at timestamp, threshold bigint, alert_id string, severity string, message string, updated_at timestamp

### `consumption/preuve-paniers/*/orders_per_minute`

- Format : delta. Produit par : data/validation/cart-abandonment/validate.py.
- Transformations : Aucune : table vide.
- Clé : window_start, updated_at.
- Données personnelles : Aucune (données de test).
- Exposition : Exposable : lue par l'API Dashboard (lake-api) et le compte analyst.
- Conservation : Le temps du projet : au rendu, le dernier run réussi de chaque preuve est gardé comme pièce du dossier jusqu'à la fin de l'évaluation, puis supprimé ; les autres runs sont supprimés au rendu, tables et checkpoints.
- Tables : 8, version 0, 0 fichiers, 0.0 Mo, partitions : aucune.
- Schéma : window_start timestamp, window_end timestamp, orders bigint, revenue_cents bigint, updated_at timestamp
