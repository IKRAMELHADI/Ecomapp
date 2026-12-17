# SmartStock - Lot 1 (moteur de sélection d'entrepôt)

## Périmètre et garanties

Ce lot ajoute un moteur de scoring Java pur dans le service Inventory, avec trois stratégies interchangeables : `FIRST_FIT`, `MAX_AVAILABLE` et `SMARTSTOCK`.

Aucune route HTTP existante, aucun contrat Kafka, aucune Saga et aucun comportement historique de réservation n'est modifié. Le lot n'ajoute pas encore de route publique : le moteur et le service de lecture sont prêts à être branchés dans un lot ultérieur. Aucune donnée géographique, aucun forecast de demande et aucune donnée de développement ne sont utilisés. Les seules données lues sont `inventory.warehouses` et `inventory.stock`.

## Implémentation

| Fichier | Rôle |
|---|---|
| `services/stock-service/src/main/java/fr/aquasave/inventory/allocation/AllocationEngine.java` | Registre des stratégies et point d'entrée `allocate(...)` |
| `.../allocation/AllocationStrategy.java` | Interface commune aux stratégies |
| `.../allocation/FirstFitStrategy.java` | Stratégie premier entrepôt éligible par identifiant croissant |
| `.../allocation/MaxAvailableStrategy.java` | Stratégie du plus grand disponible |
| `.../allocation/SmartStockStrategy.java` | Stratégie multi-critères pondérée |
| `.../allocation/AllocationRequest.java` | Demande `productId`, `quantity` |
| `.../allocation/AllocationCandidate.java` | Données d'un entrepôt candidat et calculs dérivés |
| `.../allocation/ScoringWeights.java` | Pondérations configurables normalisées |
| `.../allocation/CriterionScores.java` | Critères normalisés d'un candidat |
| `.../allocation/AllocationDecision.java` | Décision complète et explicable |
| `.../allocation/CandidateEvaluation.java` | Rang, score, critères ou raison d'exclusion |
| `.../allocation/AllocationExclusionReason.java` | `NO_AVAILABLE_STOCK`, `INSUFFICIENT_AVAILABLE` |
| `services/stock-service/src/main/java/fr/aquasave/inventory/service/AllocationService.java` | Adaptateur Spring en transaction en lecture seule |
| `services/stock-service/src/main/java/fr/aquasave/inventory/config/SmartStockConfiguration.java` | Beans moteur, pondérations et stratégie par défaut |
| `services/stock-service/src/main/java/fr/aquasave/inventory/repository/InventoryRepository.java` | Requête `allocationCandidates(productId)` |
| `services/stock-service/src/main/java/fr/aquasave/inventory/entity/AllocationWarehouseStock.java` | Projection JDBC des candidats |
| `services/stock-service/src/main/resources/application.properties` | Pondérations par défaut et stratégie par défaut |
| `services/stock-service/src/test/java/fr/aquasave/inventory/allocation/AllocationEngineTest.java` | 11 tests unitaires sans Spring ni PostgreSQL |
| `services/stock-service/src/test/java/fr/aquasave/inventory/InventoryIntegrationTest.java` | 3 tests d'intégration sur PostgreSQL temporaire |

## Candidats et éligibilité

Pour un produit `p` et une quantité demandée `q > 0`, chaque entrepôt `i` fournit :

- `quantity_i` : quantité physique du produit `p` dans l'entrepôt `i` (`0` si aucune ligne de stock) ;
- `reserved_i` : quantité réservée du produit `p` dans l'entrepôt `i` ;
- `available_i = quantity_i - reserved_i` ;
- `used_i = somme des quantités physiques de tous les produits de l'entrepôt i` ;
- `free_i = max(0, capacity_units_i - used_i)`.

Un candidat est éligible si et seulement si `available_i >= q`. Sinon il est exclu avec :

- `NO_AVAILABLE_STOCK` si `available_i <= 0` ;
- `INSUFFICIENT_AVAILABLE` si `0 < available_i < q`.

Les candidats éligibles sont classés, puis les candidats exclus sont ajoutés par `warehouse_id` croissant. Un candidat exclu n'a ni rang, ni critères, ni score.

## Formules SmartStock

Soit `E` l'ensemble des candidats éligibles et `M = max_{i in E}(available_i)`.

Pour chaque candidat éligible `i` :

```text
availability_i    = available_i / M                                  si M > 0, sinon 0
capacityHeadroom_i = clamp(free_i / capacity_units_i, 0, 1)
unreservedRatio_i  = clamp(available_i / quantity_i, 0, 1)          si quantity_i > 0, sinon 0
```

