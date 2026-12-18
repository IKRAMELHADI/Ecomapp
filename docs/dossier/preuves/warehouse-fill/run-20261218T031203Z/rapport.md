# Preuve de l'alerte « saturation proche » et du remplissage des entrepôts

Exécution UTC : 20261218T031203Z. Statut : **OK**.

Scénario : 1500 mises à jour du stock de 5 entrepôts à 3/s, 5 % de doublons, seuil 90 %. Le job est tué (`docker kill`) 420 s après le début de l'envoi, reste arrêté 10 s, puis repart sur son checkpoint. L'état des entrepôts est lu dans l'API une fois le retard rattrapé. Ensuite, une rafale de 20000 mises à jour envoyées sans limite mesure le débit. Pas d'événement en retard (voir l'en-tête du script).

Référence indépendante : relecture de Kafka sur la plage exacte, doublons retirés, pic du remplissage par entrepôt et par minute, dernier état de chaque entrepôt avant la rafale ; saturations reconstituées entrepôt par entrepôt dans l'ordre des offsets. 1 minute(s) culminent exactement à 90 % : la contre-épreuve « ≥ » a de quoi échouer.

| Vérification | Statut |
|---|---|
| messages relus dans Kafka = messages attendus | OK |
| alertes de la table = référence Kafka (pic par entrepôt et par minute), ni manquante ni en trop | OK |
| gravité critique si et seulement si le pic vaut 100 % | OK |
| l'API sert les mêmes alertes que la table | OK |
| /warehouses avant la rafale = dernier état de chaque entrepôt d'après Kafka, taux et statut cohérents | OK |
| job tué pendant l'envoi puis relancé, retard rattrapé | OK |
| rafale entièrement rattrapée | OK |
| contre-épreuve : référence « pic ≥ 90 % » et référence « dernière valeur de la minute » différentes de la table | OK |
| au moins une alerte critique et une saturation annoncée dans le scénario | OK |

Alertes : 32 attendues dont 27 critiques, 32 dans la table (878 lignes ajoutées), 32 servies par l'API.

## État des entrepôts servi par l'API (avant la rafale)

| Entrepôt | Stock | Capacité | Remplissage | Statut |
|---|---|---|---|---|
| 1 | 512 | 1000 | 51.2 % | normal |
| 2 | 806 | 1500 | 53.8 % | normal |
| 3 | 734 | 800 | 91.8 % | saturation_proche |
| 4 | 685 | 1200 | 57.1 % | normal |
| 5 | 1797 | 2000 | 89.9 % | normal |

## Délai entre l'événement et l'API (alertes levées avant l'arrêt du job, cible p95 < 5 s)

| Depuis | Alertes | p50 | p95 | max | Cible |
|---|---|---|---|---|---|
| l'heure de l'événement | 22 | 3.0 s | 3.68 s | 3.93 s | atteinte |
| l'envoi dans Kafka | 22 | 2.99 s | 3.66 s | 3.92 s | atteinte |

Le sondeur interroge l'API toutes les 0,5 s depuis le réseau Docker, avec la même horloge que le producteur.

## Saturations annoncées avant le plein (avant l'arrêt du job)

Une saturation est annoncée quand, entre le passage de l'entrepôt au-dessus du seuil et l'envoi de la mise à jour qui le remplit, l'API affiche pour cet entrepôt une alerte nouvelle ou plus haute. Une grosse livraison qui remplit l'entrepôt d'un coup ne laisse aucune avance possible.

| Saturations | Annoncées | Part |
|---|---|---|
| toutes (18) | 14 | 77.8 % |
| progressives, passées au-dessus du seuil avant le plein (14) | 14 | 100.0 % |
| avec au moins 5 s d'avance possible (14) | 14 | 100.0 % |
| brutales (4) | 0 | sans avance possible |

Avance possible médiane (progressives) : 15.5 s. Avance réelle médiane de l'annonce : 11.71 s.

## Débit

Rafale de 20968 messages (doublons compris), envoyée en 1.6 s, rattrapée 12.6 s après le début de l'envoi : **1669 messages/s** de bout en bout. 1 lots ; le plus gros : 20968 messages en 3375 ms (débit de traitement max 6212.7 messages/s).
