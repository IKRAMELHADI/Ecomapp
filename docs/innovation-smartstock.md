# SmartStock | Allocation explicable d'une commande

Sur le socle BC1 `1dd0de0`, SmartStock choisit un entrepôt capable de fournir la ligne entière. Dans la [démonstration](demo-smartstock.md), pour 12 mousseurs, Nantes dispose de 61 unités et Lyon Est de 59. Le score de Lyon atteint 81,25 sur 100, contre environ 76,8 pour Nantes. Lyon conserve 47 unités après réservation. Le score aide à arbitrer entre plusieurs sites éligibles. Il ne prédit ni le délai ni le coût de livraison.

![Pilotage SmartStock](assets/smartstock/pilotage.png)

[Mesures comparatives](benchmark-smartstock.md) · [Validation Chrome et Outbox](../docs/preuves/validation/smartstock_ui.json) · [Fichiers à publier](publication-smartstock.txt)

## Décision reproductible

Le [moteur Java](../services/stock-service/src/main/java/fr/aquasave/inventory/allocation/AllocationEngine.java) reçoit demande, stratégie, candidats et pondérations. Sans état persistant ni Spring, il peut être appelé avec de nouveaux instantanés par un futur simulateur. Seuls les services métier chargent les stocks ou les modifient. Les [lots 1](smartstock-lot1.md) et [2](smartstock-lot2.md) documentent les étapes antérieures. L'extension Orders envisagée au lot 2 est désormais implémentée localement.

Pour une quantité q, P désigne le physique du produit sur le site, A le disponible après déduction des réservations et R = A − q. Si A < q, le site est exclu avec motif épuisé ou insuffisant. Les maxima sont pris parmi les sites éligibles. Les six composantes sont bornées entre 0 et 1. Un maximum nul donne une contribution nulle.

| Critère | Poids | Valeur avant pondération |
|---|---:|---|
| Disponibilité | 30 % | A / max A |
| Capacité libre | 15 % | Capacité restante tous produits / capacité totale |
| Part non réservée | 15 % | A / P |
| Reste projeté | 15 % | R / max R |
| Équilibre | 10 % | 1 − valeur absolue de (A / somme des disponibles − 1 / nombre de sites avec disponible positif) |
| Résilience | 15 % | (R − 0,2 P) / max(1, 0,8 P) |

SMARTSTOCK maximise la somme pondérée. À égalité, MAX_AVAILABLE départage par disponible décroissant, capacité libre absolue décroissante, puis identifiant croissant. MAX_AVAILABLE utilise directement cet ordre. FIRST_FIT prend le premier identifiant éligible. Les composantes affichées pour les deux références expliquent leur profil, sans déterminer leur rang.

Par défaut, le risque projeté est critique si R/P ≤ 20 %, élevé jusqu'à 40 %, modéré jusqu'à 50 %, faible au-delà. Les coefficients, le seuil et la stratégie par défaut sont configurés sous `inventory.smartstock`. L'indicateur de surveillance de l'écran compte les produits distincts ayant au moins un site à 20 % ou moins au chargement. La comparaison transmet le seuil actif à l’écran. Le niveau décrit la marge restante, sans modèle prédictif ni apprentissage automatique.

### Comparaison et arrondis

`POST /v1/inventory/allocation/compare` reçoit product_id et quantity. AllocationService.compare réalise une seule requête SQL de candidats en lecture seule et passe la même liste aux trois stratégies. La réponse contient decisions, weights et threshold. Les cartes de synthèse proviennent d'une lecture distincte à l'ouverture du tableau. Actualiser après une commande.

Pour Lyon, le score brut mesuré est 81,24862957732972. L'ancien affichage arrondissait le total au dixième et chaque ligne au centième indépendamment. Le total est désormais arrondi au centième, puis les centièmes résiduels sont distribués aux plus grands restes fractionnaires. Les contributions affichées donnent 29,02 + 5,96 + 13,61 + 14,39 + 8,46 + 9,81 = **81,25**. Le calcul et le classement Java restent inchangés. [Détail](assets/smartstock/criteres.png)

### Réutilisation du calcul

```java
var engine = new AllocationEngine();
var input = List.of(new AllocationCandidate(1, "Site", 100, 80, 40, 5));
var request = new AllocationRequest(101, 12);
for (var type : AllocationStrategyType.values()) {
    AllocationDecision result = engine.allocate(request, type, input, ScoringWeights.defaults(), 0.20);
}
```

