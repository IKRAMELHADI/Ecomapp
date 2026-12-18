# Réplication Kafka à trois brokers — pannes de brokers pendant l'envoi (C1.4)

Exécution UTC : 20261218T042757Z. Statut : **OK**.

Cluster : trois brokers Kafka 3.9 en KRaft, chacun broker et contrôleur. Tous les topics ont 3 partitions, et chaque broker en dirige une. Les producteurs envoient 50 messages numérotés par seconde, partition imposée à tour de rôle. Après chaque panne, le topic est relu en entier et chaque numéro y est compté.

| Vérification | Statut |
|---|---|
| Un broker perdu, 3 copies : aucune erreur d'envoi | OK |
| Un broker perdu, 3 copies : chaque message est dans le topic, une seule fois | OK |
| Un broker perdu, 3 copies : pendant la panne, deux réplicas synchronisés par partition, sans le broker arrêté | OK |
| Un broker perdu, 3 copies : un autre broker dirige la partition touchée | OK |
| Un broker perdu, 3 copies : trois réplicas synchronisés après la relance | OK |
| Un broker perdu, 3 copies : écritures rétablies en moins de 30 s sur chaque partition | OK |
| Un broker perdu, 1 copie : des envois en erreur, tous sur la partition du broker arrêté | OK |
| Un broker perdu, 1 copie : la partition touchée reste muette toute la panne | OK |
| Un broker perdu, 1 copie : aucun message acquitté perdu, le disque du broker ayant survécu | OK |
| Deux brokers perdus, acks=all : aucun message acquitté tant qu'il ne reste qu'un broker | OK |
| Deux brokers perdus, acks=all, producteur patient : aucune erreur, écritures rétablies après la relance | OK |
| Deux brokers perdus, acks=all, producteur patient : chaque message est dans le topic, une seule fois | OK |
| Deux brokers perdus, acks=all, abandon après 15 s : des envois en erreur, chaque message a une issue | OK |
| Deux brokers perdus, acks=all, abandon après 15 s : aucun message acquitté perdu | OK |
| Deux brokers perdus, acks=all, abandon après 15 s : chaque copie en trop porte une autre époque du producteur | OK |
| Deux brokers perdus : trois réplicas synchronisés après la relance | OK |
| Contre-épreuve, acks=1 : des messages sont acquittés avec une seule copie | OK |
| Pipeline : le producteur termine sans erreur d'envoi | OK |
| Pipeline : les messages relus dans Kafka sont ceux que le producteur a envoyés | OK |
| Pipeline : toute commande créée est confirmée ou refusée | OK |
| Pipeline : pendant la panne, deux réplicas synchronisés par partition, sans le broker arrêté | OK |
| Pipeline : aucune commande perdue ni comptée deux fois | OK |
| Pipeline : chiffre d'affaires identique à la référence | OK |
| Pipeline : aucun lot écrit deux fois dans Delta | OK |
| Pipeline : le job des KPI n'a été ni arrêté ni relancé | OK |
| Pipeline : retard entièrement rattrapé | OK |

## Un broker perdu : 3 copies contre 1

Deux topics : `preuve-rf3` (3 copies, min.insync.replicas=2) et `preuve-rf1` (1 copie, le réglage du compose de démonstration). Un producteur par topic, `acks=all` et idempotence comme `produce_orders.py`, qui abandonne un message après 30 s. Après 20 s, le broker 1, contrôleur actif à ce moment, est tué (`docker kill`, sans arrêt propre). Il dirigeait la partition 0 de chaque topic. Il reste arrêté 60.4 s, puis est relancé sur son disque. Tuer le contrôleur est le pire cas d'une panne simple : la bascule comprend l'élection d'un nouveau contrôleur.

