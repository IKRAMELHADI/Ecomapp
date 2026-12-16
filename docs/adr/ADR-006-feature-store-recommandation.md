# ADR-006 : Feature store en instantanés Delta et recommandation par co-achat, catégorie et popularité

- Statut : proposé par Idriss, à valider en équipe
- Date : 8 décembre 2026
- Volet : extension proposée par l'équipe, hors énoncé (données et indicateurs : compétences C2.3 et C2.4)

## Contexte

La recommandation de produits est une initiative d'AquaSave, pas une exigence de l'énoncé. La répartition demande de préparer des variables utiles (catégorie, prix, popularité), de tester un modèle face à une référence fondée sur la popularité, puis de servir des produits actifs du catalogue, avec des produits populaires pour un nouveau visiteur. Le périmètre reste donc limité.

Ce que disent les données :

- **AquaSave n'a pas encore d'historique.** Le catalogue de démonstration compte 24 produits, en 6 catégories de 4, et le service Commandes ne prend qu'un produit par commande. Les services ne publient leurs événements que depuis le 16/12 : il n'existe que quelques commandes de recette. Depuis la même date, ces 24 produits sont dans le lake (`curated/events/products`), et les ventes AquaSave se rangent par jour et catégorie (`consumption/sales_daily_category`).
- **Olist est le seul historique réel.** Il compte 98 199 commandes vendues sur deux ans. Mais 96,9 % des clients n'y commandent qu'une fois, et 3,3 % des commandes seulement ont plusieurs produits. Sur nos périodes de test, 431 clients sur 18 577 avaient déjà acheté.
- **Rien ne relie les produits des deux jeux.** Faire correspondre un produit Olist à un mousseur AquaSave serait une donnée inventée.

D'où une démonstration en deux temps. La méthode se prouve sur Olist : les variables, le modèle et l'évaluation. Le service porte sur AquaSave : les mêmes fonctions, appliquées à ses commandes quand elles existeront. Ce qui passe d'un jeu à l'autre, c'est l'ordre des stratégies et les réglages, pas les taux de réussite.

## Options étudiées

**Feature store.**

| Option | Pour | Contre |
|---|---|---|
| Feast | registre des variables, jointures point-in-time, stockage en ligne (SQLite ou Redis) | un registre, une étape de matérialisation et une dépendance de plus, pour deux tables |
| **Tables Delta, un instantané par mois** | point-in-time par construction ; déjà couvertes par le catalogue, les droits par compte et le time travel ; lisibles par l'API sans Spark | pas de base en ligne ; une variable peut avoir un mois de retard |
| Variables calculées à la demande depuis curated | toujours à jour | fuite sur le futur facile dans l'évaluation ; calcul à chaque appel ; l'API devrait lire curated, qui lui est fermé |

**Modèle.**

| Option | Pour | Contre |
|---|---|---|
| Popularité (référence) | toujours une réponse, même pour un produit neuf | la même liste pour tout le monde |
| Catégorie, puis popularité | ne demande pas de panier ; reste la seule possible avec des commandes à un produit | ne trouve que des produits de la même catégorie |
| **Cascade : co-achat, puis catégorie, puis popularité** | chaque produit proposé a une raison lisible ; la meilleure à l'évaluation | le co-achat ne couvre que les produits déjà achetés avec d'autres (14 % des produits connus à la première coupure) ; vide sur AquaSave tant qu'Orders prend un seul produit |
| Factorisation de matrice (ALS) | personnalise par client | presque tous les clients n'achètent qu'une fois ; difficile à expliquer ; un réglage de plus à justifier |
| Similarité des descriptions (embeddings) | trouve des produits proches sans historique | Olist n'a pas le texte des descriptions ; c'est un bonus IA à part (« produits similaires ») |

**Rythme et lieu du calcul.** Une popularité sur des mois ne bouge pas en une minute : un batch suffit, comme l'ADR-005 l'a décidé pour l'analyste et le gestionnaire du catalogue. Pour servir les listes, deux lieux étaient possibles : un service d'Ameni, comme le prévoyait la répartition, ou l'API Dashboard. Le découpage de l'enseignant place la lecture des données dans `data/`, et Commandes est le seul service qui en appelle d'autres.

## Décision

