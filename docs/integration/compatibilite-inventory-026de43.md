# Compatibilité Inventory au commit 026de43

Le lot ajoute le RBAC par méthode et par route. `order_operator` et
`analyst` peuvent lire. Le rôle historique `data_service` peut uniquement
lire `GET /v1/inventory`. Les anciens clients restent pris en charge.

Le filtre vérifie `AQUASAVE_JWT_SECRET`, HS256, `sub`, `iss`, `aud`,
`iat` et `exp`. Il accepte des noms de rôles historiques dans `role` ou
dans la liste `roles`. La limite de durée appliquée par ce filtre est de
900 secondes pour tous les rôles. Le refus d’un accès technique dépend
encore du nom historique. Un jeton avec seulement
`roles: ["service_account"]` ne permet pas encore à Inventory de
reconnaître les sujets `orders` et `dashboard`. Le jeton de la Gateway
pour `orders` contient encore le champ historique `role=orders_service`
pendant la transition. Le Dashboard garde le jeton de 60 secondes et son
identité dédiée. La Gateway maintient sa propre limite sur les opérations
de chaque sujet.

## Vérification après publication du JWT commun

Exécuter les probes depuis la racine sur une instance Inventory de recette,
avec `AQUASAVE_JWT_SECRET` chargé depuis l’environnement de cette instance.
La variable `AQUASAVE_TEST_INVENTORY_URL` doit pointer directement vers
Inventory sur le réseau ou le port jetable de la recette.

```bash
python -B -m unittest discover -s tests -p test_inventory_jwt_contract.py -v
```

Le test attend que le sujet `orders` soit reconnu même en l’absence du
champ historique `role`, que le vrai jeton Gateway de `dashboard` lise
le stock, que ses mutations reçoivent 403 et que les jetons invalides
reçoivent 401. Les probes de refus utilisent des corps volontairement
incomplets pour empêcher toute mutation si la protection régresse.
Rejouer les tests des services et vérifier aussi directement Payments et
Orders, notamment la propriété des commandes pour `customer`.

Après ce jalon, appliquer la [procédure Kafka et Spark](recette-kafka-spark.md)
sur un nouveau projet isolé. Vérifier le catalogue partagé, un paiement
accepté, un refus avec libération du stock et le rejeu de la même clé.
Effectuer le rapprochement entre Saga, Outbox, offsets Kafka, checkpoint
Spark, table Delta et KPI du Dashboard sur la date UTC de la confirmation.
Le nombre de commandes payées et le chiffre d’affaires doivent rester
identiques après rejeu. Vérifier que React sélectionne cette date UTC
pour lire la synthèse.

## Résultat observé sur 026de43

Les 112 tests Inventory publiés passent dans Testcontainers. Les probes
canoniques ont aussi été exécutés directement contre cette version, dans
une copie de test jetable. Inventory renvoie 401 aux deux sujets
`service_account` seuls pour la lecture. Il renvoie également 401 aux
deux mutations tentées avec le jeton Dashboard, alors que le contrat final
attend 403 une fois l’identité reconnue. Les contrôles analyste, client,
expiration et audience donnent les statuts attendus. Les 49 tests Orders
passent avec le JAR 026de43 reconstruit et le jeton historique de la Saga.

## Jeu de vérification pour la recette commune

Le catalogue partagé contient le produit actif `1022`, à 2 990 centimes
EUR, avec huit unités initiales. Dans un projet neuf, confirmer cette
lecture dans Catalog et Inventory avant les commandes. Utiliser un client
et l'entrepôt provisionnés dans cette recette. Lancer les trois appels
suivants sur la même journée UTC :

| Appel | Clé d’idempotence | Quantité | Résultat attendu |
|---|---|---:|---|
| Achat | `aquasave-recette-acceptee` | 1 | Paiement de 2 990 centimes accepté, commande confirmée |
| Refus | `aquasave-recette-refusee` | 7 | Paiement de 20 930 centimes refusé, réservation libérée |
| Rejeu de l’achat | `aquasave-recette-acceptee` | 1 | Même commande et même paiement, sans nouvel effet sur le stock |

Vérifier après les trois appels que le stock physique est de sept unités
avec zéro unité réservée. Au démarrage, relever les offsets et l’état du KPI.
Après chaque appel, rapprocher les identifiants Orders, Payments et
réservation avec l’Outbox, puis vérifier le nombre d’événements publiés,
leurs clés et leur corrélation. Conserver le même projet pendant le rejeu.
Vérifier que Spark a consommé le lot, que Delta contient la minute de
confirmation et que le Dashboard affiche un écart de **1 commande et
2 990 centimes EUR** sur la date UTC de la confirmation. Le refus et le
rejeu ne doivent modifier ni ce nombre ni ce montant.

Au dernier contrôle, Ameni était à `026de43`. La version Data `bc68d4a`
émet le jeton canonique Dashboard de 60 secondes, mais cette identité
n’est pas encore reconnue par Inventory. Le lot des producteurs Data
alignés sur le catalogue partagé, jusqu’à `75aa4e9`, a été intégré
indépendamment des commits JWT. Attendre la publication du filtre
interservices et de la propriété des commandes client avant la recette
commune.
