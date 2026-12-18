# Preuve des alertes : pic de commandes

Exécution UTC : 20261218T022501Z. Statut : **OK**.

Scénario : 900 commandes à 5/s (trafic normal), puis 2250 à 25/s (pic), 5 % de doublons. Seuil : 900 commandes par minute. Le job est tué (`docker kill`) 30 s après le début du pic, reste arrêté 10 s, puis repart sur son checkpoint.

Référence indépendante : relecture de Kafka, commandes distinctes par minute d'après leur heure d'événement.

| Vérification | Statut |
|---|---|
| messages relus dans Kafka = messages attendus | OK |
| aucune alerte pendant le trafic normal | OK |
| au moins une minute au-delà du seuil pendant le pic | OK |
| alertes de la table = minutes au-delà du seuil d'après Kafka, mêmes valeurs | OK |
| une seule alerte par minute | OK |
| l'API sert les mêmes alertes que la table | OK |
| job tué pendant le pic puis relancé | OK |
| retard entièrement rattrapé | OK |

| Minute | Commandes (Kafka) | Alerte |
|---|---|---|
| 2026-12-18T02:25Z | 165 | — |
| 2026-12-18T02:26Z | 300 | — |
| 2026-12-18T02:27Z | 300 | — |
| 2026-12-18T02:28Z | 922 | 922 |
| 2026-12-18T02:29Z | 1463 | 1463 |

| Alerte | Seuil franchi (heure d'événement) | Détection par Spark | Visible dans l'API |
|---|---|---|---|
| pic_commandes:2026-12-18T02:28Z | 2026-12-18T02:28:59.124000+00:00 | 26.7 s | 29.1 s |
| pic_commandes:2026-12-18T02:29Z | 2026-12-18T02:29:36.004000+00:00 | 4.9 s | 6.6 s |

La détection se mesure avec les horloges des conteneurs (producteur et Spark). La visibilité dans l'API est mesurée depuis l'hôte, qui interroge l'API toutes les une à deux secondes.
