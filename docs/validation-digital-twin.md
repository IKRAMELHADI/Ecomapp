# Validation du Digital Twin

Base testée le 16 décembre 2026 sur feature/olist-etl, commit 9b93c66. [Reproduction](demo-digital-twin.md) · [Hypothèses](innovation-digital-twin.md) · [Mesures CSV](../docs/preuves/validation/digital_twin_results.csv) · [JSON](../docs/preuves/validation/digital_twin_results.json) · [Preuve navigateur](../docs/preuves/validation/digital_twin_chrome.json).

## Parcours Chrome réel

Chrome 158.0.8127.108, 1 500 × 1 080 et 390 × 844. Capture Inventory sur la plateforme jetable SmartStock avec cinq sites et quatre références synthétiques. Le navigateur a vérifié la navigation aller-retour, une erreur 503 injectée sur la capture puis la reprise, l'attente de calcul, les deux sources, le changement de scénario, J0, fermeture de Lyon Est à J3, lecture, pause, fin, réouverture, alignement des liens, comparaison, proposition et relecture. Aucun dépassement de largeur du document à 390 px. Les tableaux défilent localement. Le contrôle 503 est simulé, les résultats métier et captures proviennent du moteur réel.

![Résultats vérifiés](assets/digital-twin/solutions.png)

| Scénario | Demandes servies | Satisfaction | Ruptures | Ajout |
|---|---:|---:|---:|---:|
| Activité normale | 150 / 150 | 100 % | — | 0 |
| Crise SmartStock | 266 / 330 | 80,61 % | 12 | 0 |
| Crise Max Available | 264 / 330 | 80,00 % | 10 | 0 |
| Crise First Fit | 262 / 330 | 79,39 % | 16 | 0 |
| Correction SmartStock | 286 / 330 | 86,67 % | 12 | 90 |

Horizon dix jours, 15 demandes par jour avant variation, +120 %, graine 42, fermeture du site 2 de J3 à J5 inclus. Les trois corrections sont calculées face à la crise. Max Available provoque deux ruptures de moins et sert deux demandes de moins. La correction retenue à J1 livre 22 unités de chacune des quatre références à Lyon Est et deux douchettes à Bordeaux. Les 90 unités supplémentaires donnent 20 demandes servies en plus dans cette expérience. Ce résultat dépend de la graine et de la disponibilité de ces ressources.

## Tests et isolation

Neuf tests unittest réussis. Quatre couvrent les limites, la demande nulle, le stock nul, la pression élevée, la conservation, les réservations, la capacité, la fermeture, le retour en service et les mêmes flux jusqu'à 30 jours. Quatre couvrent l'Advisor. Un test paramétré de fait par boucles vérifie les accès, l'expiration, l'émetteur, l'audience, les combinaisons interdites, l'accès à la capture d'un tiers et le rejet 429. Les identifiants erronés, quantités négatives, dépassements de budget, commandes arbitraires et gains fournis par le modèle sont rejetés.

| Fournisseur | Preuve |
|---|---|
| LLM réel | Non testé. Aucune configuration dédiée disponible |
| Client simulé | Réponse JSON contrôlée, réponse invalide, absence de secrets et noms dans les messages, panne et timeout simulés |
| Analyse par règles | Exécutée avec Java dans les tests et dans Chrome. Rejeu déterministe et classement contrôlés |

Le test compare intégralement les lignes PostgreSQL avant et après le parcours. Les 20 lignes de stock sont inchangées. Zéro réservation, commande, paiement ou ligne d'Outbox dans chacun des trois services. Aucun producteur Kafka n'est appelé. Le broker n'est pas démarré dans ce test, aucun offset externe n'a été mesuré. Les résultats Kafka précédents de SmartStock ne sont pas attribués au jumeau.

Le parcours Chrome SmartStock publié a également réussi avec la façade enrichie, en redirigeant ses captures et son JSON vers un dossier temporaire. Le contrat OpenAPI 3.1 a été validé avec openapi-spec-validator. Les 292 tests historiques et le benchmark SmartStock complet n'ont pas été rejoués. Aucun changement dans les trois stratégies ni les services métier.

## Mesure de temps

Jeu synthétique indépendant, quatre produits, cinq sites, demande doublée et panne du site 2 à partir de J3 (J1 pour l'horizon d'une journée). Graines 42, 43, 44. Neuf lots, 27 résultats et 56 880 décisions. Chaque lot regroupe les trois stratégies. La colonne batch_ms répète le même temps sur ses trois lignes, sans cumul. Les empreintes de demande sont identiques au sein de chaque lot.

| Demandes par stratégie | Horizon | Durée médiane du lot |
|---:|---:|---:|
| 20 | 1 jour | 116,70 ms |
| 300 | 10 jours | 188,43 ms |
| 6 000 | 30 jours | 384,75 ms |

Chronométrage perf_counter autour de run, incluant la préparation des demandes, le lancement de la JVM, les trois simulations et les agrégations Python, hors compilation, HTTP et LLM. Trois répétitions par taille donnent un ordre de grandeur local. À 300 demandes et graine 44, First Fit en satisfait 279 contre 278 pour chacune des autres stratégies. Aucun classement universel ne découle de cet échantillon.
