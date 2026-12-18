# Preuve de la zone curated des événements Kafka

Exécution UTC : 20261216T181321Z. Statut : **OK**.

Scénario : 2000 commandes à 40/s avec leurs paiements, 5 % de doublons, 5 % de confirmations republiées, 2 % de messages cassés (quarantaine de staging) et 5 % de commandes incohérentes (quarantaine curated) ; 400 opérations de stock et 300 mises à jour d'entrepôts ; 3 états d'entrepôt dont 2 au-delà de la capacité, 2 mouvements sans entrepôt et 5 clics ; 2 commandes confirmées faites à la main, l'une sur deux catégories, l'autre avec un produit absent du catalogue. Le catalogue est déposé en zone raw puis contrôlé en staging. La chaîne raw, staging et KPI temps réel tourne sur des tables propres au run ; une fois à jour, curate-events est lancé deux fois sur le staging du run.

Référence indépendante : relecture de Kafka sur la plage exacte, règle de staging, doublons retirés, puis règles métier réécrites en Python, table par table. Pour les ventes par catégorie, la catégorie de chaque ligne est relue dans le fichier du catalogue, sans passer par le lake.

| Vérification | Statut |
|---|---|
| messages relus dans Kafka = messages attendus | OK |
| chaîne raw, staging et KPI à jour avant le lancement du job | OK |
| job curate-events terminé sans écart (code 0, tous ses contrôles OK, dont le bilan lus = retenus + quarantaine) | OK |
| orders = référence Kafka : 0 ligne absente, 0 en trop, 0 différente | OK |
| order_items = référence Kafka : 0 ligne absente, 0 en trop, 0 différente | OK |
| payments = référence Kafka : 0 ligne absente, 0 en trop, 0 différente | OK |
| stock_movements = référence Kafka : 0 ligne absente, 0 en trop, 0 différente | OK |
| warehouse_states = référence Kafka : 0 ligne absente, 0 en trop, 0 différente | OK |
| quarantine = référence Kafka : 0 ligne absente, 0 en trop, 0 différente | OK |
| sales_daily = référence Kafka : 0 ligne absente, 0 en trop, 0 différente | OK |
| products = fichier du catalogue : 0 ligne absente, 0 en trop, 0 différente | OK |
| sales_daily_category = référence Kafka et fichier du catalogue : 0 ligne absente, 0 en trop, 0 différente | OK |
| motifs de quarantaine = référence, une ligne par événement écarté | OK |
| chaque incohérence envoyée retrouvée en quarantaine avec son motif | OK |
| 4 commandes connues retrouvées comme attendu | OK |
| KPI temps réel = référence Kafka, jour par jour | OK |
| KPI temps réel = ventes curated + confirmations écartées en quarantaine, jour par jour | OK |
| par jour, somme des catégories de sales_daily_category = chiffre d'affaires de sales_daily | OK |
| 2 commandes connues du KPI par catégorie : deux catégories, et produit hors catalogue rangé en unknown | OK |
| job : 1 ligne sans produit au catalogue, celle de la commande faite à la main, et aucune à un autre prix | OK |
| second lancement identique au premier, tables réécrites (version + 1) | OK |
| contre-épreuve : référence qui compte deux fois les confirmations republiées différente de sales_daily | OK |
| contre-épreuve : référence sans la règle des lignes différente de orders | OK |
| contre-épreuve : référence qui compte aussi les commandes refusées différente de sales_daily_category | OK |

## Tables comparées à la référence

| Table | Attendues | Trouvées | Absentes | En trop | Différentes | Fichiers | Taille moyenne |
|---|---|---|---|---|---|---|---|
| orders | 1941 | 1941 | 0 | 0 | 0 | 1 | 66.4 Ko |
| order_items | 3869 | 3869 | 0 | 0 | 0 | 1 | 46.1 Ko |
| payments | 1924 | 1924 | 0 | 0 | 0 | 1 | 44.7 Ko |
| stock_movements | 773 | 773 | 0 | 0 | 0 | 2 | 36.9 Ko |
| warehouse_states | 301 | 301 | 0 | 0 | 0 | 2 | 10.1 Ko |
| quarantine | 269 | 269 | 0 | 0 | 0 | 4 | 9.1 Ko |
| sales_daily | 1 | 1 | 0 | 0 | 0 | 1 | 2.6 Ko |
| products | 24 | 24 | 0 | 0 | 0 | 1 | 8.0 Ko |
| sales_daily_category | 7 | 7 | 0 | 0 | 0 | 1 | 2.5 Ko |

## Quarantaine curated, par motif

| Motif | Événements |
|---|---|
| champ obligatoire absent : warehouse_id | 2 |
| commande en quarantaine | 61 |
| issue sans création | 14 |
| issues contradictoires | 84 |
| montant de l'issue différent de la création | 32 |
| montant du paiement différent de la commande | 15 |
| paiement sans commande | 23 |
| somme des lignes différente du total | 36 |
| stock au-delà de la capacité | 2 |

Incohérences envoyées par le producteur : {'issue_sans_creation': 14, 'issues_contradictoires': 27, 'montant_issue': 16, 'lignes_total': 18, 'montant_paiement': 15, 'paiement_sans_commande': 23}. Une commande écartée y figure avec tous ses événements ; ses paiements portent le motif « commande en quarantaine ».

## Commandes connues

| Cas | order_id | Statut | Total | Paiement | Événements | Conforme |
|---|---|---|---|---|---|---|
| confirmée | 1797444843684283 | confirmee | 5750 | succeeded | 2 | oui |
| refusée | 1797444843684289 | paiement_refuse | 34920 | failed | 2 | oui |
| confirmation republiée | 1797444843684316 | confirmee | 4980 | succeeded | 3 | oui |
| issues contradictoires | 1797444843684291 | absente de orders | None | None | 3 | oui |

## Ventes par jour et KPI temps réel

| Jour | KPI temps réel | Ventes curated | Confirmations écartées | KPI = ventes + écartées |
|---|---|---|---|---|
| 2026-12-16 | 1860 cmd, 13430640 c | 1789 cmd, 12909490 c | 71 cmd, 521150 c | oui |

## Ventes par jour et catégorie

Commandes croisées avec le catalogue par product_id : 24 produits, 1 ligne sans produit au catalogue, 0 à un autre prix. Une commande sur deux catégories compte dans chacune : les commandes ne s'additionnent pas.

| Jour | Catégorie | Commandes | Unités | Chiffre d'affaires (centimes) |
|---|---|---|---|---|
| 2026-12-16 | jardin | 551 | 1182 | 3031680 |
| 2026-12-16 | suivi_fuites | 494 | 1039 | 2550110 |
| 2026-12-16 | recuperation_eau | 480 | 969 | 2539610 |
| 2026-12-16 | mesure | 554 | 1193 | 1966070 |
| 2026-12-16 | douche | 579 | 1240 | 1721400 |
| 2026-12-16 | robinetterie | 535 | 1178 | 1099620 |
| 2026-12-16 | unknown | 1 | 2 | 1000 |
| 2026-12-16 | **total** | | | 12909490 (sales_daily : 12909490) |

| Cas | order_id | Statut | Catégories de ses lignes | Total | Conforme |
|---|---|---|---|---|---|
| commande sur deux catégories | 17974449317601 | confirmee | robinetterie, douche | 4070 | oui |
| produit hors catalogue | 17974449317602 | confirmee | unknown | 1000 | oui |

## Mesures

Job : 34.7 s pour 7227 événements de staging, soit 208 événements/s (40.6 s avec le démarrage du conteneur ; second lancement 46.2 s).