Les poids bruts non négatifs `(rawAvailability, rawCapacity, rawUnreserved)` sont normalisés :

```text
w_k = raw_k / (rawAvailability + rawCapacity + rawUnreserved)
score_i = w_availability * availability_i
        + w_capacity * capacityHeadroom_i
        + w_unreserved * unreservedRatio_i
```

Les trois critères et le score sont dans `[0, 1]`. Les pondérations par défaut sont :

```properties
inventory.smartstock.weights.availability=0.50
inventory.smartstock.weights.capacity-headroom=0.30
inventory.smartstock.weights.unreserved-ratio=0.20
inventory.smartstock.default-strategy=SMARTSTOCK
```

## Stratégies et départage déterministe

| Stratégie | Ordre de sélection des candidats éligibles |
|---|---|
| `FIRST_FIT` | `warehouse_id` croissant |
| `MAX_AVAILABLE` | `available` décroissant, puis `freeCapacityUnits` décroissant, puis `warehouse_id` croissant |
| `SMARTSTOCK` | `score` décroissant, puis `available` décroissant, puis `freeCapacityUnits` décroissant, puis `warehouse_id` croissant |

Le premier candidat éligible de l'ordre est sélectionné. Quel que soit l'ordre d'entrée des candidats, le résultat est identique à données égales. Les doublons de `warehouse_id` sont refusés.

Chaque évaluation expose : `rank`, `warehouseId`, `warehouseName`, `eligible`, `exclusionReason`, `availableQuantity`, `productQuantity`, `reservedQuantity`, `capacityUnits`, `freeCapacityUnits`, `criteria` et `score`. La décision expose aussi la stratégie, la demande, les pondérations normalisées, l'entrepôt sélectionné et son score.

## Exemple de décision SmartStock

Demande : `product_id = 101`, `quantity = 5`, pondérations par défaut `(0.50, 0.30, 0.20)`.

| Entrepôt | Capacité | Stock entrepôt | Quantité produit | Réservé | Disponible | Libre |
|---|---:|---:|---:|---:|---:|---:|
| 1 Paris | 100 | 90 | 10 | 2 | 8 | 10 |
| 2 Lyon | 200 | 50 | 20 | 5 | 15 | 150 |

Les deux candidats sont éligibles et `M = 15`.

| Entrepôt | `availability` | `capacityHeadroom` | `unreservedRatio` | Score | Rang |
|---|---:|---:|---:|---:|---:|
| 2 Lyon | `15/15 = 1.000000` | `150/200 = 0.750000` | `15/20 = 0.750000` | `0.500000 + 0.225000 + 0.150000 = 0.875000` | 1 |
| 1 Paris | `8/15 = 0.533333` | `10/100 = 0.100000` | `8/10 = 0.800000` | `0.266667 + 0.030000 + 0.160000 = 0.456667` | 2 |

Décision : entrepôt `2` (`Lyon`) sélectionné avec le score `0.875`. Aucun stock n'est modifié par cette lecture.

## Complexité

Soient `W` le nombre d'entrepôts, `S` le nombre de lignes de stock et `E` le nombre de candidats éligibles.

- Requête JDBC : `O(W + S)` pour la jointure et l'agrégat par entrepôt, mémoire `O(W)` pour le résultat (hors structures internes de PostgreSQL).
- Évaluation des candidats : `O(W)` opérations constantes.
- Tri : `O(E log E)` au pire pour les stratégies, `O(W log W)` au total avec les exclus triés par identifiant.
- Espace du moteur : `O(W)` pour les évaluations et la décision.
- Aucun accès réseau, aucune écriture et aucune dépendance à PostgreSQL dans `fr.aquasave.inventory.allocation`.

## Validation observée

Commande exécutée depuis `services/stock-service` avec `OUTBOX_ENABLED=false` :

```powershell
.\mvnw.cmd -B -ntp verify
```

Résultat du 16 décembre 2026 : **124 tests réussis, 0 échec, 0 erreur, 0 test ignoré** (`AllocationEngineTest` : 11 tests ; `InventoryIntegrationTest` : 113 tests), `BUILD SUCCESS`, JAR reconstruit. Les tests d'intégration utilisent uniquement PostgreSQL 16 temporaire Testcontainers et vérifient notamment que la sélection ne crée ni réservation, ni événement outbox, ni modification de stock.
