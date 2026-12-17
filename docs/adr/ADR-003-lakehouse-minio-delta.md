# ADR-003 : Lakehouse sur MinIO et Delta Lake, quatre zones

- Statut : proposée, à valider en équipe (droits par zone à valider avec Ikram)
- Date : 4 décembre 2026, mise à jour le 17 décembre 2026 · Volet : 2, Data Lake (compétences C1.3 et C2.3)
- Droits, conservation et mesures en détail : [details/ADR-003-lakehouse-minio-delta.md](details/ADR-003-lakehouse-minio-delta.md)

## Contexte

Le lake reçoit en continu les événements Kafka des services et, en batch, l'historique Olist (1,5 million d'enregistrements, en BRL et heure de São Paulo). Il sert le dashboard, l'analyse multisource (commandes et catalogue par `product_id`) et le feature store. L'énoncé impose du stockage objet, quatre zones, Delta ou Iceberg avec retour arrière, Spark, une quarantaine, un catalogue et la pseudonymisation dès staging, sur un seul poste.

## Options

| Option | Forces | Faiblesses |
|---|---|---|
| **MinIO + Delta Lake** | API S3 ; journal rangé avec les données, sans service en plus ; time travel et `RESTORE` ; lisible sans Spark | un seul écrivain par table sans verrou externe |
| MinIO + Iceberg | multi-moteurs | demande un catalogue (REST, Hive ou Nessie) en plus |
| Parquet seul | le plus simple | ni transaction ni version |

## Décision

**MinIO et Delta Lake, un bucket par zone** (plus `checkpoints` pour Spark) :

- **raw** : messages Kafka bruts avec topic, partition et offset ; fichiers Olist et catalogue tels quels, avec manifeste ;
- **staging** : typé, en UTC et en centimes, doublons écartés par `event_id`, quarantaine avec motifs, client pseudonymisé (HMAC-SHA256) ; passage seulement si le rapport de qualité est OK ;
- **curated** : tables métier Olist et événements ;
- **consumption** : KPI, alertes, ventes par jour et catégorie, rapport de qualité, catalogue de données, servis à l'API Dashboard et à `analyst`.

Un compte MinIO par étape, qui ne lit que la zone d'avant et n'écrit que la sienne ; l'API ne lit que consumption ; aucun accès anonyme. `data/catalog.json` décrit chaque jeu (origine, responsable, fréquence, conservation). Le conteneur `batch` recalcule catalogue, curated, recommandations et catalogue de données toutes les 15 minutes.

**CAP et BASE** : MinIO est cohérent en lecture après écriture et, distribué, refuse une écriture sans quorum (CP) ; chaque table Delta est ACID. Entre zones, cohérence à terme, rendue visible par la provenance gardée dans chaque table.

## Conséquences

- Apports : écritures atomiques et rejouables ; raw identique à Kafka (220 233 messages, 0 perte, 0 doublon) ; `RESTORE` en 8,6 s ; 558 accès conformes sur 9 comptes ; compaction de 148 à 4 fichiers, lecture de 3,1 à 1,5 s.
- Coûts et risques : un écrivain par table (purge des tables de flux flux arrêtés) ; MinIO sur un disque ; ni TLS interne ni chiffrement au repos.
- Plan B : MinIO distribué ou S3 sans changer le code ; LogStore avec verrou pour plusieurs écrivains.
