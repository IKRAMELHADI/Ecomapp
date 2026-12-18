# ADR-005 : Kafka et Spark Structured Streaming pour les chiffres et les alertes en temps réel

- Statut : accepté par l'équipe le 18 décembre 2026
- Date : 4 décembre 2026, mis à jour le 17 décembre 2026 (clics réels par le collecteur)
- Volet : 4, streaming (compétences C2.2 et C2.4)

## Contexte

Les services publient leurs événements (commandes, paiements, stocks, livraisons, catalogue, clics). L'onglet Vue d'ensemble doit afficher les chiffres du jour et des alertes en direct, et le lake doit recevoir tous ces événements pour l'analyse. L'énoncé impose des fenêtres de temps, un watermark, un état, une reprise sur checkpoint, et demande de préciser la sémantique de traitement de bout en bout.

Le streaming coûte plus cher que le batch : il ne se justifie que là où l'attente se paie. Les cibles de l'énoncé, par rôle :

| Rôle | Besoin | Cible | Notre choix |
|---|---|---|---|
| logistics | rupture proche, entrepôt plein | événement → écran p95 < 5 s | streaming : rupture proche (p95 3,6 s) et entrepôt au-dessus de 90 % (p95 3,43 s) faits |
| admin | service ou Kafka dégradé | panne → alerte < 10 s, lag < 1 000 | streaming (métriques et alertes) |
| service_account | échec de paiement, fraude | p99 < 2 s, reprise < 30 s | streaming : une alerte par refus, écrite par un consommateur Kafka hors Spark (p99 0,43 s, reprise 0,7 s), et un pic de refus par minute dans Spark |
| analyst | ventes du jour, pics | fraîcheur < 60 s | micro-lots du flux pour le jour même, batch pour l'historique Olist ; panier abandonné en fenêtre de session de 30 min, lots de 15 s (fraîcheur p95 30,6 s, 61,4 s avec des lots de 30 s) |
| catalog_manager | prise en compte d'un prix | < 1 min | pas de streaming : l'API du catalogue suffit |
| customer | commander, lire ses commandes | aucune cible dans l'énoncé | pas de streaming : il lit ses commandes par le service Commandes, et les recommandations qu'il voit sont calculées en batch |