| Mesure | 3 copies | 1 copie |
|---|---|---|
| Messages envoyés | 5500 | 5500 |
| Acquittés | 5500 | 4952 |
| En erreur | 0 | 548 {'_MSG_TIMED_OUT': 548} |
| Erreurs par partition (0, 1, 2) | 0 / 0 / 0 | 548 / 0 / 0 |
| Plus long silence par partition (s) | 14.7 / 14.18 / 14.66 | 63.0 / 0.06 / 0.06 |
| Plus long silence du topic (s) | 14.16 | 0.04 |
| Délai d'acquittement avant la panne, p50 / p99 / max (s) | 0.02 / 0.84 / 1.04 | 0.02 / 0.32 / 0.52 |
| Délai d'acquittement pendant la panne (s) | 0.02 / 13.9 / 14.66 | 0.02 / 28.64 / 30.08 |
| Délai d'acquittement après la relance (s) | 0.02 / 0.02 / 0.02 | 0.02 / 1.76 / 2.6 |
| Messages relus dans le topic | 5500 sur 5500 | 4952 sur 4952 |
| Acquittés absents du topic | 0 | 0 |
| Copies du message le plus répété | 1 | 1 |

Le silence d'une partition est le plus long intervalle entre deux acquittements : c'est la durée pendant laquelle le producteur n'a rien pu y écrire. Un message est rangé « pendant la panne » s'il a été envoyé avant la relance et que son issue est arrivée après l'arrêt. Avant la panne, le p99 comprend la première seconde d'envoi, où le producteur ouvre ses connexions.

À 3 copies, les trois partitions se taisent, pas seulement celle que dirigeait le broker arrêté : avec `acks=all`, les deux autres chefs attendent ce broker tant qu'il compte parmi les réplicas synchronisés. Le contrôleur ne le déclare perdu qu'après 9 s sans signe de vie (`broker.session.timeout.ms`, valeur par défaut), et il faut d'abord en élire un nouveau quand c'est lui qui tombe. À 1 copie, les messages en erreur sont ceux que le producteur a abandonnés après 30 s ; ceux envoyés ensuite ont attendu la relance.

| Bascule du topic à 3 copies | Valeur |
|---|---|
| Broker arrêté sorti des réplicas synchronisés | 14.4 s après l'arrêt |
| Nouveau chef pour la partition 0 | 14.4 s après l'arrêt |
| Retour à trois réplicas synchronisés | 2.6 s après la relance |

| État des partitions | 3 copies | 1 copie |
|---|---|---|
| Avant l'arrêt | p0 chef 1 ISR [1, 2, 3], p1 chef 2 ISR [1, 2, 3], p2 chef 3 ISR [1, 2, 3] | p0 chef 1 ISR [1], p1 chef 2 ISR [2], p2 chef 3 ISR [3] |
| Pendant la panne | p0 chef 2 ISR [2, 3], p1 chef 2 ISR [2, 3], p2 chef 3 ISR [2, 3] | p0 chef aucun ISR [1], p1 chef 2 ISR [2], p2 chef 3 ISR [3] |
| Après la relance | p0 chef 2 ISR [1, 2, 3], p1 chef 2 ISR [1, 2, 3], p2 chef 3 ISR [1, 2, 3] | p0 chef 1 ISR [1], p1 chef 2 ISR [2], p2 chef 3 ISR [3] |

## Deux brokers perdus sur trois

Trois topics à 3 copies et `min.insync.replicas=2`, un producteur chacun : `acks=all` avec idempotence et un abandon après 120 s, plus long que la panne, comme `produce_orders.py` ; le même avec un abandon après 15 s ; et `acks=1` avec un abandon après 15 s, la contre-épreuve. Après 10 s, les brokers 2 et 3 sont tués ensemble ; il ne reste que le broker 1, qui dirige la partition 0. Ils restent arrêtés 30.5 s, puis sont relancés.

