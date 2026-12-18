# Preuve des alertes « échec de paiement » et « pic d'échecs de paiement »

Exécution UTC : 20261214T165804Z. Statut : **OK**.

Scénario, une fois par phase : 480 commandes avec leur paiement à 2/s, dont 240 refusées d'affilée (pic), 5 % de doublons et 5 % de paiements republiés avec un nouvel event_id. Seuil du pic : 100 refus par minute (voir l'en-tête du script). Chaque phase a ses tables, ses checkpoints et son API.

Qui écrit les alertes de refus, et les réglages lus dans la ligne de démarrage du job Spark. Avec le consommateur (`data/payment_failures.py`), le job Spark garde les pics et écrit ses refus dans une table à part, comparée à celle du consommateur.

| Phase | Refus écrits par | Lot Spark | Lot gardé en mémoire | Checkpoint du journal Delta, en versions | Seuil de compaction, en fichiers |
|---|---|---|---|---|---|
| spark-ref | spark | 2 s | False | 10 | 50 |
| spark-leviers | spark | 2 s | True | 100 | 200 |
| consommateur | consommateur | 2 s | False | defaut | defaut |
| consommateur-arret | consommateur | 2 s | False | defaut | defaut |

Phase consommateur-arret : le job Spark et le consommateur sont tués (`docker kill`) 100 s après le début de l'envoi, restent arrêtés 10 s et repartent, l'un sur son checkpoint, l'autre sur ses offsets et sa table. Puis une minute de 100 refus, une de 101, et une rafale de 10000 commandes envoyées sans limite pour le débit.

Référence indépendante : relecture de Kafka sur la plage exacte de chaque phase, doublons exacts retirés, un paiement par payment_id ; refus, paiements et refus par minute, pics au-dessus du seuil.

| Vérification | Statut |
|---|---|
| spark-ref : réglages lus par le job = réglages de la phase, intervalle de checkpoint posé sur les deux tables | OK |
| spark-ref : messages relus dans Kafka = messages attendus | OK |
| spark-ref : alertes de refus de la table = référence (montant par payment_id), une ligne par refus | OK |
| spark-ref : paiements et refus par minute de la table = référence, pics = référence | OK |
| spark-ref : gravité attention et seuil nul pour les refus, critique pour les pics | OK |
| spark-ref : l'API sert les mêmes alertes que les tables | OK |
| spark-ref : contre-épreuve, référence dédoublonnée par event_id différentes des tables | OK |
| spark-ref : scénario avec des refus republiés, un pic | OK |
| spark-leviers : réglages lus par le job = réglages de la phase, intervalle de checkpoint posé sur les deux tables | OK |
| spark-leviers : messages relus dans Kafka = messages attendus | OK |
| spark-leviers : alertes de refus de la table = référence (montant par payment_id), une ligne par refus | OK |
| spark-leviers : paiements et refus par minute de la table = référence, pics = référence | OK |
| spark-leviers : gravité attention et seuil nul pour les refus, critique pour les pics | OK |
| spark-leviers : l'API sert les mêmes alertes que les tables | OK |
| spark-leviers : contre-épreuve, référence dédoublonnée par event_id différentes des tables | OK |
| spark-leviers : scénario avec des refus republiés, un pic | OK |
| consommateur : réglages lus par le job = réglages de la phase, intervalle de checkpoint posé sur les deux tables | OK |
| consommateur : messages relus dans Kafka = messages attendus | OK |
| consommateur : alertes de refus de la table = référence (montant par payment_id), une ligne par refus | OK |
| consommateur : paiements et refus par minute de la table = référence, pics = référence | OK |
| consommateur : gravité attention et seuil nul pour les refus, critique pour les pics | OK |
| consommateur : l'API sert les mêmes alertes que les tables | OK |
| consommateur : contre-épreuve, référence dédoublonnée par event_id différentes des tables | OK |
| consommateur : scénario avec des refus republiés, un pic | OK |
| consommateur : refus écrits par le consommateur = refus écrits à part par la requête Spark | OK |
| consommateur-arret : réglages lus par le job = réglages de la phase, intervalle de checkpoint posé sur les deux tables | OK |
| consommateur-arret : messages relus dans Kafka = messages attendus | OK |
| consommateur-arret : alertes de refus de la table = référence (montant par payment_id), une ligne par refus | OK |
| consommateur-arret : paiements et refus par minute de la table = référence, pics = référence | OK |
| consommateur-arret : gravité attention et seuil nul pour les refus, critique pour les pics | OK |
| consommateur-arret : l'API sert les mêmes alertes que les tables (hors refus de la minute de la rafale de débit) | OK |
| consommateur-arret : contre-épreuve, référence dédoublonnée par event_id et référence « ≥ seuil » différentes des tables | OK |
| consommateur-arret : scénario avec des refus republiés, un pic et une minute au seuil pile | OK |
| consommateur-arret : refus écrits par le consommateur = refus écrits à part par la requête Spark | OK |
| consommateur-arret : job tué pendant l'envoi puis relancé, tous les refus de la panne servis ensuite | OK |
| consommateur-arret : rafale de débit entièrement rattrapée | OK |

