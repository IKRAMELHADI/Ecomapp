# ADR-005 : Kafka et Spark Structured Streaming pour les chiffres et les alertes

- Statut : proposée, à valider en équipe
- Date : 4 décembre 2026, mise à jour le 17 décembre 2026 · Volet : 4, Temps réel (compétences C2.2 et C2.4)
- Jobs, sémantique et toutes les mesures : [details/ADR-005-kafka-spark-streaming.md](details/ADR-005-kafka-spark-streaming.md)

## Contexte

Les services publient commandes, paiements, stocks, livraisons, catalogue et clics. La Vue d'ensemble montre les chiffres du jour et des alertes en direct, le lake reçoit tout. L'énoncé demande fenêtres, watermark, état et reprise sur checkpoint. Le streaming n'est retenu que là où l'attente se paie : logistics (rupture proche, p95 < 5 s), admin (panne → alerte < 10 s), paiement (p99 < 2 s), analyst (fraîcheur < 60 s). Olist, le catalogue et les commandes d'un client restent en batch ou en API.

## Options

| Option | Forces | Faiblesses |
|---|---|---|
| **Kafka** | journal relisable, ordre par clé | plus lourd qu'une file |
| RabbitMQ | simple | un message lu est supprimé : pas de relecture |
| **Spark Structured Streaming** | même moteur que le batch ; fenêtres, watermark, état ; Delta idempotent | micro-lots, JVM lourde |
| Flink | vrai flux, latence plus faible | une seconde pile à exploiter |

## Décision

**Kafka 3.9 en KRaft** (six topics, clé = identifiant de l'agrégat, rétention 7 jours) et **cinq jobs Spark**, chacun seul écrivain de ses tables : `ingest-raw` et `stage-events` (déduplication par `event_id`, quarantaine), `spark-orders` (KPI par minute, lots de 2 s), `spark-alerts` (pic de commandes, rupture proche, entrepôt plein, paniers en session de 30 min), `spark-payments`. Fenêtres sur l'heure de l'événement, watermark de 10 min (2 min pour stock et entrepôts).

Exactly-once sur le lake : Kafka garde les messages, le checkpoint enregistre offsets et état, chaque écriture est idempotente (`txnAppId`, `MERGE` sur `event_id`). L'alerte par refus de paiement passe par un consommateur Kafka dédié : les micro-lots ne tenaient pas 2 s.

**CAP et BASE** : en production, Kafka se règle côté cohérence (`acks=all`, `min.insync.replicas=2`) ; preuve à trois brokers : 0 perte en `acks=all`, 492 messages à une seule copie en `acks=1`. Entre Kafka et le lake, cohérence à terme : l'API renvoie l'âge du KPI.

## Conséquences

- Apports, mesurés : événement → API p95 3,4 s ; refus de paiement p99 0,43 s ; panne → alerte 5,7 s ; reprise après `docker kill` en 16,8 s sans perte ni doublon ; lag maximal 559 à 150 messages/s. Avant/après : KPI en ajout plutôt qu'en `MERGE` et lots de 2 s, p95 de 10,9 s à 3,4 s.
- Coûts et risques : un broker sans réplication en démo ; une JVM par job ; image de 3,8 Go ; paniers en lots de 15 s pour tenir 60 s.
- Plan B : trois brokers répliqués ; Flink si une cible passe sous la seconde.
