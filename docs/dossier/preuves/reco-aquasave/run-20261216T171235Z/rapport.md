# Recommandations AquaSave par similarité des fiches (E6)

Exécution UTC : 20261216T171235Z. Statut : **OK**.

Sur une fiche produit, on propose les 4 fiches actives les plus proches par le sens (nom, description, attributs), puis les produits vendus de la même catégorie, puis les plus vendus. Les tables du lake sont comparées à un recalcul en Python pur depuis le fichier du catalogue, avec une copie indépendante des règles.

| Vérification | Statut |
|---|---|
| le job reco-aquasave passe ses 6 contrôles | OK |
| un seul instantané dans les tables | OK |
| aquasave_recommendations identique au recalcul (96 lignes) | OK |
| aquasave_products identique au recalcul (24 produits, 0 vendus sur la fenêtre) | OK |
| textes et vecteurs identiques au recalcul depuis le fichier du catalogue (24) | OK |
| voisins de la même catégorie : 35,4 %, au-dessus du hasard (13,0 %) et de chacun des 200 mélanges de fiches (au plus 26,0 %) | OK |
| contre-épreuve : avec les fiches mélangées, les listes diffèrent de la table | OK |
| l'API sert les 24 listes du recalcul, 4 produits actifs chacune | OK |
| sans produit consulté : les produits populaires du recalcul, ou 503 s'il n'y en a pas | OK |
| API : p95 < 500 ms sur 120 appels | OK |

Catalogue : 24 produits, 24 actifs, 0 vendus sur la fenêtre de popularité. Instantané : 2026-12-17.

| Table | Recalcul | Lake | Absentes | En trop | Différentes |
|---|---|---|---|---|---|
| `aquasave_recommendations` | 96 | 96 | 0 | 0 | 0 |
| `aquasave_products` | 24 | 24 | 0 | 0 | 0 |
| `aquasave_embeddings` | 24 | 24 | 0 | 0 | 0 |
| contre-épreuve, listes | 96 | 96 | 0 | 0 | 96 |

La catégorie n'est pas donnée au modèle. Part des 4 voisins qui sont de la même catégorie que le produit :

| Cas | Même catégorie |
|---|---|
| Fiches du catalogue | 35,4 % |
| Tirage au hasard parmi les fiches actives | 13,0 % |
| Fiches mélangées entre produits, moyenne de 200 mélanges | 13,1 % |
| Fiches mélangées entre produits, meilleur des 200 mélanges | 26,0 % |

Exemple, le produit dont le premier voisin est le plus proche : 1014, Kit goutte-à-goutte pour balcon (jardin).

| Rang | Produit | Nom | Catégorie | Similarité |
|---|---|---|---|---|
| 1 | 1019 | Arrosoir de jardin 5 litres | recuperation_eau | 0,798 |
| 2 | 1015 | Tuyau poreux d'arrosage 10 mètres | jardin | 0,735 |
| 3 | 1017 | Récupérateur d'eau de pluie 100 litres | recuperation_eau | 0,699 |
| 4 | 1011 | Compteur de volume pour tuyau d'arrosage | mesure | 0,678 |

API : 120 appels à `GET /v1/recommendations`, p50 15,8 ms, p95 19,7 ms. Sans produit consulté : code 503.

Limite : le recalcul utilise le même modèle d'embedding que le job. Il contrôle les règles, pas le modèle ; le modèle se juge sur la part des voisins de même catégorie.

Durées : build 1.1 s, minio 0.4 s, comptes 1.8 s, job 27.6 s, recalcul 5.1 s, api 3.1 s.

Fichiers : `results.json`, un `.log` par commande.
