# ADR-003 : Lakehouse sur MinIO et Delta Lake, quatre zones et gouvernance

- Statut : proposé par Idriss, à valider en équipe (droits par zone à valider avec Ikram)
- Date : 4 décembre 2026, mis à jour le 17 décembre 2026 (batch automatique, catalogue lu dans le service)
- Volet : 2, Data Lake et Lakehouse (compétences C1.3 et C2.3)

## Contexte

Le lake reçoit deux sortes de données :

- les événements Kafka des services, en continu (commandes, paiements, stocks, livraisons, catalogue, clics) ;
- l'historique Olist, en batch : 9 fichiers CSV, 1,5 million d'enregistrements, en heure de São Paulo et en BRL.

Il doit servir le dashboard (chiffres du jour, alertes), l'analyse multisource (commandes croisées avec le catalogue par `product_id`) et, plus tard, le feature store.

L'énoncé impose des fichiers dans MinIO ou S3, quatre zones, Delta Lake ou Iceberg avec un retour à une version antérieure, Spark pour transformer, une qualité automatique avec quarantaine, un catalogue (origine, responsable, date de mise à jour) et la pseudonymisation de l'identifiant client dès staging. Tout doit démarrer avec le `docker-compose.yml` sur un seul poste.

## Options étudiées

**Stockage.**

| Option | Pour | Contre |
|---|---|---|
| **MinIO** | API S3 : même code qu'en production sur S3 ; local et gratuit ; politiques d'accès au format IAM | un seul nœud en démo ; image officielle plus publiée |
| S3 (AWS) | géré, durable | compte cloud, coût, pas de démo hors ligne |
| HDFS | historique de Spark | lourd, en recul face au stockage objet |

L'image officielle `minio/minio` n'étant plus publiée, nous utilisons le fork `pgsty/minio`, qui garde le même binaire, à une version figée.

**Format de table.**

| Option | Pour | Contre |
|---|---|---|
| **Delta Lake** | journal de transactions rangé avec les données, sans service en plus ; intégré à Spark 3.5 ; lisible sans Spark par `deltalake` (API légère) ; time travel, `RESTORE`, `OPTIMIZE`, `VACUUM` | sur S3, un seul écrivain par table sans verrou externe |
| Iceberg | multi-moteurs, évolution de partitions | demande un catalogue (REST, Hive ou Nessie) : un composant de plus à faire tourner |
| Parquet seul | le plus simple | pas de transaction, pas de version : une écriture interrompue laisse une table à moitié écrite |

**Découpage des zones.** Un bucket par zone plutôt qu'un bucket unique avec des préfixes : les droits se donnent alors par bucket, simplement et lisiblement.

## Décision

**Un bucket par zone**, plus un bucket `checkpoints` pour l'état des flux Spark :

| Zone | Contenu | Passage à la zone suivante | Écrit par | Lu par |
|---|---|---|---|---|
| raw | messages Kafka en octets, avec topic, partition et offset ; CSV Olist et fichier du catalogue AquaSave tels quels, avec un manifeste (empreinte SHA-256, source, licence, devise, fuseau) | en continu (lot de 30 s) pour les événements, à la demande pour Olist et le catalogue | `lake-ingest` | `lake-staging` |
| staging | données typées, en UTC et en centimes ; doublons écartés par `event_id` ; lignes inutilisables en quarantaine avec leurs motifs ; client Olist pseudonymisé (HMAC-SHA256) ; produits du catalogue typés et contrôlés (identifiant, prix, statut) | quand le rapport de qualité est OK (bilan exact, clés uniques, colonnes obligatoires, au plus 1 % de quarantaine) | `lake-staging` | `lake-curated` |
| curated | tables métier Olist (`orders`, `sales`, `products`), avec les règles métier en colonnes (`is_sale`, `amount_check`) ; tables métier des événements Kafka (`orders`, `order_items`, `payments`, `stock_movements`, `warehouse_states`), recalculées à chaque lancement, leur quarantaine métier avec motifs, et les produits du catalogue (`products`) | agrégation | `lake-curated` | `analyst` |
| consumption | KPI temps réel, alertes, KPI Olist par date et catégorie, ventes des événements par jour (`sales_daily`) et par jour et catégorie (`sales_daily_category`), rapport de qualité, catalogue | servi tel quel | jobs de flux, `lake-curated`, `lake-staging` (rapport) | API Dashboard, `analyst` |