Pour l'analyste, l'historique Olist (1,5 million d'enregistrements, figés) n'a aucune raison d'être traité en continu : un batch à la demande le recharge en une minute. Pour le gestionnaire du catalogue, un prix est lu à la source par le service Commandes à chaque achat : un flux n'apporterait rien. C'est un arbitrage, pas un oubli.

## Options étudiées

**Transport des événements.**

| Option | Pour | Contre |
|---|---|---|
| **Kafka** | journal persistant et relisable ; partitions (parallélisme, ordre par clé) ; offsets gérés par le lecteur ; demandé par l'énoncé | plus lourd à exploiter qu'une file |
| RabbitMQ | simple, routage riche | un message lu est supprimé : pas de relecture de l'historique |
| Redis Streams | très léger | limité par la mémoire, peu d'outillage d'analyse |
| Pulsar | stockage séparé, multi-tenant | plus de composants, moins répandu |

La relecture est décisive : la zone raw, la reprise après panne et nos preuves relisent l'historique des topics. Avec une file qui supprime les messages lus, une erreur du staging serait définitive.

**Traitement.**

| Option | Pour | Contre |
|---|---|---|
| **Spark Structured Streaming** | même moteur pour le batch (Olist) et le flux ; fenêtres, watermark et état intégrés ; écriture Delta native et idempotente ; checkpoints sur MinIO | micro-lots : latence de l'ordre de la seconde ; JVM lourde |
| Flink | vrai flux, latence plus faible | une deuxième pile à exploiter, connecteur Delta moins mûr en Python |
| Kafka Streams | léger, exactly-once natif dans Kafka | Java seulement ; n'écrit pas dans le lake |
| Consommateur Python simple | aucune dépendance | état, fenêtres, retards et reprise à réécrire, sans garantie |

Les micro-lots suffisent pour des cibles de 5 s et 60 s. Une cible sous la seconde (p99 < 2 s du paiement) demanderait Flink ou un traitement par événement. La mesure le confirme : avec des micro-lots, le p99 du paiement reste à 4,0 s. D'où, pour l'alerte par refus seulement, un consommateur Kafka dédié, sans nouvelle pile à déployer : il tient 0,43 s.

## Décision

**Kafka 3.9 en mode KRaft**, un broker, six topics de trois partitions (réglable), création automatique de topics désactivée. La clé d'un message est l'identifiant de l'agrégat, ce qui garde l'ordre par commande. Le producteur de test est idempotent (`enable.idempotence`, `acks=all`). Les messages sont gardés 7 jours (réglage par défaut de Kafka).

**Cinq jobs Spark Structured Streaming**, chacun seul écrivain de ses tables :

| Job | Lit | Écrit | Lot | Rôle |
|---|---|---|---|---|
| `ingest-raw` | les six topics | `raw/kafka_events` | 30 s | copie brute, avec la position Kafka |
| `stage-events` | `raw/kafka_events` | `staging/events`, `staging/quarantine_events` | 30 s | contrôle, déduplication par `event_id` sans limite de temps, quarantaine |
| `spark-orders` | `orders.events` | `consumption/orders_per_minute` | 2 s | KPI des commandes payées et confirmées (`order_confirmed`), par fenêtre d'une minute |
| `spark-alerts` | `orders.events`, `inventory.events`, `logistics.events`, `web.events` | `consumption/alerts`, `consumption/alerts_stock`, `consumption/warehouse_fill`, `consumption/cart_sessions` | 10 s, 2 s, 2 s et 15 s | quatre requêtes : pic de commandes créées (`order_created`, seuil réglable, `MERGE`) ; rupture proche par ligne produit/entrepôt (disponible le plus bas de la minute, seuil réglable, ajout) ; remplissage par entrepôt (pic du pourcent de la minute et dernier état, alerte au-dessus de 90 %, ajout) ; sessions de panier (fenêtre de session de 30 min par `session_id`, une ligne par session close, alerte sans passage en caisse, ajout) |
| `spark-payments` | `payments.events` | `consumption/payment_peaks` | 2 s | paiements et refus par minute, dédoublonnés par `payment_id` avec un watermark de 2 min, alerte critique au-dessus du seuil (ajout) |

**Un consommateur Kafka hors Spark**, `payment-failures` (`data/payment_failures.py`), seul écrivain de `consumption/payment_failures` : une alerte par paiement refusé, par paquets de 0,1 s au plus. Il applique les règles de la requête Spark qu'il remplace depuis le 14/12 (même contrôle des messages, déduplication par `payment_id`, retards de plus de 2 min écartés) et écrit avec `deltalake`, en 30 ms par ajout contre 1,3 s pour un micro-lot. Il valide ses offsets après l'écriture et relit son état dans la table au démarrage, d'où l'exactly-once. Son watermark n'avance que lorsqu'il est à jour, pour ne rien écarter pendant le rattrapage d'un retard. C'est un écart assumé à « Spark pour le streaming », limité à cette alerte : l'énoncé demande pour le rôle service_account des « événements un par un ou très petits lots », et trois réglages de Spark essayés d'abord ne donnaient que 3,55 s.

Le job des KPI lit Kafka directement, sans attendre le staging : passer par les deux étages ajouterait 30 à 60 s. Il applique la même règle de validité que le staging, donc ses rejets égalent la quarantaine de `orders.events` (vérifié par la preuve A1 à A3).

**Temps et retards.** Les fenêtres sont calculées sur l'heure de l'événement, pas sur l'heure d'arrivée. Le watermark est de 10 minutes : un événement plus en retard est écarté et compté (`dropped_late` dans les métriques). Les doublons sont retirés par commande (`order_id`) dans la limite du watermark, ce qui garde l'état borné : un message reçu deux fois, ou une confirmation republiée avec un nouvel `event_id`, ne compte qu'une fois. Les alertes de stock et d'entrepôt ont un watermark court, de 2 minutes, comme le demande l'énoncé pour le rôle logistics, et dédoublonnent par `event_id`. Elles gardent par minute la valeur la pire, le disponible le plus bas ou le remplissage le plus haut : contrairement à la dernière valeur, elle ne dépend pas de l'ordre d'arrivée.

**Ce que compte le KPI.** Le nombre de commandes, le chiffre d'affaires et le panier moyen ne portent que sur les commandes payées et confirmées, à l'heure de la confirmation (décision d'équipe du 12 décembre). Une commande refusée au paiement n'y entre pas. L'alerte de pic, elle, compte les commandes créées : elle mesure la charge, pas les ventes.

**Sémantique de traitement.** Spark ne garantit pas seul l'exactly-once vers n'importe quelle destination. Chez nous :

- Kafka garde les messages : un lot non validé est relu (au moins une fois) ;
- le checkpoint de chaque job, sur MinIO, enregistre les offsets et l'état de chaque lot avant de passer au suivant ;
- chaque destination est idempotente : la zone raw par le sink Delta, qui note le numéro de lot ; le KPI et les alertes par `txnAppId` et `txnVersion`, avec lesquels Delta ignore un lot déjà écrit ; le staging par un `MERGE` sur `event_id`.

Le résultat est un exactly-once de bout en bout sur les tables du lake, prouvé par des arrêts brutaux (`docker kill`) en pleine charge.

**Supervision.** Spark ne range pas ses offsets dans un groupe de consommateurs Kafka : le lag est donc lu dans les checkpoints par `data-exporter`. Chaque job publie ses métriques (messages lus, rejetés, en retard, durée des lots, dernier lot) pour Prometheus, avec trois alertes : job arrêté, Kafka injoignable, et lag au-delà de 1 000 messages. Les cibles data sont collectées toutes les 3 s et les règles évaluées toutes les 1 s, avec un délai de collecte par job : une panne déclenche son alerte en 7 s au plus par construction, sous la cible de 10 s. Le tableau Grafana `data/grafana/data-pipeline.json`, chargé au démarrage par le Grafana d'`observability/`, montre le débit de chaque topic, le lag de chaque flux et deux indicateurs par rôle de l'énoncé, chacun avec sa cible.

## Mesures

| Indicateur | Cible | Mesuré | Preuve |
|---|---|---|---|
| Événement (envoi dans Kafka) → API, p95 | < 5 s | **3,4 s**, atteint le 15/12, sans le service Stock dans la mesure ; 6,4 s le 03/12, sur une machine chargée | `data/validation/streaming` |
| Fraîcheur du KPI servi | < 60 s | p95 10,1 s depuis l'heure d'événement | `data/validation/streaming` |
| Panne d'une cible data ou de Kafka → alerte | < 10 s | 5,7 s au plus sur 11 pannes (12,8 s avec l'ancien réglage à 5 s) | `data/validation/metriques` |
| Lag en régime normal | < 1 000 | 234 messages au maximum | `data/validation/streaming` |
| Lag en pointe, 150 messages/s | < 1 000 | 559 au maximum le 14/12, jamais au-dessus de 1 000 (538 le 12/12 ; 860 à 1 024 début décembre, au-dessus de 1 000 pendant 0 à 1 % du temps) | `data/validation/lag` |
| Reprise après arrêt brutal | < 30 s | 16,8 s, 0 perte, 0 doublon : 1 483 commandes confirmées sur 3 000 créées, malgré les doublons et 75 confirmations republiées ; retard rattrapé en **12,3 s** après 60 s de panne à 50/s (17,1 s la veille) | `data/validation/T09`, `data/validation/metriques` |
| Débit soutenu | 50 événements/s | 50,1/s, lag revenu à 0 | `data/validation/metriques` |
| Rattrapage d'un retard (raw, staging et KPI ensemble) | ≥ 500 messages/s | 1 057 à 5 936 messages/s selon les runs | `data/validation/raw-staging` |
| Pertes et doublons en raw et staging | 0 | 0 sur 111 705 messages, malgré l'arrêt des trois jobs | `data/validation/raw-staging` |
| Mouvement de stock → alerte de rupture proche dans l'API, p95 | < 5 s | 3,6 s (p50 2,7 s), 102 alertes exactes malgré doublons et arrêt brutal | `data/validation/stock-alerts` |
| Ruptures annoncées avant d'arriver | mesure demandée, sans cible | 19 sur 20 (95 %) quand la rupture laisse au moins 5 s ; 20 sur 39 en tout, les 16 ruptures brutales ne pouvant pas l'être | `data/validation/stock-alerts` |
| Rattrapage d'une rafale de stock | ≥ 500 messages/s | 2 863 messages/s (39 867 messages) | `data/validation/stock-alerts` |
| État d'un entrepôt → alerte de saturation proche dans l'API, p95 | < 5 s | 3,43 s (p50 2,76 s), 34 alertes exactes et 5 états exacts malgré doublons et arrêt brutal | `data/validation/warehouse-fill` |
| Entrepôts vus au-dessus de 90 % avant d'être pleins | mesure demandée, sans cible | 14 sur 14 (100 %) pour les saturations progressives, avec 11,7 s d'avance médiane ; 14 sur 18 en tout, les 4 brutales ne pouvant pas l'être | `data/validation/warehouse-fill` |
| Rattrapage d'une rafale d'entrepôts | ≥ 500 messages/s | 1 696 messages/s (20 968 messages) | `data/validation/warehouse-fill` |
| Paiement refusé → alerte dans l'API, p99 | < 2 s | **0,43 s** avec le consommateur dédié (p50 0,27 s), atteint ; avant, avec la requête Spark : 4,04 s en lots de 2 s, 5,25 s en lots de 0,5 s, 3,55 s au mieux avec trois réglages | `data/validation/payment-alerts` |
| Écart de comptage des refus | 0 | 0 : 359, 5 739 et 782 alertes exactes, malgré doublons, paiements republiés, arrêt brutal et panne de 150 s ; 10 pics sur 10 | `data/validation/payment-alerts` |
| Reprise de l'alerte par refus après arrêt brutal | < 30 s | 0,73 s après la relance pour 10 s de panne, 0,97 s pour 150 s, 0 perte, 0 doublon ; 16,6 s avec la requête Spark | `data/validation/payment-alerts` |
| Rafale de paiements | ≥ 500 messages/s | 956 paiements/s de bout en bout (10 956 paiements), bornés par le job Spark des pics | `data/validation/payment-alerts` |
| Clôture d'une session de panier → alerte dans l'API, p95 | < 60 s | **61,4 s** avec des lots de 30 s, non atteint ; **30,6 s** avec des lots de 15 s (p50 23,5 s) | `data/validation/cart-abandonment` |
| Sessions closes, alertes et taux d'abandon du jour | écart 0 | 0 : 284 et 275 sessions exactes, malgré doublons, sessions reprises et arrêt brutal avec 98 sessions ouvertes | `data/validation/cart-abandonment` |
| Événements de panier tardifs écartés | part mesurée, sans cible | 10 sur 10 envoyés après coup, écartés et comptés (`aquasave_stream_late_events_total{stream="cart_sessions"}`), 0 dans le flux régulier | `data/validation/cart-abandonment` |
| `/summary` et `/alerts`, p95 sur 300 appels | < 500 ms | 98 à 190 ms | `data/validation/cart-abandonment` |
| Taille moyenne des fichiers de `cart_sessions` | mesure demandée | 5,6 Ko (lots de 30 s), 5,1 Ko (lots de 15 s) | `data/validation/cart-abandonment` |
| Perte d'un broker sur trois, topic à 3 copies : écritures rétablies | < 30 s (cible d'équipe) | 16,4 s quand le broker perdu est le contrôleur, 9 s sinon ; 0 erreur, 0 perte, 0 doublon sur 5 500 messages. À 1 copie, même panne : 549 envois en erreur, une partition muette 63,0 s | `data/validation/kafka-replication` |
| Deux brokers perdus sur trois, `acks=all` : messages acquittés avec une seule copie | 0 | 0 ; 3 500 messages sur 3 500, une fois chacun, avec un producteur qui attend le retour des brokers ; 492 en `acks=1`, la contre-épreuve | `data/validation/kafka-replication` |
| Perte d'un broker sur trois : KPI de nouveau à jour | < 30 s (cible d'équipe) | **48,7 s**, non atteint : 3,4 s après le retour du broker, arrêté 45 s ; 65 s au plus si le broker ne revient pas. KPI exact, job jamais arrêté | `data/validation/kafka-replication` |
| Lag pendant la perte d'un broker sur trois | < 1 000 | 2 708 au maximum, non atteint, revenu à 0 ; la panne est détectée en moins de 10 s | `data/validation/kafka-replication` |

