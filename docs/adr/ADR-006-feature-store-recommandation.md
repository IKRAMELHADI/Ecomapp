# ADR-006 : Feature store en instantanés Delta et recommandation en cascade

- Statut : acceptée par l'équipe le 18 décembre 2026
- Date : 8 décembre 2026, mise à jour le 17 décembre 2026 · Volet : extension hors énoncé (C2.3 et C2.4)
- Protocole d'évaluation, limites et mesures : [details/ADR-006-feature-store-recommandation.md](details/ADR-006-feature-store-recommandation.md)

## Contexte

La recommandation est une initiative d'AquaSave : des variables (catégorie, prix, popularité), un modèle testé face à la popularité, des produits actifs servis, des produits populaires pour un nouveau visiteur. AquaSave n'a pas d'historique (24 produits, un produit par commande). Olist en a un (98 199 commandes), mais 96,9 % de ses clients n'achètent qu'une fois, et rien ne relie ses produits à ceux d'AquaSave. La méthode se prouve donc sur Olist, le service porte sur AquaSave.

## Options

| Option | Forces | Faiblesses |
|---|---|---|
| Feast | registre, point-in-time, base en ligne | un outil de plus pour deux tables |
| **Tables Delta, un instantané par mois** | point-in-time par construction, déjà gouvernées, lues sans Spark | pas de base en ligne |
| Popularité seule | répond toujours | même liste pour tous |
| Factorisation (ALS) | personnalise | presque aucun client ne revient |
| **Cascade : co-achat ou fiches similaires, puis catégorie, puis popularité** | une raison lisible par produit ; la meilleure à l'évaluation | co-achat rare ; similarité non évaluable hors ligne |

## Décision

**Feature store** : tables Delta en consumption, écrites par le compte `lake-features`. Un instantané ne compte que les ventes strictement antérieures à sa date ; sans cette règle, l'évaluation verrait le futur.

**Modèle** : la cascade, retenue par une règle écrite avant le calcul (battre la popularité à deux coupures, intervalles de Wilson sans recouvrement). Sur AquaSave, la première étape est la similarité des fiches, calculée sur CPU par un petit modèle d'embedding embarqué dans l'image, sans réseau ni clé.

**Service** : `GET /v1/recommendations` dans l'API Dashboard, en lecture seule et sans jeton ; produits inactifs écartés au moment de servir ; produits populaires pour un produit inconnu. Le conteneur `batch` recalcule les listes toutes les 15 minutes.

**CAP et BASE** : cohérence à terme assumée ; la route renvoie `as_of` et l'âge de la table. Une liste un peu ancienne ne coûte ni argent ni stock ; une fiche vide coûterait plus.

## Conséquences

- Apports, mesurés : réussite à 4 produits de 10,2 % et 7,4 % contre 1,8 % et 0,5 % pour la popularité ; une fuite d'un mois ferait croire à 37 %, et la preuve la détecte ; 329 520 recommandations identiques à un recalcul indépendant ; route p95 19,7 ms ; sur AquaSave, 35 % des voisins dans la même catégorie contre 13 % au hasard.
- Coûts et risques : taux valables pour Olist seulement ; un produit créé n'arrive qu'à la passe suivante ; image alourdie de 0,8 Go ; pas de recommandation par client.
- Plan B : Feast et une base clé-valeur si les variables doivent être fraîches ; test A/B face à la popularité quand il y aura des clics.
