# Durée de conservation (D6b)

Exécution UTC : 20261204T001023Z. Statut : **OK**.

Une table au format de `raw/kafka_events` reçoit 61 jours d'événements, 20 par jour, avec une adresse e-mail fictive dans chaque message. Elle est purgée par la même fonction que `purge-lake`, à 30 jours, puis passée à `VACUUM` sans délai de rétention (réglage réservé à cette table de preuve ; le lake garde 7 jours).

| Vérification | Statut |
|---|---|
| table écrite il y a moins de 20 s : purge refusée, flux supposé actif | OK |
| purge : les 600 lignes de plus de 30 jours supprimées, les autres gardées | OK |
| plus aucune ligne de plus de 30 jours dans la version courante | OK |
| avant VACUUM, les e-mails des lignes purgées restent lisibles dans la version d'avant | OK |
| VACUUM efface les fichiers des 30 jours purgés, et seulement eux | OK |
| après VACUUM, la version d'avant la purge n'est plus lisible : fichiers effacés | OK |
| la version courante reste intacte après VACUUM | OK |

| Mesure | Valeur |
|---|---|
| Lignes supprimées / gardées | 600 / 620 |
| Jour le plus ancien après purge | 2026-11-04 |
| E-mails des lignes supprimées encore lisibles par time travel avant VACUUM | 600 |
| Version d'avant la purge, après VACUUM | illisible |
| Fichiers Parquet avant / après VACUUM | 73 / 37 |
| Durée de la purge / du VACUUM | 10.6 s / 18.0 s |

La table de preuve est supprimée à la fin du run.