L'optimisation principale a été mesurée avant et après : le KPI écrit par ajout au lieu d'un `MERGE` fait passer un lot de 4 à 5 s à environ 1 s, et le p95 depuis l'envoi de 11,8 s (lot toutes les 10 s) à 6,4 s (lot toutes les 2 s). Remesuré le 15/12 en mode Performance, sans le service Stock dans la mesure : 10,9 s puis 3,4 s. La cible de 5 s est tenue sans autre réglage ; un lot par seconde et une écriture Delta moins coûteuse restent des leviers possibles. Éviter le double calcul du test « lot vide » ne gagne presque rien : Spark réutilise l'étape la plus coûteuse.

Le lag a lui aussi été mesuré avant et après, à 150 commandes/s, quand une commande ne faisait qu'un message. Depuis, chaque commande envoie sa création puis sa confirmation ou son refus : la preuve garde la même charge en messages (75 commandes/s). Avec un lot toutes les 2 s au lieu de 10, le lag maximal passe d'environ 2 000 à moins de 1 000 messages, et le temps passé au-dessus de 1 000 de la moitié à presque rien. Le lag suit à peu près le débit multiplié par l'intervalle plus la durée d'un lot. En revanche, 12 partitions au lieu de 3 ne le réduisent pas : les lots s'allongent de 20 à 30 %. Un lot de quelques centaines de messages prend déjà 1,6 à 1,8 s, et un lot de 60 000 en prend 2,5 à 3,6 : le coût d'un lot est presque fixe, et la lecture de Kafka n'est pas le goulot. Plus de partitions servirait avec plusieurs consommateurs en parallèle ou un traitement plus lourd par message. Les topics gardent donc 3 partitions.