**Le feature store** est fait de deux tables Delta, écrites par `features-olist` avec un compte MinIO dédié, `lake-features` (lecture de curated, écriture de `consumption/features` et `consumption/reco`) :

- `consumption/features/olist_products` : une ligne par produit et par instantané, le 1er de chaque mois. Elle donne la catégorie, le prix moyen par article, les commandes distinctes sur 30, 90 et 365 jours et au total, et la date de première vente ;
- `consumption/features/olist_copurchase` : les paires de produits d'une même commande, dans les deux sens, avec leur nombre de commandes.

Un instantané ne compte que les ventes strictement antérieures à sa date, à 0 h UTC, et un produit n'y apparaît qu'après sa première vente. Ce point-in-time est la règle centrale : sans lui, l'évaluation verrait des ventes que le modèle ne pouvait pas connaître.

**Le protocole d'évaluation est fixé avant le modèle.**

- Le contexte est une fiche produit. Un cas est un produit d'une commande d'au moins deux produits, et le cas est réussi si l'un des 4 produits proposés fait partie de la même commande. Le rapport donne aussi la réussite à 10 produits.
- Il y a deux coupures, au 1er mars et au 1er juin 2018, avec trois mois de test chacune. Le modèle ne lit que l'instantané de la coupure.
- Chaque taux a son intervalle de Wilson à 95 %. Un candidat n'est retenu que s'il bat la popularité aux deux coupures, sans recouvrement des intervalles.
- La fenêtre de popularité se choisit sur la première coupure seulement.

**Le modèle retenu est la cascade** : co-achats les plus fréquents, puis produits les plus commandés de la même catégorie, puis produits les plus commandés. Les égalités se départagent par le total, puis l'identifiant. Seuls les produits vendus dans la fenêtre sont proposés par catégorie ou par popularité. La règle a retenu une fenêtre de 365 jours. `reco-olist` écrit l'évaluation dans `consumption/reco/olist_evaluation`, et les 10 produits de chaque produit du catalogue dans `consumption/reco/olist_recommendations`, avec leur raison et une liste sans produit consulté.

**La route `GET /v1/recommendations`** est dans l'API Dashboard, en lecture seule. Son contrat est écrit avant le code, dans `data/api/openapi.yaml`.

- Elle lit la liste du produit, les variables du feature store au même instantané, et le statut du catalogue, pour écarter les produits inactifs au moment de servir.
- Un produit neuf ou inconnu reçoit les produits populaires, sans erreur.
- Les droits sont ceux de `/summary` : `service_account` est refusé.
- Tant que les tables AquaSave n'existent pas, la route répond 503. Le catalogue est dans le lake depuis le 16/12, mais les recommandations AquaSave ne sont pas calculées : c'est toujours le cas.

## Mesures

| Ce qui est vérifié | Résultat | Preuve |
|---|---|---|
| Feature store identique à un recalcul indépendant depuis les CSV | 339 143 lignes de variables et 76 502 paires, 0 écart | `data/validation/features` |
| Un instantané qui voit un jour de trop est détecté | 991 lignes en trop et 8 297 différentes | `data/validation/features` |
| Lecture des variables et des co-achats d'un produit par le compte de l'API | p50 27,3 ms, p95 31,6 ms | `data/validation/features` |
| Réussite à 4 produits, mars puis juin | cascade 10,2 % et 7,4 % ; catégorie puis popularité 5,3 % et 1,8 % ; popularité 1,8 % et 0,5 % | `data/validation/reco` |
| Réussite à 10 produits, mars puis juin | cascade 12,7 % et 9,7 % ; popularité 2,9 % et 1,2 % | `data/validation/reco` |
| Même catégorie qu'un produit de la commande, à 4 produits | cascade 75 à 76 % ; popularité 36 à 43 % | `data/validation/reco` |
| Évaluation, décision et 329 520 recommandations identiques à un recalcul indépendant | 0 écart | `data/validation/reco` |
| Effet d'une fuite d'un mois sur l'évaluation | la cascade passerait à 37,3 % et 38,2 % : la preuve la détecte | `data/validation/reco` |
| Durée des deux jobs sur Olist | 24 s et 42 s | journaux des preuves |
| Route : rôles, repli, produits inactifs, bornes des paramètres | 20 tests, 10 mutations détectées | `data/api/tests` |

