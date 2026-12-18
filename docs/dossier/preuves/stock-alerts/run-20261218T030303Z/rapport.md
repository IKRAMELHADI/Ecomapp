# Preuve de l'alerte « rupture proche »

Exécution UTC : 20261218T030303Z. Statut : **OK**.

Scénario : 900 mouvements de stock à 3/s sur 48 lignes produit/entrepôt, 5 % de doublons, seuil 5. Le job est tué (`docker kill`) 240 s après le début de l'envoi, reste arrêté 10 s, puis repart sur son checkpoint. Ensuite, une rafale de 20000 mouvements envoyés sans limite mesure le débit. Pas d'événement en retard (voir l'en-tête du script).

Référence indépendante : relecture de Kafka sur la plage exacte, doublons retirés, disponible le plus bas par ligne et par minute ; ruptures reconstituées ligne par ligne dans l'ordre des offsets.

| Vérification | Statut |
|---|---|
| messages relus dans Kafka = messages attendus | OK |
| alertes de la table = référence Kafka (valeur la plus basse par ligne et par minute), ni manquante ni en trop | OK |
| gravité critique si et seulement si le disponible le plus bas vaut 0 | OK |
| l'API sert les mêmes alertes que la table | OK |
| job tué pendant l'envoi puis relancé, retard rattrapé | OK |
| rafale entièrement rattrapée | OK |
| contre-épreuve : référence au seuil 4 et référence « dernière valeur de la minute » différentes de la table | OK |
| au moins une alerte critique et une rupture annoncée dans le scénario | OK |

Alertes : 137 attendues dont 84 critiques, 137 dans la table (317 lignes ajoutées), 137 servies par l'API.

## Délai entre l'événement et l'API (alertes levées avant l'arrêt du job, cible p95 < 5 s)

| Depuis | Alertes | p50 | p95 | max | Cible |
|---|---|---|---|---|---|
| l'heure de l'événement | 80 | 2.64 s | 3.64 s | 4.64 s | atteinte |
| l'envoi dans Kafka | 80 | 2.62 s | 3.61 s | 4.62 s | atteinte |

Le sondeur interroge l'API toutes les 0,5 s depuis le réseau Docker, avec la même horloge que le producteur.

## Ruptures annoncées avant d'arriver (avant l'arrêt du job)

Une rupture est annoncée quand, entre le passage de la ligne sous le seuil et l'envoi du mouvement qui la met à 0, l'API affiche pour cette ligne une alerte nouvelle ou plus basse. Une rupture brutale (vente qui vide la ligne d'un coup) ne laisse aucune avance possible.

| Ruptures | Annoncées | Part |
|---|---|---|
| toutes (35) | 17 | 48.6 % |
| progressives, passées sous le seuil avant 0 (17) | 17 | 100.0 % |
| avec au moins 5 s d'avance possible (16) | 16 | 100.0 % |
| brutales (18) | 0 | sans avance possible |

Avance possible médiane (progressives) : 22.33 s. Avance réelle médiane de l'annonce : 19.8 s.

## Débit

Rafale de 39831 messages (doublons compris), envoyée en 2.8 s, rattrapée 14.1 s après le début de l'envoi : **2816 messages/s** de bout en bout. 1 lots ; le plus gros : 39831 messages en 3198 ms (débit de traitement max 12455.0 messages/s).
