# Preuve des alertes « échec de paiement » et « pic d'échecs de paiement »

Exécution UTC : 20261218T033808Z. Statut : **OK**.

Scénario de chaque phase : des commandes avec leur paiement, 5 % de doublons et 5 % de paiements republiés avec un nouvel event_id. À 2/s, 240 commandes refusées d'affilée font un pic ; à 5/s, les refus ordinaires suffisent. Seuil du pic : 20 refus par minute (voir l'en-tête du script). Chaque phase a ses tables, ses checkpoints et son API.

Les refus sont écrits par le consommateur `data/payment_failures.py`, les pics par le job Spark `data/stream_payments.py`, avec leurs réglages par défaut. À l'arrêt brutal (`docker kill`), les deux sont tués ensemble, puis repartent, l'un sur son checkpoint, l'autre sur ses offsets et sa table.

| Phase | Commandes | Job Spark et consommateur | Après le flux de mesure |
|---|---|---|---|
| sans-arret | 480 à 2/s | non | rien |
| arret-brutal | 480 à 2/s | tués après 100 s, arrêtés 10 s | minutes au seuil, puis rafale |
| panne-longue | 1500 à 5/s | tués après 30 s, arrêtés 150 s | rien |

Minutes au seuil : une minute de 20 refus, puis une de 21. Rafale : 10000 commandes envoyées sans limite, pour le débit. La panne de la phase panne-longue dépasse le watermark de 2 min du consommateur, et laisse plus d'un paquet de 500 messages à rattraper.

Référence indépendante : relecture de Kafka sur la plage exacte de chaque phase, doublons exacts retirés, un paiement par payment_id ; refus, paiements et refus par minute, pics au-dessus du seuil.

| Vérification | Statut |
|---|---|
| sans-arret : messages relus dans Kafka = messages attendus | OK |
| sans-arret : alertes de refus de la table = référence (montant par payment_id), une ligne par refus | OK |
| sans-arret : paiements et refus par minute de la table = référence, pics = référence | OK |
| sans-arret : gravité attention et seuil nul pour les refus, critique pour les pics | OK |
| sans-arret : l'API sert les mêmes alertes que les tables | OK |
| sans-arret : contre-épreuve, référence dédoublonnée par event_id différentes des tables | OK |
| sans-arret : scénario avec des refus republiés, un pic | OK |
| sans-arret : aucun paiement écarté comme tardif par le consommateur | OK |
| arret-brutal : messages relus dans Kafka = messages attendus | OK |
| arret-brutal : alertes de refus de la table = référence (montant par payment_id), une ligne par refus | OK |
| arret-brutal : paiements et refus par minute de la table = référence, pics = référence | OK |
| arret-brutal : gravité attention et seuil nul pour les refus, critique pour les pics | OK |
| arret-brutal : l'API sert les mêmes alertes que les tables (hors refus de la minute de la rafale de débit) | OK |
| arret-brutal : contre-épreuve, référence dédoublonnée par event_id et référence « ≥ seuil » différentes des tables | OK |
| arret-brutal : scénario avec des refus republiés, un pic et une minute au seuil pile | OK |
| arret-brutal : aucun paiement écarté comme tardif par le consommateur | OK |
| arret-brutal : job et consommateur tués pendant l'envoi, relancés après 10 s, tous les refus de la panne servis ensuite | OK |
| arret-brutal : rafale de débit entièrement rattrapée | OK |
| panne-longue : messages relus dans Kafka = messages attendus | OK |
| panne-longue : alertes de refus de la table = référence (montant par payment_id), une ligne par refus | OK |
| panne-longue : paiements et refus par minute de la table = référence, pics = référence | OK |
| panne-longue : gravité attention et seuil nul pour les refus, critique pour les pics | OK |
| panne-longue : l'API sert les mêmes alertes que les tables | OK |
| panne-longue : contre-épreuve, référence dédoublonnée par event_id différentes des tables | OK |
| panne-longue : scénario avec des refus republiés, un pic | OK |
| panne-longue : aucun paiement écarté comme tardif par le consommateur | OK |
| panne-longue : job et consommateur tués pendant l'envoi, relancés après 150 s, tous les refus de la panne servis ensuite | OK |