| Phase | Refus attendus / dans la table | Lignes de refus | Pics attendus / dans la table | Refus republiés |
|---|---|---|---|---|
| spark-ref | 359 / 359 | 359 | 1 / 1 | 18 |
| spark-leviers | 356 / 356 | 356 | 1 / 1 | 18 |
| consommateur | 347 / 347 | 347 | 2 / 2 | 12 |
| consommateur-arret | 5739 / 5739 | 5739 | 4 / 4 | 292 |

## Délai entre l'événement et l'API, avant et après (cible p99 < 2 s)

Refus du flux de mesure, hors arrêt du job ; sondeur toutes les 0,2 s depuis le réseau Docker.

| Phase | Refus | p50 | p95 | p99 | max | p99 depuis l'envoi Kafka | Durée médiane d'un lot | Appel API p50 | Appel API p95 | Cible |
|---|---|---|---|---|---|---|---|---|---|---|
| spark-ref | 359 | 2.61 s | 3.56 s | 4.05 s | 5.4 s | 4.04 s | 1299 ms | 130.6 ms | 223.5 ms | non atteinte |
| spark-leviers | 356 | 2.52 s | 3.39 s | 3.62 s | 4.28 s | 3.61 s | 1324 ms | 208.3 ms | 473.5 ms | non atteinte |
| consommateur | 347 | 0.29 s | 0.42 s | 0.45 s | 0.55 s | 0.45 s | 31 ms | 99.0 ms | 168.7 ms | atteinte |
| consommateur-arret | 332 | 0.28 s | 0.4 s | 0.46 s | 0.47 s | 0.45 s | 30.0 ms | 98.1 ms | 158.2 ms | atteinte |

## Où passe le temps d'un lot

Lots non vides du flux de mesure, d'après le journal de celui qui écrit la table. Écriture : traitement et écriture Delta pour Spark (addBatch), écriture et compaction pour le consommateur. Offsets : journal et commit des offsets du checkpoint pour Spark, validation des offsets Kafka pour le consommateur. Lots lents : écriture au-dessus de 2000 ms.

| Phase | Requête | Lots | Écriture p50 | Écriture p90 | Écriture max | Lots lents | État p50 | Offsets p50 |
|---|---|---|---|---|---|---|---|---|
| spark-ref | payment_failures | 121 | 1235 ms | 1970 ms | 3857 ms | 11 | 113 ms | 45 ms |
| spark-ref | payment_peaks | 121 | 1312 ms | 2065 ms | 3352 ms | 13 | 215 ms | 45 ms |
| spark-leviers | payment_failures | 121 | 1260 ms | 1339 ms | 3249 ms | 3 | 80 ms | 48 ms |
| spark-leviers | payment_peaks | 121 | 1304 ms | 1397 ms | 3143 ms | 2 | 149 ms | 47 ms |
| consommateur | payment_failures | 479 | 29 ms | 66 ms | 216 ms | 0 | 0 ms | 1 ms |
| consommateur | payment_peaks | 121 | 1329 ms | 2054 ms | 3303 ms | 14 | 217 ms | 46 ms |
| consommateur-arret | payment_failures | 456 | 27 ms | 63 ms | 188 ms | 0 | 0 ms | 1 ms |
| consommateur-arret | payment_peaks | 98 | 1990 ms | 2796 ms | 4550 ms | 48 | 228 ms | 47 ms |

Journal Delta de chaque table en fin de phase (minutes au seuil et rafale comprises pour la dernière) :

| Phase | Table | Versions | Écritures | Compactions | Checkpoints du journal | Fichiers actifs |
|---|---|---|---|---|---|---|
| spark-ref | payment_failures | 125 | 118 | 4 | 12 | 27 |
| spark-ref | payment_peaks | 126 | 121 | 2 | 12 | 24 |
| spark-leviers | payment_failures | 114 | 109 | 2 | 1 | 38 |
| spark-leviers | payment_peaks | 124 | 121 | 0 | 1 | 121 |
| consommateur | payment_failures | 366 | 347 | 18 | 3 | 5 |
| consommateur | payment_peaks | 125 | 121 | 2 | 12 | 23 |
| consommateur-arret | payment_failures | 396 | 376 | 19 | 3 | 15 |
| consommateur-arret | payment_peaks | 155 | 101 | 52 | 15 | 1 |

## Reprise après l'arrêt brutal (cible < 30 s)

22 refus envoyés pendant la panne. Tous servis par l'API 0.86 s après la relance, soit 11.66 s après l'arrêt : cible atteinte.

## Débit

Rafale de 10956 paiements (doublons compris), envoyée en 1.4 s, rattrapée 11.8 s après le début de l'envoi : **932 paiements/s** de bout en bout. 22 lots ; le plus gros : 500 messages (débit de traitement max 13236.0 messages/s).