Les flux temps réel sont l'exception au parcours : le KPI et les alertes lisent Kafka directement, par les jobs Spark et par le consommateur des refus de paiement, pour garder quelques secondes de délai (voir ADR-005).

Le schéma des quatre zones, avec les sources, les jobs et les comptes, est dans `docs/architecture/lakehouse.mmd`.

**Gouvernance.**

- *Catalogue* : `data/catalog.json`, versionné avec le code, décrit chaque jeu de données (origine, responsable, fréquence, transformations, clé, données personnelles, exposition, conservation). `build-catalog` y ajoute les métadonnées lues dans le lake (schéma, lignes, version, dernière écriture) et écrit le tout dans `consumption/data_catalog`. Il échoue si une table du lake n'est pas décrite, ou si une entrée ne correspond à rien.
- *Qualité* : contrôles automatiques en staging, quarantaine avec motifs, rapport de qualité historisé dans `consumption/olist_quality`. En curated, les règles métier des événements (issue sans création, montants incohérents, paiement sans commande, stock au-delà de la capacité) écartent les événements dans `curated/events/quarantine`, et le job vérifie à chaque lancement que lus = retenus + quarantaine.
- *Versions* : time travel et `RESTORE` de Delta ; les fichiers remplacés restent 7 jours, le journal 30 jours.
- *Petits fichiers* : les flux compactent leurs tables eux-mêmes (`autoCompact`) ; `compact-lake` compacte les tables batch et passe `VACUUM` partout.
- *Ordonnancement* : le conteneur `batch` (`data/run_batch.py`) enchaîne au démarrage puis toutes les 15 minutes le dépôt du catalogue, son staging, la zone curated des événements, les recommandations AquaSave et le catalogue de données. Une étape à la fois, chacune avec son compte MinIO : la mémoire reste bornée à une JVM, et une étape en échec arrête la passe. Le catalogue est lu dans le service Catalogue par sa requête GraphQL publique, et redéposé seulement s'il a changé. Olist, la purge et la compaction restent à la demande.

**Sécurité.**

