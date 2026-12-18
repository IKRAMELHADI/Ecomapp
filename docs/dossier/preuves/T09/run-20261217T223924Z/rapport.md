# T09 — Arrêt brutal et reprise du job Spark (C2.2 / C2.4)

Exécution UTC : 20261217T223924Z. Statut : **OK**.

Scénario : 3000 commandes envoyées à 25/s dans `orders.events`, chacune suivie de sa confirmation ou de son refus de paiement (au-dessus de 200 €), avec 10 % de doublons et 5 % de confirmations republiées avec un nouvel `event_id` (graine 9). Le KPI ne compte que les commandes payées et confirmées. Le job est tué (`docker kill`, sans arrêt propre) 30 s après le début de l'envoi, reste arrêté 20 s pendant que l'envoi continue, puis est relancé sur le même checkpoint.

Table : `s3a://consumption/t09/20261217T223924Z/orders_per_minute`. Checkpoint : `s3a://checkpoints/t09/20261217T223924Z`. Table et checkpoint dédiés à ce run.

Référence indépendante : relecture directe de Kafka entre les offsets de départ et de fin, une commande confirmée par `order_id` distinct.

| Vérification | Statut |
|---|---|
| Messages relus dans Kafka = messages attendus | OK |
| Toute commande créée est confirmée ou refusée | OK |
| Aucune commande perdue | OK |
| Aucune commande comptée deux fois | OK |
| Chiffre d'affaires identique à la référence | OK |
| Aucun lot écrit deux fois dans Delta (txnVersion distincts) | OK |
| Retard entièrement rattrapé (lag final = 0) | OK |

| Mesure | Référence Kafka | Table Delta |
|---|---|---|
| Messages | 6747 lus sur 6747 | — |
| Commandes créées | 3000 | — |
| Commandes refusées au paiement | 245 | — |
| Commandes confirmées distinctes | 2755 | 2755 |
| Chiffre d'affaires (centimes) | 19846140 | 19846140 |
| Lots écrits dans Delta | — | 33 (33 distincts) |

| Reprise | Valeur |
|---|---|
| Dernier lot journalisé avant l'arrêt | 15 |
| Premier lot journalisé après la relance | 16 |
| Lignes rattrapées par ce lot | 113 |
| Délai relance du conteneur → premier lot terminé | 26.2 s |
| Lag maximal mesuré (messages) | 2981 |
| Lag final | 0 |

Le délai de reprise inclut le démarrage de la JVM et de Spark dans le conteneur.

Le journal des lots passe par un écouteur asynchrone : un lot terminé juste avant l'arrêt peut ne pas y figurer. La table Delta fait foi : chaque lot y est enregistré par son numéro (`txnVersion`).

Fichiers : `lag.csv` (lag échantillonné : messages dans Kafka moins offsets traités par Spark), `spark-lots.log` (un lot par ligne), `offsets-depart.json`, `offsets-fin.json`, un `.log` par commande lancée, `results.json`.