La réplication est mesurée à part, le 15/12, sur un cluster de trois brokers en KRaft que la démonstration ne déploie pas (`data/validation/kafka-replication`), en mode Performance. Un broker tué pendant l'envoi ne coûte rien à un topic à 3 copies, sauf 9 à 17 s d'écritures en attente ; les trois partitions se taisent, car avec `acks=all` les autres chefs attendent le broker arrêté tant qu'il compte parmi les réplicas synchronisés. Le job des KPI, lui, reste exact mais se fige : sa demande de fin de partition (étape `latestOffset`) reste adressée à l'ancien chef, jusqu'à son retour ou jusqu'au délai par défaut de 60 s du client Java de Kafka. Un réglage a été essayé puis retiré le même jour : ramener ce délai à 10 s faisait repartir le KPI en 29,4 s sur un premier run, mais arrêtait la requête sur le suivant, parce que le même délai s'applique au lecteur des données, qui attend alors moins longtemps que l'élection d'un nouveau chef (13 à 17 s). Un job arrêté est pire qu'un KPI figé. La piste qui reste, non mesurée, est de raccourcir la détection côté brokers pour que l'élection finisse avant le délai du client.

## Conséquences

Ce que l'on gagne :

- une seule technologie de traitement pour le flux et le batch, et un seul format de sortie (Delta) ;
- une reprise sans perte ni doublon, démontrable devant le jury ;
- l'historique des topics est relisable, ce qui permet de reconstruire la zone raw et de rejouer les preuves.