| Mesure | acks=all, patient | acks=all, abandon 15 s | acks=1 (contre-épreuve) |
|---|---|---|---|
| Messages envoyés | 3500 | 3500 | 3500 |
| Acquittés | 3500 | 2155 | 2544 |
| En erreur | 0 | 1345 {'_MSG_TIMED_OUT': 1345} | 956 {'_MSG_TIMED_OUT': 956} |
| Erreurs par partition (0, 1, 2) | 0 / 0 / 0 | 307 / 519 / 519 | 0 / 478 / 478 |
| Acquittés entre l'arrêt et la relance | 0 | 0 | 492 |
| Les mêmes, par partition (0, 1, 2) | 0 / 0 / 0 | 0 / 0 / 0 | 492 / 0 / 0 |
| Écritures rétablies sur les trois partitions (s après la relance) | 16.5 | 16.22 | 13.17 |
| Messages relus dans le topic | 3500 sur 3500 | 3680 sur 3680 | 2544 sur 2544 |
| Numéros distincts relus | 3500 | 2446 | 2544 |
| Acquittés absents du topic | 0 | 0 | 0 |
| Acquittés présents plusieurs fois | 0 | 113 | 0 |
| En erreur, mais présents dans le topic | 0 | 291 | 0 |
| En erreur et présents plusieurs fois | 0 | 272 | 0 |
| Copies du message le plus répété | 1 | 6 | 1 |

« Entre l'arrêt et la relance » compte les acquittements reçus plus de 1 s après l'arrêt du second broker et avant la première relance : à ce moment, un message acquitté n'existe qu'en un exemplaire. En `acks=all`, il ne doit y en avoir aucun. En `acks=1`, le broker restant acquitte seul ce qu'il écrit sur la partition qu'il dirige : ces messages auraient disparu avec son disque.

Le producteur patient garde ses messages jusqu'au retour des brokers : aucune erreur, et chaque message une seule fois. Celui qui abandonne après 15 s ne perd aucun message acquitté, mais le topic contient des doublons, y compris de messages acquittés. Le broker restant avait écrit ces messages dans son journal sans pouvoir les confirmer. À chaque abandon, le producteur repart avec une nouvelle époque et renvoie ce qu'il a encore en attente ; or le broker ne reconnaît un renvoi qu'à l'intérieur d'une même époque. Le journal de la partition 0 de `preuve-acks-all-abandon`, lu sur le broker restant (`kafka-dump-log`), le montre : 12 époques du producteur, 385 numéros écrits plusieurs fois, chaque copie sous une époque différente. Une erreur d'envoi ne veut donc pas dire « non écrit », et l'idempotence du producteur ne tient que tant qu'il n'abandonne pas : c'est pour cela que les flux en aval dédoublonnent par `event_id`.

| État des partitions | acks=all, patient | acks=all, abandon 15 s | acks=1 |
|---|---|---|---|
| Avant l'arrêt | p0 chef 1 ISR [1, 2, 3], p1 chef 2 ISR [1, 2, 3], p2 chef 3 ISR [1, 2, 3] | p0 chef 1 ISR [1, 2, 3], p1 chef 2 ISR [1, 2, 3], p2 chef 3 ISR [1, 2, 3] | p0 chef 1 ISR [1, 2, 3], p1 chef 2 ISR [1, 2, 3], p2 chef 3 ISR [1, 2, 3] |
| Pendant la panne | p0 chef 1 ISR [1, 2, 3], p1 chef 2 ISR [1, 2, 3], p2 chef 3 ISR [1, 2, 3] | p0 chef 1 ISR [1, 2, 3], p1 chef 2 ISR [1, 2, 3], p2 chef 3 ISR [1, 2, 3] | p0 chef 1 ISR [1, 2, 3], p1 chef 2 ISR [1, 2, 3], p2 chef 3 ISR [1, 2, 3] |
| Après la relance | p0 chef 1 ISR [1, 2, 3], p1 chef 1 ISR [1, 2, 3], p2 chef 1 ISR [1, 2, 3] | p0 chef 1 ISR [1, 2, 3], p1 chef 1 ISR [1, 2, 3], p2 chef 1 ISR [1, 2, 3] | p0 chef 1 ISR [1, 2, 3], p1 chef 1 ISR [1, 2, 3], p2 chef 1 ISR [1, 2, 3] |

Pendant cette panne, l'état est celui qu'annonce le broker restant. Avec deux nœuds sur trois arrêtés, il n'y a plus de majorité de contrôleurs pour retirer un broker des réplicas synchronisés ni pour élire un chef. La perte de la majorité et le manque de réplicas arrivent donc ensemble, et la preuve ne les sépare pas : il faudrait des contrôleurs sur des nœuds à part.

