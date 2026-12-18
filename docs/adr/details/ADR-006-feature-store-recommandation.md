# ADR-006 : Feature store en instantanés Delta et recommandation par co-achat, catégorie et popularité

- Statut : accepté par l'équipe le 18 décembre 2026
- Date : 8 décembre 2026, complété le 16 décembre 2026 (similarité des fiches sur AquaSave), mis à jour le 17 décembre 2026 (calcul automatique, catalogue lu dans le service)
- Volet : extension proposée par l'équipe, hors énoncé (données et indicateurs : compétences C2.3 et C2.4)

## Contexte

La recommandation de produits est une initiative d'AquaSave, pas une exigence de l'énoncé. La répartition demande de préparer des variables utiles (catégorie, prix, popularité), de tester un modèle face à une référence fondée sur la popularité, puis de servir des produits actifs du catalogue, avec des produits populaires pour un nouveau visiteur. Le périmètre reste donc limité.

Ce que disent les données :

- **AquaSave n'a pas encore d'historique.** Le catalogue de démonstration compte 24 produits, en 6 catégories de 4, et le service Commandes ne prend qu'un produit par commande. Les services ne publient leurs événements que depuis le 16/12 : il n'existe que quelques commandes de recette. Depuis la même date, ces 24 produits sont dans le lake (`curated/events/products`), et les ventes AquaSave se rangent par jour et catégorie (`consumption/sales_daily_category`).
- **Olist est le seul historique réel.** Il compte 98 199 commandes vendues sur deux ans. Mais 96,9 % des clients n'y commandent qu'une fois, et 3,3 % des commandes seulement ont plusieurs produits. Sur nos périodes de test, 431 clients sur 18 577 avaient déjà acheté.
- **Rien ne relie les produits des deux jeux.** Faire correspondre un produit Olist à un mousseur AquaSave serait une donnée inventée.

D'où une démonstration en deux temps. La méthode se prouve sur Olist : les variables, le modèle et l'évaluation. Le service porte sur AquaSave : la même cascade, dont la première étape change, puisqu'il n'y a pas de co-achat à compter. Ce qui passe d'un jeu à l'autre, c'est l'ordre des stratégies et les réglages, pas les taux de réussite.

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
| **Similarité des fiches (embeddings), sur AquaSave** | trouve des produits proches sans historique ; un produit neuf ou jamais vendu a ses voisins | Olist n'a pas le texte des descriptions : aucune évaluation hors ligne possible ; un modèle de plus dans l'image |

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

**Sur AquaSave, la première étape est la similarité des fiches** (16/12). C'est le bonus « produits similaires sur une fiche » de la répartition, placé dans la cascade plutôt qu'à côté : une seule route et une seule liste. `reco-aquasave` lit le catalogue en zone curated et calcule un vecteur par fiche, à partir du nom, de la description et des attributs. La catégorie n'est pas donnée au modèle : elle sert à le contrôler. Les 4 fiches actives les plus proches, par similarité cosinus, forment la première étape, avec la raison `similaire`. Viennent ensuite les produits vendus de la même catégorie, puis les plus vendus, comme sur Olist : c'est la même fonction, avec le nom de sa première étape en paramètre. Au-delà de 4, la similarité ne ferait plus que classer tout le catalogue.

Le modèle d'embedding est `paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions, 0,2 Go), exécuté sur CPU par `fastembed`. Il est embarqué dans l'image à la construction : le job tourne sans réseau, sans clé, et aucun texte ne sort de la plateforme. Les variables sont dans `consumption/features/aquasave_products` (catégorie, prix, commandes confirmées sur 30, 90 et 365 jours) et les vecteurs dans `consumption/features/aquasave_embeddings`. Les listes sont dans `consumption/reco/aquasave_recommendations`, et le statut des produits dans `consumption/reco/aquasave_catalog`. Le compte `lake-features` suffit, sans droit nouveau.