Ce que l'on accepte, à dire à l'oral :

- un seul broker avec une réplication à 1 dans le compose : si le broker tombe, le flux s'arrête. Les producteurs n'écrivent plus, mais rien de ce qui est déjà dans Kafka n'est perdu tant que le disque survit. La réplication à 3 est prouvée à part, sur trois brokers, sans être déployée dans la démonstration ;
- sur un cluster répliqué, le KPI se fige à la perte d'un broker, jusqu'à son retour ou 65 s au plus, et le lag dépasse 1 000 messages pendant ce temps. Il reste exact, le job ne s'arrête pas et la panne est détectée en moins de 10 s. Ce cas ne se produit pas sur le broker unique de la démonstration ;
- Spark en mode local, un conteneur par job : pas de répartition de charge. À 50 événements/s, un lot du KPI prend 3 à 4 s, donc le job enchaîne ses lots sans pause ;
- les cibles chiffrées sont tenues depuis le 15/12. Le délai du KPI (3,4 s pour 5 s) et la reprise après une panne d'une minute à 50/s (12,3 s pour 30 s) étaient jusque-là manqués par leur mesure, pas par le job : la preuve du délai comptait l'attente de l'API sur un service Stock absent, et celle de la reprise attendait la fin de l'envoi. Le délai est prouvé sans Stock. Le p99 du paiement est tenu depuis le 14/12 par un consommateur hors Spark : 0,43 s pour 2 s. En micro-lots elle restait à 4,0 s, et des lots de 0,5 s faisaient pire (5,3 s), car un lot dure environ 1,3 s même presque vide. Le bilan des objectifs (`data/validation/objectifs`) les suit ;
- le seuil du pic de commandes est fixe, et une alerte n'a pas de statut « résolue » ;
- les alertes de stock et d'entrepôt sont prouvées sur des producteurs de test, alignés depuis le 16/12 sur le catalogue et les formats des services. Inventory publie ces formats depuis cette date, et la recette d'Ameni a obtenu une alerte de rupture proche sur ses vrais mouvements, puis l'état d'un entrepôt dans `/v1/dashboard/warehouses` (0,4 %, sans saturation) ; les preuves chronométrées restent à rejouer sur le service lui-même. Le panier abandonné a été prouvé de la même façon ; depuis le 17/12, la boutique publie ses vrais clics dans `web.events` par le collecteur `data/collector` (ouverture d'une fiche, panier, début de commande), derrière la gateway avec un quota de 60 par minute ;
- des lots de 15 s pour les paniers, sous la fourchette de 30 s à 1 min de l'énoncé, pour tenir la fraîcheur de 60 s ;
- une JVM par job, gourmande en mémoire (2,5 Go mesurés pour le job de compaction), et une image de 3,8 Go depuis l'ajout du modèle d'embedding des recommandations (ADR-006), contre 2,5 Go au début du projet.

## Compromis CAP et BASE

Kafka, dans un vrai déploiement à trois brokers, se règle du côté de la cohérence : `replication.factor=3`, `min.insync.replicas=2`, `acks=all` et pas d'élection d'un réplica en retard. Un producteur qui ne joint plus qu'un réplica voit ses écritures refusées plutôt que de risquer de perdre un message acquitté. Avec le broker unique de la démonstration, la question ne se pose pas : il n'y a ni partition ni tolérance à la panne.

Ce choix est mesuré sur le cluster de la preuve, avec deux brokers arrêtés sur trois pendant 30 s. En `acks=all`, aucun message n'est acquitté tant qu'il ne reste qu'un broker : le service préfère s'arrêter. Un producteur qui attend retrouve ses 3 500 messages au retour, une fois chacun. En `acks=1`, le broker restant acquitte seul 492 messages, qui n'existent alors qu'en un exemplaire : la disponibilité, au prix d'une perte possible. Entre les deux, un producteur en `acks=all` qui abandonne après 15 s ne perd rien d'acquitté, mais laisse des doublons dans le topic, jusqu'à 7 copies d'un message : chaque abandon lui donne une nouvelle époque, et le broker ne reconnaît un renvoi que dans la même époque. Une erreur d'envoi ne veut donc pas dire « non écrit » ; c'est pourquoi chaque flux en aval dédoublonne, par `event_id`, `order_id` ou `payment_id`. Limite de la mesure : chaque nœud y est broker et contrôleur, donc la perte de la majorité des contrôleurs et le manque de réplicas arrivent ensemble.

Entre Kafka et les tables du lake, la cohérence est à terme (BASE) : le KPI a quelques secondes de retard sur les événements, le staging jusqu'à une minute. Ce retard est assumé et rendu visible : l'API renvoie l'âge du KPI et la version Delta lue, et une alerte part quand le lag dépasse 1 000 messages. À l'intérieur d'une table, chaque lot est atomique : un lecteur voit tout le lot ou rien.