| Phase | Refus attendus / dans la table | Lignes de refus | Pics attendus / dans la table | Refus republiés |
|---|---|---|---|---|
| sans-arret | 258 / 258 | 258 | 3 / 3 | 8 |
| arret-brutal | 1125 / 1125 | 1125 | 5 / 5 | 57 |
| panne-longue | 134 / 134 | 134 | 3 / 3 | 9 |

## Délai entre l'événement et l'API (cible p99 < 2 s)

Refus du flux de mesure, hors arrêt du job ; sondeur toutes les 0,2 s depuis le réseau Docker.

| Phase | Refus | p50 | p95 | p99 | max | p99 depuis l'envoi Kafka | Durée médiane d'un lot | Appel API p50 | Appel API p95 | Cible |
|---|---|---|---|---|---|---|---|---|---|---|
| sans-arret | 258 | 0.31 s | 0.45 s | 0.48 s | 0.58 s | 0.48 s | 20 ms | 118.6 ms | 213.9 ms | atteinte |
| arret-brutal | 214 | 0.29 s | 0.42 s | 0.47 s | 0.49 s | 0.46 s | 20.0 ms | 87.5 ms | 178.6 ms | atteinte |
| panne-longue | 64 | 0.28 s | 0.42 s | 0.43 s | 0.43 s | 0.4 s | 1 ms | 94.0 ms | 158.2 ms | atteinte |

## Où passe le temps d'un lot

Lots non vides du flux de mesure, d'après le journal de celui qui écrit la table. Écriture : écriture et compaction pour le consommateur (payment_failures), traitement et écriture Delta pour Spark (payment_peaks). Offsets : validation des offsets Kafka pour le consommateur, journal et commit des offsets du checkpoint pour Spark. Lots lents : écriture au-dessus de 2000 ms.

| Phase | Requête | Lots | Écriture p50 | Écriture p90 | Écriture max | Lots lents | État p50 | Offsets p50 |
|---|---|---|---|---|---|---|---|---|
| sans-arret | payment_failures | 479 | 20 ms | 59 ms | 196 ms | 0 | 0 ms | 1 ms |
| sans-arret | payment_peaks | 119 | 1448 ms | 2238 ms | 4066 ms | 16 | 268 ms | 69 ms |
| arret-brutal | payment_failures | 456 | 17 ms | 52 ms | 229 ms | 0 | 0 ms | 1 ms |
| arret-brutal | payment_peaks | 89 | 2125 ms | 3204 ms | 7054 ms | 47 | 328 ms | 76 ms |
| panne-longue | payment_failures | 741 | 0 ms | 0 ms | 172 ms | 0 | 0 ms | 1 ms |
| panne-longue | payment_peaks | 49 | 2396 ms | 3940 ms | 5916 ms | 39 | 344 ms | 92 ms |

Journal Delta de chaque table en fin de phase (minutes au seuil et rafale comprises pour arret-brutal) :

| Phase | Table | Versions | Écritures | Compactions | Checkpoints du journal | Fichiers actifs |
|---|---|---|---|---|---|---|
| sans-arret | payment_failures | 272 | 258 | 13 | 2 | 11 |
| sans-arret | payment_peaks | 123 | 119 | 2 | 12 | 21 |
| arret-brutal | payment_failures | 276 | 262 | 13 | 2 | 15 |
| arret-brutal | payment_peaks | 139 | 92 | 45 | 13 | 1 |
| panne-longue | payment_failures | 72 | 68 | 3 | 0 | 11 |
| panne-longue | payment_peaks | 87 | 49 | 36 | 8 | 1 |

## Reprise après l'arrêt brutal (cible < 30 s)

Reprise : délai entre la relance et le moment où l'API sert tous les refus envoyés pendant la panne.

| Phase | Panne | Refus envoyés pendant la panne | Reprise | Interruption depuis l'arrêt | Paiements écartés comme tardifs | Cible |
|---|---|---|---|---|---|---|
| arret-brutal | 10 s | 21 | 1.19 s | 11.7 s | 0 | atteinte |
| panne-longue | 150 s | 68 | 1.21 s | 151.61 s | 0 | atteinte |

## Débit

Rafale de 11046 paiements (doublons compris), envoyée en 2.3 s, rattrapée par le consommateur et par le job Spark 11.8 s après le début de l'envoi : **933 paiements/s** de bout en bout, bornés par le plus lent des deux. Côté consommateur : 23 paquets ; le plus gros : 500 messages (débit de traitement max 15745.6 messages/s).