Trois réplicas de nouveau synchronisés 15.8 s après la relance.

## Le job des KPI sur le cluster, pendant la perte d'un broker

Le service `spark-orders` et `produce_orders.py` du dépôt, sans changement de code : l'adresse de Kafka désigne les trois brokers, et le topic `preuve-orders` a 3 copies et `min.insync.replicas=2`. 3000 commandes à 25/s, chacune suivie de sa confirmation ou de son refus de paiement, avec 10 % de doublons et 5 % de confirmations republiées (graine 9, la charge de T09). 30 s après le début de l'envoi, le broker 1, contrôleur actif, est tué ; il reste arrêté 45.4 s pendant que l'envoi continue, puis est relancé. Le job Spark, lui, n'est pas arrêté.

Table : `s3a://consumption/preuve-replication/20261218T042757Z/orders_per_minute`. Checkpoint : `s3a://checkpoints/preuve-replication/20261218T042757Z`. Référence : relecture directe du topic, une commande confirmée par `order_id` distinct.

| Mesure | Producteur | Référence Kafka | Table Delta |
|---|---|---|---|
| Messages | 6747 envoyés, 0 erreur | 6747 lus sur 6747 | — |
| Commandes créées | 3000 | 3000 | — |
| Commandes refusées au paiement | — | 245 | — |
| Commandes confirmées distinctes | 2755 | 2755 | 2755 |
| Chiffre d'affaires (centimes) | — | 19846140 | 19846140 |
| Lots écrits dans Delta | — | — | 37 (37 distincts) |

| Effet de la perte du broker sur le job | Valeur |
|---|---|
| Intervalle médian entre deux lots qui lisent des lignes, avant la panne | 1.8 s |
| Plus long intervalle après l'arrêt du broker : le KPI est resté figé | 50.3 s |
| KPI de nouveau à jour | 49.6 s après l'arrêt du broker, 4.2 s après sa relance |
| Lot le plus long après l'arrêt | lot 16, 49171 ms pour 1015 lignes, dont 48200 ms à l'étape `latestOffset` |
| Lectures des offsets en échec dans le journal du job | 0 |
| Requête Spark arrêtée | non |
| Lag maximal / final (messages) | 2836 / 0 |
| Lots terminés | 39, dont 37 avec des lignes |

Kafka, lui, se rétablit comme dans la première partie : le producteur n'a aucune erreur et ses messages continuent d'arriver pendant la panne. Le temps du lot le plus long se lit dans son détail : à l'étape `latestOffset`, Spark demande la fin de chaque partition avec le client Java de Kafka, dont le délai par défaut est de 60 s (`default.api.timeout.ms`). Une demande adressée au chef d'une partition au moment où il tombe lui reste adressée : elle aboutit à son retour, ou échoue à ce délai, et Spark la refait.

Le lag est la fin des partitions, relevée chaque seconde par un client à part, moins les offsets du dernier lot terminé (`lag-pipeline.csv`).

| État des partitions | `preuve-orders` |
|---|---|
| Avant l'arrêt | p0 chef 1 ISR [1, 2, 3], p1 chef 2 ISR [1, 2, 3], p2 chef 3 ISR [1, 2, 3] |
| Pendant la panne | p0 chef 2 ISR [2, 3], p1 chef 2 ISR [2, 3], p2 chef 3 ISR [2, 3] |
| Après la relance | p0 chef 2 ISR [1, 2, 3], p1 chef 2 ISR [1, 2, 3], p2 chef 3 ISR [1, 2, 3] |

L'état des partitions est relevé toutes les 0,5 s auprès d'un broker joignable : les délais de bascule sont lus à cette précision.

Fichiers : `acquittements-<topic>.jsonl` (une ligne par message : envoi, issue, erreur), `etat-topics.jsonl` (chef et réplicas synchronisés de chaque partition), `lag-pipeline.csv`, `broker-<n>.log`, un `.log` par commande lancée, dont le journal de partition et les journaux du job, `results.json`.