- Un compte MinIO par étape du pipeline, limité à ses zones (politiques dans `data/minio/policies/`), créé par `minio-init`. Le compte root ne sert qu'à `minio-init`.
- Un compte ne lit que la zone d'avant et n'écrit que la sienne. L'API Dashboard ne lit que consumption. Le compte `analyst` lit curated et consumption, jamais raw ni staging, qui contiennent les données personnelles en clair ou détaillées.
- Aucun accès anonyme.
- Un client du site (rôle `customer`, ajouté par l'enseignant) n'a aucun compte MinIO et n'accède à aucune zone : il lit ses commandes par le service Commandes, jamais par le lake.
- Secrets dans `.env`, hors du dépôt.

| Compte | Utilisé par | Lecture | Écriture |
|---|---|---|---|
| `lake-ingest` | ingest-raw, load-olist, load-catalog | raw | raw, checkpoints |
| `lake-staging` | stage-events, stage-olist, stage-catalog, quality-olist | raw, staging | staging, checkpoints, `consumption/olist_quality` |
| `lake-curated` | curate-olist, curate-events | staging, curated | curated, `consumption/olist_sales_daily`, `consumption/sales_daily`, `consumption/sales_daily_category` |
| `lake-streaming` | spark-orders, spark-alerts, spark-payments, payment-failures | ses tables | `consumption/orders_per_minute`, `consumption/alerts*`, `consumption/warehouse_fill`, `consumption/payment_failures`, `consumption/payment_peaks`, `consumption/cart_sessions`, checkpoints |
| `lake-features` | features-olist, reco-olist, reco-aquasave | curated | `consumption/features`, `consumption/reco` |
| `lake-api` | dashboard-api | consumption | aucune |
| `lake-exporter` | data-exporter | checkpoints | aucune |
| `lake-maintenance` | compact-lake, build-catalog, purge-lake | tout | tout |
| `analyst` | personnes de l'équipe BI | curated, consumption | aucune |

**Données exposables et conservation.**

| Zone ou table | Exposition | Conservation |
|---|---|---|
| raw | interne, jamais exposée | événements 30 jours ; Olist sans limite (jeu public, source de toute reprise) ; catalogue sans limite (donnée de référence) |
| `staging/quarantine_events` | interne | 30 jours, comme raw |
| `staging/events` | interne | 1 an |
| staging Olist | interne | sans limite (clients pseudonymisés). Les avis gardent leurs commentaires libres, qui peuvent contenir un nom : jeu public déjà diffusé tel quel, et une purge sur leurs dates (2016 à 2018) viderait la table |
| curated Olist | équipe data (`analyst`), pas d'API | sans limite |
| curated des événements | équipe data (`analyst`), pas d'API | recalculée depuis `staging/events` à chaque lancement : suit sa conservation (1 an), quarantaine comprise. Écart assumé avec les 30 jours de la quarantaine du staging : elle ne garde que des événements valides en staging, sous-ensemble de `staging/events`, dont la seule donnée client est `customer_id` |
| consumption | exposable : agrégats et alertes, lus par l'API et `analyst` ; seule `cart_sessions` garde un identifiant client (`customer_id`) | sans limite, sauf `cart_sessions` : 1 an, comme `staging/events` dont elle dérive |
| tables de preuve (`preuve-*`, `t09`) | comme la table de production qu'elles isolent | au rendu, le dernier run réussi de chaque preuve est gardé jusqu'à la fin de l'évaluation, les autres runs sont supprimés |
| checkpoints | interne : jobs de flux et exporteur | un checkpoint de production vit autant que son job, et n'est supprimé qu'avec une remise à zéro décidée ; ceux des preuves suivent leur run |
| topics Kafka | services et jobs | 7 jours : rétention par défaut du broker (`log.retention.hours=168`, sans limite de taille), aucun réglage par topic |

La purge se fait par `purge-lake` : un `DELETE` des lignes trop anciennes, d'après la règle écrite dans le catalogue. Un `DELETE` seul ne suffit pas : l'ancienne version reste lisible par time travel tant que ses fichiers existent. C'est le `VACUUM` de `compact-lake` qui les efface, une fois passés les 7 jours de rétention de Delta. Avec une purge et un `VACUUM` par jour, un événement disparaît physiquement de raw environ 38 jours après son arrivée. Ces deux jobs se lancent à la main ou par un planificateur, qui n'est pas fourni dans le compose.

La rétention de Kafka borne aussi la reprise des jobs : un job arrêté plus de 7 jours retrouve dans son checkpoint des offsets déjà effacés, et ne peut plus reprendre sans perte. C'est arrivé à `ingest-raw` le 16/12, avec un checkpoint du 02/12 : ses tables et son checkpoint ont été remis à zéro.

## Mesures

| Ce qui est vérifié | Résultat | Preuve |
|---|---|---|
| Zone raw identique à Kafka, malgré des arrêts brutaux | 220 233 messages (13/12), 0 absent, 0 doublon, contenu identique octet pour octet | `data/validation/raw-staging` |
| Staging et quarantaine exacts | 209 292 `event_id` valides une fois chacun, 188 invalides avec leurs motifs, 10 753 doublons écartés | `data/validation/raw-staging` |
| Zone curated des événements | 7 tables identiques à une référence relue dans Kafka (1 953 commandes, 226 événements en quarantaine sous 9 motifs) ; KPI temps réel = ventes curated + confirmations écartées ; second lancement identique ; 307 événements/s. Rejouée le 16/12 avec le catalogue : 9 tables identiques à leur référence, dont les ventes par jour et catégorie recalculées depuis Kafka et le fichier du catalogue (7 lignes, 12 909 490 centimes, autant que `sales_daily`) | `data/validation/curated-events` |
| Droits par zone | 558 tentatives conformes au tableau sur 9 comptes et 19 chemins (13/12, avec `consumption/cart_sessions`) ; accès sans compte refusé (403) ; l'API lit son KPI et se voit refuser raw ; un job de flux écrit en consumption et se voit refuser curated | `data/validation/lake-acces` |
| Conservation | sur 61 jours d'événements, les 600 lignes de plus de 30 jours sont supprimées ; leurs e-mails restent lisibles par time travel jusqu'au `VACUUM`, puis leurs fichiers sont effacés | `data/validation/conservation` |
| Retour arrière | un incident sur le KPI Olist (447 lignes faussées) annulé par `RESTORE` en 8,6 s | `data/validation/time-travel` |
| Compaction | `raw/kafka_events` passe de 148 à 4 fichiers, et sa lecture de 3,1 à 1,5 s | `data/validation/compaction` |
| Capacité | 140 octets par événement en raw, 129 en staging : la conservation prévue demande 21 Go à 5 événements/s en moyenne, et le disque de la démo tiendrait un débit moyen d'environ 114 événements/s | `data/validation/objectifs` |

## Conséquences

Ce que l'on gagne :

- des écritures atomiques et rejouables : un job tué au milieu d'un lot ne laisse rien de partiel, et un lot rejoué n'est pas écrit deux fois ;
- un retour arrière en quelques secondes en cas d'erreur (`RESTORE`), démontré sur le KPI Olist ;
- des droits vérifiables : la preuve `lake-acces` tente 558 accès (9 comptes, 19 chemins, lecture, écriture et suppression, plus les listes de buckets) et les compare au tableau ci-dessus.

Ce que l'on accepte, à dire à l'oral :

- un seul écrivain par table : sur S3, le LogStore par défaut de Delta ne protège pas deux écritures simultanées. Les flux compactent donc eux-mêmes leurs tables, et la purge des tables de flux se fait flux arrêtés (`docker compose stop ingest-raw stage-events spark-alerts`, purge, relance ; le checkpoint évite toute perte, dans la limite des 7 jours de Kafka). Pour plusieurs écrivains, il faudrait un LogStore avec verrou externe ;
- MinIO sur un seul nœud et un seul disque : pas de redondance. Un déploiement réel répartirait les objets sur plusieurs disques et plusieurs nœuds (erasure coding) ;
- pas de TLS entre les conteneurs ni de chiffrement au repos : le réseau du compose est interne, et MinIO sait chiffrer (SSE-KMS) si besoin ;
- les jobs écrivent dans tout le bucket `checkpoints`, et un compte peut lister les noms d'objets des buckets où il écrit. Restreindre plus finement bloquerait les chemins dédiés des preuves ;
- le compte `analyst` sert à la démonstration : les personnes passent normalement par l'API et la gateway ;
- les secrets sont dans `.env`, pas dans un coffre ;
- les tables de preuve (`preuve-*`, `t09`) restent dans le lake jusqu'au rendu, où seul le dernier run réussi de chaque preuve est gardé : elles font 321 des 367 tables que décrit le catalogue au 16/12 au soir ;
- le chargement PostgreSQL d'Olist par Ameni lit le staging Olist avec un dixième compte, `olist-read`, créé par sa recette et absent de `minio-init` : à ajouter au tableau si l'équipe le garde.

## Compromis CAP et BASE

MinIO est cohérent en lecture après écriture : un objet écrit est immédiatement visible, y compris en déploiement distribué. Sous partition réseau, un MinIO distribué refuse les écritures qui n'atteignent pas le quorum plutôt que de diverger : il penche du côté CP. Delta s'appuie sur cette cohérence pour ses commits : chaque table est ACID, un lecteur voit une version complète ou la précédente.

Entre les zones, la cohérence est à terme (BASE) : staging suit raw avec jusqu'à un lot de retard, et curated n'est recalculée qu'à la demande. Chaque table garde sa provenance (offsets Kafka, `ingestion_ts`, fichier source) et le catalogue donne la date de dernière écriture, pour que ce décalage soit visible et explicable.