**La route `GET /v1/recommendations`** est dans l'API Dashboard, en lecture seule. Son contrat est écrit avant le code, dans `data/api/openapi.yaml`.

- Elle lit la liste du produit, les variables du feature store au même instantané, et le statut du catalogue, pour écarter les produits inactifs au moment de servir.
- Un produit neuf ou inconnu reçoit les produits populaires, sans erreur.
- Elle est ouverte depuis le 16/12 : elle se lit sans jeton, comme le catalogue.
- Depuis le 16/12, les tables AquaSave existent : la route répond 200 sur les 24 fiches du catalogue. Sans produit consulté, ou pour un produit inconnu, elle répond encore 503 tant qu'aucune commande confirmée n'est en zone curated : il n'y a pas de produits populaires à proposer.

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
| Listes, variables et vecteurs AquaSave identiques à un recalcul indépendant depuis le fichier du catalogue | 96 lignes, 24 produits, 24 vecteurs, 0 écart | `data/validation/reco-aquasave` |
| Voisins de la même catégorie, que le modèle ne reçoit pas | 35,4 %, contre 13,0 % au hasard | `data/validation/reco-aquasave` |
| Contre-épreuve : fiches mélangées entre les produits, 200 mélanges | 13,1 % en moyenne, 26,0 % au plus ; les 96 lignes diffèrent | `data/validation/reco-aquasave` |
| Choix du modèle d'embedding, même mesure | 35,4 % pour 0,2 Go ; 36,5 % pour 1 Go ; 38,5 % pour 2,2 Go | `data/validation/reco-aquasave/models.py` |
| Route sur AquaSave : les 24 listes servies sont celles du recalcul | p50 15,8 ms, p95 19,7 ms sur 120 appels | `data/validation/reco-aquasave` |
| Job AquaSave | 24 s ; 10 tests, 13 mutations détectées | `data/tests/test_reco_aquasave.py` |

La contre-épreuve d'E2 est l'argument principal du point-in-time. Avec un seul mois de fuite, on présenterait un modèle quatre à cinq fois meilleur qu'il n'est.

## Conséquences

Ce que l'on gagne :

- des recommandations explicables : chaque produit vient avec sa raison (`co_achat` ou `similaire`, `categorie`, `populaire`), affichable et testable ;
- sur AquaSave, des recommandations dès le premier jour, sans attendre un historique de ventes ;
- un modèle choisi par une règle écrite d'avance, sur deux périodes, et non sur une impression ;
- un feature store sans nouvel outil, gouverné comme le reste du lake, et relu par l'API en quelques dizaines de millisecondes ;
- un service qui répond toujours, même pour un produit neuf ou un visiteur sans historique.

Ce que l'on accepte, à dire à l'oral :