La contre-épreuve d'E2 est l'argument principal du point-in-time. Avec un seul mois de fuite, on présenterait un modèle quatre à cinq fois meilleur qu'il n'est.

## Conséquences

Ce que l'on gagne :

- des recommandations explicables : chaque produit vient avec sa raison (`co_achat`, `categorie`, `populaire`), affichable et testable ;
- un modèle choisi par une règle écrite d'avance, sur deux périodes, et non sur une impression ;
- un feature store sans nouvel outil, gouverné comme le reste du lake, et relu par l'API en quelques dizaines de millisecondes ;
- un service qui répond toujours, même pour un produit neuf ou un visiteur sans historique.

Ce que l'on accepte, à dire à l'oral :

- les taux de réussite ne valent que pour Olist. AquaSave n'a pas d'historique, et son catalogue de 24 produits ne se compare pas aux 32 951 d'Olist ;
- sur AquaSave, tant qu'une commande ne compte qu'un produit, il n'y aura pas de co-achat : c'est la catégorie, puis la popularité, qui sera servie. Elle bat aussi la popularité sur Olist, mais nettement moins bien : 5,3 % et 1,8 %, contre 10,2 % et 7,4 % pour la cascade ;
- l'évaluation mesure un indice, un autre produit de la même commande, et non un clic ni une vente provoquée. Il n'y a ni test A/B ni mesure en ligne ;
- 42 à 45 % des cas sont inatteignables : les autres produits de la commande n'avaient jamais été vendus. Sur les cas atteignables, la cascade réussit 18,6 % à la première coupure ;
- la fenêtre de 365 jours ne gagne que de quelques cas (27 contre 18 et 15) : elle est retenue par la règle, pas parce qu'elle est nettement meilleure ;
- la cascade ne propose que 2 à 3 % des produits connus : surtout des produits qui se vendent déjà ;
- pas de recommandation par client : elle ne concernerait qu'environ 2 % des clients, et demanderait que l'API lise un historique par client, donc une donnée personnelle, même pseudonymisée ;
- un instantané par mois, recalculé en entier à chaque lancement, et pas de base en ligne. À plus grande échelle, il faudrait n'ajouter que le dernier instantané et servir les variables depuis une base clé-valeur ;
- un produit désactivé est retiré de la liste sans être remplacé, donc la liste peut compter moins de produits que demandé. Le statut est celui de la dernière copie du catalogue dans le lake ;
- le catalogue du lake vient du fichier de départ (`data/seed/aquasave_catalog.json`), déposé en zone raw puis contrôlé en staging, et non du service Catalogue, qui n'est pas encore dans le compose. Un produit modifié dans le service n'arrive dans le lake qu'avec un nouveau dépôt du fichier. La source se remplacera par une lecture GraphQL du service ; les zones et les contrôles ne changent pas.

## Compromis CAP et BASE

Les recommandations sont cohérentes à terme (BASE). Elles décrivent les ventes jusqu'au dernier instantané, et le statut des produits tel qu'il était lors de la dernière copie du catalogue. La route ne cache pas ce retard : elle renvoie l'instantané `as_of`, la version Delta lue et l'âge de la table. Il n'y a pas de transaction entre le catalogue et les listes. Un produit désactivé entre deux calculs est écarté au moment de servir, mais un produit nouveau n'apparaît qu'au calcul suivant. Pour une recommandation, ce compromis est acceptable : une liste un peu ancienne ne fait perdre ni argent ni stock, alors qu'un service qui refuserait de répondre laisserait une fiche vide.

À l'intérieur du lake, chaque table n'a qu'un écrivain, et chaque écriture est atomique : l'API lit une version entière de la liste, jamais un calcul à moitié écrit.

## Évolutions possibles

- Une recommandation par client, si le nombre de clients qui reviennent le justifie, avec une table d'historique pseudonymisée et ses droits.
- La similarité des descriptions AquaSave (embeddings), pour les produits neufs ; c'est le bonus IA « produits similaires ».
- Un seuil minimal de commandes communes pour garder un co-achat, à évaluer avec la même règle.
- Une mesure en ligne : taux de clic sur le bloc de recommandations, puis un test A/B face à la popularité.