Le paquet `fr.aquasave.inventory.allocation` dépend du JDK seul. L'entrée d'un candidat fournit identifiant, nom, capacité, physique tous produits, physique du produit et réservé. Le résultat contient le site éventuel et les évaluations immuables. L'appelant fournit l'état suivant. Le test strategiesReplayWithoutChangingTheSuppliedState rejoue deux demandes pour chaque stratégie et vérifie l'égalité des sorties ainsi que l'intégrité de la liste d'entrée.

## Contrats et cohérence

1. [Inventory](../contracts/openapi/inventory.yaml) accepte une simulation via `POST /v1/inventory/allocation/recommend` avec `{"product_id":101,"quantity":12,"strategy":"SMARTSTOCK"}`. Réponse avec classement, composantes, exclusions et risque. Sans candidat, la recommandation est nulle. Aucune écriture ni garantie de disponibilité.
2. [Orders](../contracts/openapi/orders.yaml) vérifie le prix auprès de Catalog. Sur `POST /v1/orders`, omettre `warehouse_id` ou fournir null déclenche l'allocation automatique. Un identifiant explicite conserve le routage existant. Le navigateur ne décide jamais de la stratégie exécutée lors d'un achat.
3. Dans `POST /v1/reservations`, Inventory verrouille les lignes du produit par identifiant de site croissant avec `FOR NO KEY UPDATE`, relit la clé après l'attente, recalcule et réserve sous condition de disponible. La transaction regroupe réservation, variation de stock et événement Outbox. Un échec annule aussi l'insertion de clé. Le verrouillage peut limiter le débit sur un produit populaire.
4. Un rejeu identique restitue la décision enregistrée. Changer les données ou passer du mode automatique au mode explicite avec la même clé provoque un conflit. Orders enregistre le site choisi et la stratégie dans la requête persistée avec l'avancement de la Saga. Le paiement réussi mène à la confirmation, le refus à la libération. Les transactions sont locales à chaque service.
5. Pour une commande automatique, `order_created.items[].warehouse_id` est nul avant réservation. `order_confirmed` contient alors `allocated_warehouse_id` et `allocation_strategy`. Vérifier l'acceptation de ces champs par les consommateurs Data avant déploiement commun. Voir la [recette Data isolée](demo-smartstock.md#recette-data).

### Autorisations Inventory

Le filtre BC1 utilise le tableau JWT `roles`. La recommandation et la comparaison sont des lectures malgré le POST. Son annotation contractuelle est `inventory:read`. Le serveur applique la matrice des rôles et sujets.

| Identité | Accès |
|---|---|
| admin | Ensemble des opérations Inventory |
| logistics | Consultation, recommandation et opérations métier de stock et réservation |
| analyst | Lecture des stocks, entrepôts et recommandation |
| service_account, sub orders | Réserver, confirmer, libérer, restaurer. Lire GET /v1/inventory pour la disponibilité commerciale. Le choix automatique a lieu dans la réservation |
| service_account, sub dashboard | GET /v1/inventory uniquement |
| customer | Aucun accès interne, même combiné à un autre rôle |

## Migration et validations

Appliquer [15_smartstock.sql](../database/postgres/15_smartstock.sql) après les migrations BC1 et avant la nouvelle version Inventory, puis déployer Orders. La colonne nullable conserve les réservations historiques et explicites sans attribution artificielle. Les scripts d'initialisation incluent la migration. Pour une base **isolée** déjà initialisée, avec un service libpq de test configuré, utiliser `psql "service=aquasave_test" -v ON_ERROR_STOP=1 -f database/postgres/15_smartstock.sql`. Les essais ont utilisé des instances temporaires neuves.

| Suite | Résultat observé |
|---|---|
| Inventory, Maven et Testcontainers | 149 tests, aucun échec, aucune erreur, aucun ignoré |
| Orders, pytest | 49 réussis, dont interruption de Payments et reprise automatique par rejeu |
| Payments, pytest | 64 réussis |
| Contrats | 12 réussis, trois exports OpenAPI conformes avec --check |
| Tests racine | 18 réussis |
| Navigateur | Chrome 158.0.8127.108, parcours et contrôles SQL réussis |

Pour 36 demandes concurrentes de clés différentes et 28 unités libres, 28 créations et 8 conflits, aucun dépassement. Pour dix appels sur les huit dernières unités avec la même clé, une création, neuf rejeux identiques et un seul événement stock_reserved. Les [commandes de reproduction](demo-smartstock.md) incluent les vérifications frontend et les limites de l'intégration collective.
