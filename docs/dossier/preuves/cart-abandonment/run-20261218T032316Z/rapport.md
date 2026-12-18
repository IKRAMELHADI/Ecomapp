# Preuve de l'alerte « panier abandonné » et du taux d'abandon du jour

Exécution UTC : 20261218T032316Z. Statut : **OK**.

Scénario, deux fois : 300 sessions de navigation à 2/s, en temps accéléré (60 s simulées par seconde réelle), 30 % de paniers abandonnés, 5 % de doublons, et 10 % de sessions reprises après plus de 30 min. Une fois les sessions closes, 10 mises à jour de sessions déjà closes sont envoyées, datées des heures avant le watermark. Phase 1 : lots de 30 s ; le job est tué (`docker kill`) 90 s après le début de l'envoi, reste arrêté 10 s et repart sur son checkpoint. Phase 2 : lots de 15 s. Chaque phase a ses tables, ses checkpoints et son API.

Référence indépendante : relecture de Kafka dans l'ordre d'envoi, doublons exacts retirés, événements plus vieux que le watermark (10 min) écartés, sessions coupées à chaque pause d'au moins 30 min ; sessions closes, alertes et taux par jour de clôture.

| Vérification | Statut |
|---|---|
| lot-30s : messages relus dans Kafka = messages attendus, aucun rejet | OK |
| lot-30s : sessions closes de la table = référence (fin, mises à jour, caisse, dernier panier), une ligne par session | OK |
| lot-30s : référence = sessions attendues par le producteur | OK |
| lot-30s : alertes = sessions abandonnées de la référence (valeur), gravité attention | OK |
| lot-30s : l'API sert les mêmes alertes que la table | OK |
| lot-30s : paniers abandonnés et taux du jour de /summary = référence, jour par jour | OK |
| lot-30s : 10 retards envoyés après coup écartés et comptés par le job, sessions inchangées | OK |
| lot-30s : /summary et /alerts p95 < 500 ms sur 300 appels chacun, tous en 200 | OK |
| lot-30s : contre-épreuves, références à 20 min d'écart, sans passage en caisse et avec les retards gardés différentes de la table | OK |
| lot-30s : scénario avec des sessions payées, abandonnées et reprises après une pause, et des sessions ouvertes à l'arrêt | OK |
| lot-30s : job tué pendant l'envoi puis relancé, retard rattrapé | OK |
| lot-15s : messages relus dans Kafka = messages attendus, aucun rejet | OK |
| lot-15s : sessions closes de la table = référence (fin, mises à jour, caisse, dernier panier), une ligne par session | OK |
| lot-15s : référence = sessions attendues par le producteur | OK |
| lot-15s : alertes = sessions abandonnées de la référence (valeur), gravité attention | OK |
| lot-15s : l'API sert les mêmes alertes que la table | OK |
| lot-15s : paniers abandonnés et taux du jour de /summary = référence, jour par jour | OK |
| lot-15s : 10 retards envoyés après coup écartés et comptés par le job, sessions inchangées | OK |
| lot-15s : /summary et /alerts p95 < 500 ms sur 300 appels chacun, tous en 200 | OK |
| lot-15s : contre-épreuves, références à 20 min d'écart, sans passage en caisse et avec les retards gardés différentes de la table | OK |
| lot-15s : scénario avec des sessions payées, abandonnées et reprises après une pause | OK |

| Phase | Sessions closes | Abandonnées | Payées | Reprises | Retards écartés | Jour : abandons, taux |
|---|---|---|---|---|---|---|
| 30 s | 279 | 76 | 203 | 25 | 10 | 2026-12-18 : 76, 27.2 % |
| 15 s | 274 | 87 | 187 | 27 | 10 | 2026-12-18 : 87, 31.8 % |

## Fraîcheur, avant et après (cible < 60 s)

De l'envoi de l'événement qui permet de clore une session abandonnée (le premier qui porte le watermark au-delà de sa fin) à son alerte dans l'API ; hors arrêt du job ; sondeur toutes les 0,5 s depuis le réseau Docker.

| Lot | Sessions | p50 | p95 | max | Durée médiane d'un lot | Cible |
|---|---|---|---|---|---|---|
| 30 s | 60 | 46.1 s | 59.14 s | 64.35 s | 3085 ms | atteinte |
| 15 s | 87 | 23.5 s | 30.98 s | 31.24 s | 1352.0 ms | atteinte |

## API et fichiers Delta (cible p95 < 500 ms)

300 appels de chaque route, l'un après l'autre, à la fin de chaque phase.

| Lot | /summary p50 | /summary p95 | /alerts p50 | /alerts p95 | Fichiers de cart_sessions | Taille moyenne |
|---|---|---|---|---|---|---|
| 30 s | 8.9 ms | 12.4 ms | 26.0 ms | 46.6 ms | 1 | 30956 octets |
| 15 s | 73.9 ms | 162.0 ms | 90.8 ms | 178.3 ms | 41 | 5029 octets |

## Reprise après l'arrêt brutal

97 sessions ouvertes à l'arrêt, closes ensuite à l'identique de la référence. Retard rattrapé 16.5 s après la relance, soit 28.2 s après l'arrêt.
