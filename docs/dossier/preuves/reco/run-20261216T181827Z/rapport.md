# Modèle de recommandation Olist (E2)

Exécution UTC : 20261216T181827Z. Statut : **OK**.

Sur la fiche d'un produit, on propose des produits ; c'est réussi si l'un d'eux fait partie de la même commande. L'évaluation est recalculée depuis les CSV d'origine, en Python pur, avec une copie indépendante des règles, puis comparée à la table du lake, comme la décision et les recommandations servies.

| Vérification | Statut |
|---|---|
| le job reco-olist passe ses 7 contrôles | OK |
| fenêtre de popularité identique au recalcul (365 j, choisie à la première coupure) | OK |
| olist_evaluation identique au recalcul (12 lignes : 3 modèles, 2 coupures, k = 4 et 10) | OK |
| modèle servi identique à la règle de décision recalculée (cascade) | OK |
| olist_recommendations identique au recalcul (329520 lignes) | OK |
| contre-épreuve : un modèle qui lit l'instantané du mois suivant est détecté et paraît meilleur | OK |

Cas de test : 1478 à la coupure du 2018-03-01, 1360 à la coupure du 2018-06-01 (produits consultés dans les commandes d'au moins deux produits, trois mois après chaque coupure). Réussites à 4 produits de la popularité à la première coupure, selon la fenêtre : 30 jours : 18, 90 jours : 15, 365 jours : 27. Fenêtre retenue : 365 jours.

| Coupure | Modèle | k | Cas | Réussite | Intervalle à 95 % | Même catégorie | Couverture | Inatteignables | Bat la popularité |
|---|---|---|---|---|---|---|---|---|---|
| 2018-03-01 | cascade | 4 | 1478 | 10,2 % | 8,8 % à 11,9 % | 76,0 % | 2,62 % | 668 | oui |
| 2018-03-01 | categorie | 4 | 1478 | 5,3 % | 4,2 % à 6,5 % | 75,2 % | 1,05 % | 668 | oui |
| 2018-03-01 | popularite | 4 | 1478 | 1,8 % | 1,3 % à 2,6 % | 36,3 % | 0,02 % | 668 | — |
| 2018-06-01 | cascade | 4 | 1360 | 7,4 % | 6,1 % à 8,9 % | 75,4 % | 2,27 % | 570 | oui |
| 2018-06-01 | categorie | 4 | 1360 | 1,8 % | 1,2 % à 2,6 % | 74,3 % | 0,81 % | 570 | oui |
| 2018-06-01 | popularite | 4 | 1360 | 0,5 % | 0,2 % à 1,1 % | 43,1 % | 0,02 % | 570 | — |
| 2018-03-01 | cascade | 10 | 1478 | 12,7 % | 11,1 % à 14,4 % | 76,3 % | 4,07 % | 668 | oui |
| 2018-03-01 | categorie | 10 | 1478 | 7,9 % | 6,6 % à 9,4 % | 75,2 % | 2,36 % | 668 | oui |
| 2018-03-01 | popularite | 10 | 1478 | 2,9 % | 2,2 % à 3,9 % | 53,7 % | 0,05 % | 668 | — |
| 2018-06-01 | cascade | 10 | 1360 | 9,7 % | 8,2 % à 11,4 % | 75,8 % | 3,53 % | 570 | oui |
| 2018-06-01 | categorie | 10 | 1360 | 4,6 % | 3,6 % à 5,9 % | 74,5 % | 1,94 % | 570 | oui |
| 2018-06-01 | popularite | 10 | 1360 | 1,2 % | 0,8 % à 2,0 % | 56,0 % | 0,04 % | 570 | — |

Modèle servi : **cascade** (règle : battre la popularité aux deux coupures, sans recouvrement des intervalles ; sinon la popularité). Instantané servi : 2018-10-01.

| Table | Recalcul | Lake | Absentes | En trop | Différentes |
|---|---|---|---|---|---|
| `olist_evaluation` | 12 | 12 | 0 | 0 | 0 |
| `olist_recommendations` | 329520 | 329520 | 0 | 0 | 0 |
| contre-épreuve, évaluation | 8 | 8 | 0 | 0 | 8 |

Contre-épreuve : les fonctions du job, avec l'instantané du mois qui suit chaque coupure. Le modèle voit alors le premier mois de la période de test, et paraît meilleur qu'il n'est :

| Coupure et modèle | Réussite honnête à 4 | Avec un mois de fuite |
|---|---|---|
| 2018-03-01 popularite | 1,8 % | 2,2 % |
| 2018-03-01 cascade | 10,2 % | 37,3 % |
| 2018-06-01 popularite | 0,5 % | 0,5 % |
| 2018-06-01 cascade | 7,4 % | 38,2 % |

Exemple servi, produit `0011c512eb256aa0dbbb544d8dffcf6e` (auto) :

| Rang | Produit | Raison | Catégorie |
|---|---|---|---|
| 1 | `cae8c962ad47ff05a508e6fec4146e1a` | co_achat | auto |
| 2 | `401717fdb76bea40aad511f64ab03c92` | co_achat | auto |
| 3 | `5a6849f9db912b68be72145d959d61d2` | co_achat | auto |
| 4 | `629e019a6f298a83aeecc7877964f935` | categorie | auto |
| 5 | `1613b819ab5dae53aead2dbb4ebdb378` | categorie | auto |
| 6 | `a50acd33ba7a8da8e9db65094fa990a4` | categorie | auto |
| 7 | `4fcb3d9a5f4871e8362dfedbdb02b064` | categorie | auto |
| 8 | `3cb39171fd36c50097f2dedbbe0dfe6e` | categorie | auto |
| 9 | `1dec4c88c685d5a07bf01dcb0f8bf9f8` | categorie | auto |
| 10 | `f4f67ccaece962d013a4e1d7dc3a61f7` | categorie | auto |

Durées : build 1.1 s, minio 0.5 s, comptes 2.5 s, features 28.6 s, job 51.1 s, recalcul 36.4 s.

Fichiers : `results.json`, un `.log` par commande.
