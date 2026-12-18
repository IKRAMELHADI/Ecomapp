# Effet d'un réglage sur le lag du job des KPI

Exécution UTC : 20261217T230527Z. Statut : **OK**.

Trois configurations du job des KPI, chacune sur son propre topic. Après un échauffement, 6 000 commandes à 75/s (5 % de doublons), puis une rafale de 30 000 commandes envoyées d'un coup. Le lag (messages dans le topic moins messages du dernier lot validé) est mesuré toutes les 0,5 s, comme le fait `data-exporter`. Cible de l'énoncé : moins de 1 000 messages. Le job utilise 3 partitions de shuffle (`spark.sql.shuffle.partitions`), quel que soit le nombre de partitions du topic.

| Vérification | Statut |
|---|---|
| p3-10s : chaque commande comptée une fois dans le KPI | OK |
| p3-2s : chaque commande comptée une fois dans le KPI | OK |
| p12-2s : chaque commande comptée une fois dans le KPI | OK |
| p3-10s : retard entièrement rattrapé après chaque charge | OK |
| p3-2s : retard entièrement rattrapé après chaque charge | OK |
| p12-2s : retard entièrement rattrapé après chaque charge | OK |

| Mesure | 3 partitions, lot toutes les 10 s | 3 partitions, lot toutes les 2 s | 12 partitions, lot toutes les 2 s |
|---|---|---|---|
| Charge soutenue : lag maximal (messages) | 1 861 | 534 | 660 |
| Charge soutenue : lag médian | 912 | 298 | 349 |
| Charge soutenue : part du temps au-dessus de 1 000 | 42% | 0% | 0% |
| Charge soutenue : retour à 0 après la fin de l'envoi | 5,0 s | 1,0 s | 3,0 s |
| Charge soutenue : durée médiane d'un lot | 1035 ms | 928 ms | 1255 ms |
| Charge soutenue : lots avec des données | 9 | 40 | 41 |
| Rafale de 30 000 : retour à 0 depuis le premier message | 7,5 s | 4,0 s | 2,5 s |
| Rafale : lots (messages en ms) | 60 000 en 1 976 | 60 000 en 1 715 | 60 000 en 2 140 |
| Commandes uniques envoyées / comptées dans le KPI | 32 849 / 32 849 | 32 849 / 32 849 | 32 849 / 32 849 |

| Comparaison | Avant → après |
|---|---|
| lot toutes les 2 s au lieu de 10 s, sur 3 partitions | lag maximal 1 861 → 534, médian 912 → 298, au-dessus de 1 000 42% → 0% du temps, durée médiane d'un lot 1035 → 928 ms |
| 12 partitions au lieu de 3, avec un lot toutes les 2 s | lag maximal 534 → 660, médian 298 → 349, au-dessus de 1 000 0% → 0% du temps, durée médiane d'un lot 928 → 1255 ms |
| durée d'un lot de quelques centaines de messages, puis de la rafale (3 partitions, 2 s) | 928 ms → 1 715 ms |

Fichiers : `lag-<configuration>.csv` (une mesure toutes les 0,5 s), un `.log` par commande, `results.json`.
