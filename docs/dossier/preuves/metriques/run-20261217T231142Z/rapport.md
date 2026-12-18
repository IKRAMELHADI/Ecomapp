# Métriques Prometheus de la partie data

Exécution UTC : 20261217T231142Z. Statut : **OK**.

Deux Prometheus temporaires collectent les mêmes cibles et évaluent les mêmes règles (`alerts.yml`) : « avant » avec l'ancienne configuration (collecte toutes les 5 s, délai 4 s, évaluation toutes les 5 s), « après » avec `data/prometheus/prometheus.yml` (collecte toutes les 3 s, délai de 1 à 3 s selon la cible, évaluation toutes les 1 s). 3 tours de pannes (`docker kill`) sur les trois cibles data, puis 2 pannes de Kafka. Le délai est l'heure de déclenchement de l'alerte (`activeAt`) moins l'heure d'arrêt du conteneur (`State.FinishedAt`), deux horloges de la même machine Docker.

Ensuite, 3000 commandes sont envoyées à 25/s. Après 30 s, le job des KPI est tué, reste arrêté 60 s pendant que l'envoi continue, puis est relancé. Cette partie est mesurée sur « après ».

| Vérification | Statut |
|---|---|
| 9 pannes de services détectées par « après » en moins de 10 s (maximum 5.94 s) | OK |
| 2 pannes de Kafka détectées par « après » en moins de 10 s (maximum 4.29 s) | OK |
| conteneurs restés arrêtés jusqu'à l'alerte (pas de relance par Docker) | OK |
| toutes les métriques attendues sont collectées | OK |
| messages comptés par l'exporteur = offsets de Kafka | OK |
| débit mesuré à 20 % près du débit envoyé (50 messages/s) | OK |
| 5 appels sans jeton comptés en 4xx par l'API | OK |
| API prête : elle lit la table des KPI (aquasave_service_ready = 1) | OK |
| panne de 60 s du job des KPI détectée par alerte en moins de 10 s | OK |
| lag visible pendant la panne, alerte au-delà de 1000 | OK |
| après relance : lag revenu à son niveau d'avant la panne (194 messages au plus) | OK |
| après relance : lag revenu à 0 une fois l'envoi terminé et alertes levées | OK |
| âge du KPI sous 60 s après la reprise | OK |

| Cible | Pannes | Avant : médiane / max | Après : médiane / max | Borne après |
|---|---|---|---|---|
| spark-orders:9108 | 3 | 9.48 / 9.86 s | 2.86 / 3.36 s | 5 s |
| data-exporter:9108 | 3 | 7.28 / 8.87 s | 4.87 / 5.13 s | 6 s |
| dashboard-api:8000 | 3 | 7.68 / 7.94 s | 4.68 / 5.94 s | 7 s |
| kafka | 2 | 3.27 / 4.25 s | 3.27 / 4.29 s | 6 s |

| Panne | Cible | Alerte | Avant | Après | Collecte échouée avant / après |
|---|---|---|---|---|---|
| 1 | spark-orders:9108 | DataServiceDown | 9.86 s | 2.86 s | 4.0 / 1.0 s |
| 2 | data-exporter:9108 | DataServiceDown | 8.87 s | 4.87 s | 3.97 / 2.0 s |
| 3 | dashboard-api:8000 | DataServiceDown | 5.54 s | 4.54 s | 4.0 / 3.0 s |
| 4 | spark-orders:9108 | DataServiceDown | 9.48 s | 1.48 s | 3.99 / 1.0 s |
| 5 | data-exporter:9108 | DataServiceDown | 7.13 s | 5.13 s | 3.98 / 2.0 s |
| 6 | dashboard-api:8000 | DataServiceDown | 7.94 s | 5.94 s | 3.97 / 3.0 s |
| 7 | spark-orders:9108 | DataServiceDown | 9.36 s | 3.36 s | 3.97 / 1.0 s |
| 8 | data-exporter:9108 | DataServiceDown | 7.28 s | 4.28 s | 3.95 / 2.0 s |
| 9 | dashboard-api:8000 | DataServiceDown | 7.68 s | 4.68 s | 3.93 / 3.0 s |
| 10 | kafka | KafkaUnreachable | 2.29 s | 4.29 s | 1.03 / 1.03 s |
| 11 | kafka | KafkaUnreachable | 4.25 s | 2.25 s | 1.2 / 1.04 s |

| Mesure | Valeur |
|---|---|
| Messages dans Kafka / comptés par l'exporteur | 540749 / 540749.0 |
| Débit mesuré par Prometheus | 49.9 messages/s |
| Panne de 60 s : délai jusqu'à `DataServiceDown` | 2.5 s |
| Panne de 60 s : délai jusqu'à `KafkaLagHigh` | 35.4 s |
| Lag maximal pendant la panne | 3066.0 messages |
| Après relance : cible de nouveau collectée | 7.2 s |
| Lag maximal avant la panne | 194 messages |
| Après relance : lag revenu à son niveau d'avant la panne | 21.5 s |
| Après relance : lag à 0, envoi terminé | 34.7 s |
| Après relance : alertes levées | 34.7 s |
| Âge du KPI après la reprise | 8.5 s |
| Durée d'un lot, p95 (histogramme) | 4.6 s |

Borne après = attente de la collecte suivante (3 s) + délai de collecte du job (Spark 1 s, exporteur 2 s, API 3 s) + évaluation (1 s). Pour Kafka, l'exporteur abandonne après 1 s et répond `aquasave_kafka_up 0`. La colonne « collecte échouée » est la plus longue collecte de la cible dans les 30 s : un conteneur arrêté sort du DNS de Docker et la collecte attend jusqu'à son délai. `KafkaLagHigh` attend en plus 15 s au-delà de 1 000 messages ; il est relevé par sondage.

La reprise se lit sur le retour du lag à son niveau d'avant la panne : le retard accumulé est alors rattrapé. L'envoi continue 30 s après la relance : le lag ne peut pas rester à 0 avant sa fin, et « lag à 0, envoi terminé » dépasse toujours cette durée. Le lag est collecté toutes les 3 s et relevé chaque seconde.

Fichiers : `pannes.csv` (une ligne par panne), `serie.csv` (lag, débit et état de la cible chaque seconde), `prometheus-avant/` (configuration comparée), un `.log` par commande, `results.json`.
