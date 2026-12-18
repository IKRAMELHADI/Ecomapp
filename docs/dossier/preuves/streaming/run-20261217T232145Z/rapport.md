# Délai entre l'événement et le KPI, avant et après

Exécution UTC : 20261217T232145Z. Statut : **OK**.

Pour chaque intervalle : 2400 commandes à 20/s (5 % de doublons), un job des KPI et une API dédiés. Un sondeur placé dans le réseau Docker interroge l'API toutes les 0.5 s. La k-ième commande (par heure d'événement, d'après Kafka) est visible dès que l'API affiche au moins k commandes : son délai est l'heure de ce sondage moins son heure d'événement.

| Vérification | Statut |
|---|---|
| 10 s : toutes les commandes de Kafka vues par l'API | OK |
| 2 s : toutes les commandes de Kafka vues par l'API | OK |
| 10 s : retard rattrapé | OK |
| 2 s : retard rattrapé | OK |
| 10 s : appel à l'API plus court que le pas du sondeur (0.5 s) au p95 | OK |
| 2 s : appel à l'API plus court que le pas du sondeur (0.5 s) au p95 | OK |

| Mesure | Lot toutes les 10 s | Lot toutes les 2 s |
|---|---|---|
| Délai événement → API, p50 | 7.01 s | 2.6 s |
| Délai événement → API, p95 | 11.44 s | 3.85 s |
| Délai événement → API, max | 12.69 s | 5.85 s |
| Délai envoi Kafka → API, p50 | 6.98 s | 2.57 s |
| Délai envoi Kafka → API, p95 | 11.4 s | 3.82 s |
| Écart médian heure d'événement → envoi Kafka | 0.03 s | 0.03 s |
| Durée d'un appel à l'API, p50 | 29 ms | 56 ms |
| Durée d'un appel à l'API, p95 | 75 ms | 141 ms |
| Lots avec données | 13 | 61 |
| Durée d'un lot, médiane | 1750 ms | 1355 ms |
| Durée d'un lot, max | 3850 ms | 3842 ms |
| Lag Kafka maximal (messages) | 583 | 262 |
| Commits d'écriture dans Delta | 13 | 61 |
| Compactions automatiques | 0 | 1 |
| Fichiers de la table à la fin | 13 | 13 |

Cibles de l'énoncé : événement → écran p95 < 5 s (logistique), fraîcheur < 60 s (analyse), lag < 1 000 messages (exploitation).

| Cible | 10 s | 2 s |
|---|---|---|
| p95 < 5 s (depuis l'envoi Kafka) | non atteinte | atteinte |
| fraîcheur < 60 s | atteinte | atteinte |
| lag < 1 000 | atteinte | atteinte |

Le sondage toutes les 0.5 s ajoute jusqu'à 0.5 s à chaque délai mesuré. Le producteur de test date ses commandes avant de se connecter à Kafka : l'écart entre l'heure d'événement et l'envoi réel est mesuré à part, et la cible est jugée sur le délai depuis l'envoi Kafka (horodatage du message). Le service Stock ne fait pas partie de cette preuve : l'API reçoit une adresse qui refuse la connexion, pour ne pas mesurer son attente de 2 s.
