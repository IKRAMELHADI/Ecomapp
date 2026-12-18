# Zone raw, staging et rejets du KPI (A1 à A3)

Exécution UTC : 20261217T232725Z. Statut : **OK**.

Trois jobs (raw, staging, KPI) tournent sur des tables et des checkpoints propres au run et relisent tout l'historique des topics. Pendant le run, 7015 messages sont ajoutés, dont 145 invalides (3000 commandes à 50/s, 10 % de doublons, 5 % de messages cassés, 2 messages non UTF-8 dans `web.events`, puis 300 messages déjà envoyés renvoyés à l'identique, pour avoir des doublons dans un autre lot que l'original). Chaque job est tué (`docker kill`) à un moment différent de l'envoi, puis relancé 10 s plus tard. Les tables sont ensuite comparées à une relecture complète de Kafka.

La référence applique la même fonction `event_errors` que le staging : la preuve vérifie que le pipeline ne perd, ne double et ne mélange aucun message. La justesse des règles elles-mêmes est couverte par les tests unitaires.

| Vérification | Statut |
|---|---|
| A1 : tous les messages de Kafka relus | OK |
| A1 : aucun message absent, en trop ou en double en raw | OK |
| A1 : contenu identique à Kafka, octet pour octet (empreinte) | OK |
| A1 : les messages non UTF-8 sont gardés tels quels | OK |
| A2 : bilan exact, Kafka = staging + quarantaine + doublons écartés | OK |
| A2 : staging = exactement les event_id valides, une fois chacun | OK |
| A2 : quarantaine = exactement les messages invalides | OK |
| A2 : mêmes motifs de rejet que la référence | OK |
| A3 : rejets comptés par le job des KPI = référence, lot par lot | OK |
| A3 : rejets de référence de tous les lots validés = quarantaine de orders.events | OK |
| le producteur a tout envoyé sans erreur, et les messages rejoués sont partis | OK |
| les trois jobs ont tout rattrapé après les arrêts | OK |

| Mesure | Valeur |
|---|---|
| Messages dans Kafka / lignes en raw | 1056439 / 1056439 |
| Absents, en trop, en double, différents en raw | 0, 0, 0, 0 |
| Valides / event_id distincts / lignes en staging | 1055690 / 1005257 / 1005257 |
| Doublons écartés par le staging | 50433 |
| Invalides / lignes en quarantaine | 749 / 749 |
| Rejets du KPI / quarantaine de `orders.events` | 741 / 741 |
| Lots du KPI comparés à la référence / écarts | 14 / 0 |
| Lots validés mais non journalisés (rejets de référence) | aucun |
| Motifs en quarantaine | JSON illisible : 168, champ manquant : event_id : 226, event_time n'est pas un horodatage UTC : 174, message non UTF-8 : 8, total_cents doit être un entier positif en centimes : 173 |
| Rattrapage de l'historique au démarrage | 56.6 s |
| Rattrapage après la fin de l'envoi | 58.1 s |

Fichiers : les logs des trois jobs (`job-*.log`), un `.log` par commande, `results.json`.