- les taux de réussite ne valent que pour Olist. AquaSave n'a pas d'historique, et son catalogue de 24 produits ne se compare pas aux 32 951 d'Olist ;
- sur AquaSave, tant qu'une commande ne compte qu'un produit, il n'y aura pas de co-achat : la similarité des fiches le remplace. Rien ne permet de l'évaluer hors ligne, faute d'historique. Sa seule mesure est la part des voisins de même catégorie, 35 % contre 13 % au hasard : un indice de cohérence, pas un taux de réussite ;
- deux voisins sur trois sont d'une autre catégorie. Certains rapprochements sont utiles : le mousseur 6 L/min, la douchette économique et le limiteur de débit pour douche limitent tous le débit. D'autres sont faibles : le bouton de pause pour douche a pour voisin un détecteur de fuite, à 0,55 de similarité. Il n'y a pas de seuil minimal ;
- les 4 voisins ne dépendent pas des ventes, mais la catégorie et la popularité ne proposent que des produits vendus. Sans commande confirmée dans le lake, une liste s'arrête à 4 produits, et la liste sans produit consulté est vide : la route répond 503 ;
- le modèle retenu est le plus petit des trois essayés. Le plus gros gagne 3 points (38,5 % contre 35,4 %) pour dix fois sa taille : l'image passe déjà de 3,0 à 3,8 Go ;
- le recalcul de la preuve utilise le même modèle que le job : il contrôle les règles, pas le modèle ;
- seule `fastembed` est épinglée dans l'image ; ses dépendances (`onnxruntime`, `numpy`) ne le sont pas ;
- l'instantané AquaSave est daté du lendemain du calcul, pour compter toutes les ventes connues en gardant la règle « strictement avant » ;
- l'évaluation mesure un indice, un autre produit de la même commande, et non un clic ni une vente provoquée. Il n'y a ni test A/B ni mesure en ligne ;
- 42 à 45 % des cas sont inatteignables : les autres produits de la commande n'avaient jamais été vendus. Sur les cas atteignables, la cascade réussit 18,6 % à la première coupure ;
- la fenêtre de 365 jours ne gagne que de quelques cas (27 contre 18 et 15) : elle est retenue par la règle, pas parce qu'elle est nettement meilleure ;
- la cascade ne propose que 2 à 3 % des produits connus : surtout des produits qui se vendent déjà ;
- pas de recommandation par client : elle ne concernerait qu'environ 2 % des clients, et demanderait que l'API lise un historique par client, donc une donnée personnelle, même pseudonymisée ;
- un instantané par mois, recalculé en entier à chaque lancement, et pas de base en ligne. À plus grande échelle, il faudrait n'ajouter que le dernier instantané et servir les variables depuis une base clé-valeur ;
- un produit désactivé est retiré de la liste sans être remplacé, donc la liste peut compter moins de produits que demandé. Le statut est celui de la dernière copie du catalogue dans le lake ;
- le catalogue du lake est lu dans le service Catalogue (requête GraphQL publique) à chaque passe du conteneur `batch`, toutes les 15 minutes, puis contrôlé en staging. Un produit créé, archivé ou supprimé dans l'onglet Catalogue n'arrive donc dans les listes qu'à la passe suivante. Au premier démarrage, tant que le catalogue est vide, le fichier de départ (`data/seed/aquasave_catalog.json`) le remplace ;
- les listes se recalculent seules, sans commande à lancer : le conteneur `batch` enchaîne catalogue, zone curated, recommandations et catalogue de données.

## Compromis CAP et BASE

Les recommandations sont cohérentes à terme (BASE). Elles décrivent les ventes jusqu'au dernier instantané, et le statut des produits tel qu'il était lors de la dernière copie du catalogue. La route ne cache pas ce retard : elle renvoie l'instantané `as_of`, la version Delta lue et l'âge de la table. Il n'y a pas de transaction entre le catalogue et les listes. Un produit désactivé entre deux calculs est écarté au moment de servir, mais un produit nouveau n'apparaît qu'au calcul suivant. Pour une recommandation, ce compromis est acceptable : une liste un peu ancienne ne fait perdre ni argent ni stock, alors qu'un service qui refuserait de répondre laisserait une fiche vide.

À l'intérieur du lake, chaque table n'a qu'un écrivain, et chaque écriture est atomique : l'API lit une version entière de la liste, jamais un calcul à moitié écrit.

## Évolutions possibles

- Une recommandation par client, si le nombre de clients qui reviennent le justifie, avec une table d'historique pseudonymisée et ses droits.
- Les mêmes vecteurs pour la recherche en langage naturel de l'assistant d'achat, aujourd'hui par mots-clés.
- Le co-achat en première étape sur AquaSave, si Commandes accepte un jour des paniers de plusieurs produits.
- Un seuil minimal de similarité, à régler quand il y aura des clics à mesurer.
- Un seuil minimal de commandes communes pour garder un co-achat, à évaluer avec la même règle.
- Une mesure en ligne : taux de clic sur le bloc de recommandations, puis un test A/B face à la popularité.
