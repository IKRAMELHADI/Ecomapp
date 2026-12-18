# Taux de rupture et produits bientôt en rupture lus dans le service Stock

Lancée le 20261216T184033Z contre `http://127.0.0.1:8010/v1/dashboard/summary` et Inventory (`http://127.0.0.1:18081`). État : **OK**.

| Contrôle | État |
|---|---|
| à chaque étape, taux, produits et ruptures de l'API égaux au recalcul produit par produit | OK |
| à chaque étape, les ruptures de mes produits sont celles du scénario (réservé = indisponible, tous entrepôts) | OK |
| à chaque étape, low_stock (20 lignes au plus) et son total égaux au recalcul ligne par ligne, seuil 5 | OK |
| à chaque étape, mes lignes basses sont celles du scénario, ligne vide d'un entrepôt comprise | OK |
| taux et liste suivent chaque mouvement de stock dès l'appel suivant, source ok | OK |
| un autre jour : taux null, source autre_jour | OK |
| Stock arrêté : 200 en moins de 3 s, taux null, source indisponible, commandes servies | OK |

## Étapes (produits 4232166 à 4232170, numérotés 1 à 5)

| Étape | API : taux (ruptures / produits) | Recalcul | Mes produits en rupture (attendus) | Durée de l'appel |
|---|---|---|---|---|
| avant | None % (0 / 0) | None % (0 / 0) | [] ([]) | 53.8 ms |
| stock créé | 20.0 % (1 / 5) | 20.0 % (1 / 5) | [4] ([4]) | 30.4 ms |
| produit 2 réservé en entier, produit 3 vendu | 60.0 % (3 / 5) | 60.0 % (3 / 5) | [2, 3, 4] ([2, 3, 4]) | 47.1 ms |
| réservation du produit 2 libérée | 40.0 % (2 / 5) | 40.0 % (2 / 5) | [3, 4] ([3, 4]) | 38.3 ms |
| produit 4 réapprovisionné | 20.0 % (1 / 5) | 20.0 % (1 / 5) | [3] ([3]) | 31.8 ms |
| après redémarrage d'Inventory | 20.0 % (1 / 5) | 20.0 % (1 / 5) | [3] ([3]) | 30.7 ms |

## Produits bientôt en rupture (seuil 5, lignes produit/entrepôt)

| Étape | API : lignes basses | Recalcul | Liste identique | Mes lignes basses (attendues) |
|---|---|---|---|---|
| avant | 0 | 0 | oui | [] ([]) |
| stock créé | 4 | 4 | oui | [[1, 'b', 0], [4, 'a', 0], [3, 'a', 3], [2, 'a', 5]] ([[1, 'b', 0], [4, 'a', 0], [3, 'a', 3], [2, 'a', 5]]) |
| produit 2 réservé en entier, produit 3 vendu | 4 | 4 | oui | [[1, 'b', 0], [2, 'a', 0], [3, 'a', 0], [4, 'a', 0]] ([[1, 'b', 0], [2, 'a', 0], [3, 'a', 0], [4, 'a', 0]]) |
| réservation du produit 2 libérée | 4 | 4 | oui | [[1, 'b', 0], [3, 'a', 0], [4, 'a', 0], [2, 'a', 5]] ([[1, 'b', 0], [3, 'a', 0], [4, 'a', 0], [2, 'a', 5]]) |
| produit 4 réapprovisionné | 3 | 3 | oui | [[1, 'b', 0], [3, 'a', 0], [2, 'a', 5]] ([[1, 'b', 0], [3, 'a', 0], [2, 'a', 5]]) |
| après redémarrage d'Inventory | 3 | 3 | oui | [[1, 'b', 0], [3, 'a', 0], [2, 'a', 5]] ([[1, 'b', 0], [3, 'a', 0], [2, 'a', 5]]) |

Autre jour (2026-12-15) : taux None, source `autre_jour`.

Inventory arrêté : code 200 en 2015.9 ms, taux None, source `indisponible`, KPI des commandes toujours servi. Taux de nouveau servi 7.2 s après qu'Inventory a répondu.
