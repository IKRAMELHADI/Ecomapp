# SmartStock | Évaluation expérimentale

**À 100 000 demandes, SmartStock et Max Available rendent un service presque identique.** Sur les 60 paires scénario × graine, SmartStock satisfait davantage de commandes dans 4 cas, autant dans 49 et moins dans 7. Le choix dépend aussi de la dispersion restante, du risque et de la capacité à expliquer la décision.

[CSV des 540 exécutions](../docs/preuves/validation/smartstock_benchmark.csv) · [JSON avec moyennes et mesures individuelles](../docs/preuves/validation/smartstock_benchmark.json) · [Programme Java](../scripts/smartstock/SmartStockBenchmark.java)

## Résultats à 100 000 demandes

Moyennes sur dix graines. Dans chaque triplet, lire **First Fit / Max Available / SmartStock**. Une rupture concerne un couple produit-site. Une commande entièrement servie peut donc provoquer une rupture.

| Scénario | Satisfaction (%) | Ruptures | Franchissements critiques |
|---|---|---|---|
| Uniforme | 100 / 100 / 100 | 73,4 / 0 / 0 | 78,9 / 79,6 / 79,3 |
| Concentrée | 30,2386 / 30,2451 / 30,2451 | 11,3 / 10 / 10 | 21,4 / 10 / 10 |
| Déséquilibre | 100 / 100 / 100 | 80 / 0 / 0 | 83,2 / 45,3 / 43,8 |
| Pénurie | 72,865 / 72,9346 / 72,9346 | 100 / 100 / 100 | 100 / 100 / 100 |
| Seuil critique | 26,3408 / 26,4104 / 26,4103 | 100 / 100 / 100 | 49,7 / 49,7 / 49,7 |
| Montée en charge | 99,2591 / 99,0835 / 99,0820 | 6 423,4 / 476,4 / 477,8 | 7 573,5 / 5 756,7 / 5 761,2 |

**Aucune survente observée sur 19 980 000 décisions.** La simulation séquentielle vérifie la faisabilité. La concurrence est testée séparément sous PostgreSQL.

![Franchissements critiques](assets/smartstock/critical_crossings.svg)

En déséquilibre, SmartStock franchit en moyenne 1,5 seuil de moins que Max Available, mais laisse des stocks plus dispersés (CV 0,264 contre 0,035). En montée en charge, First Fit sert 0,1771 point de plus que SmartStock tout en vidant bien plus de couples produit-site. Un stock résiduel réparti en petits fragments peut empêcher de servir une demande depuis un seul site. En pénurie, les trois politiques finissent à zéro partout. L'algorithme ne remplace pas le réapprovisionnement.

[Graphique de satisfaction](assets/smartstock/success_pct.svg) · [Dispersion finale](assets/smartstock/cv.svg) · [Latence p95](assets/smartstock/p95_ns.svg)

## Comparaisons appariées

Pour chaque taille, différence de taux de satisfaction SmartStock moins référence, moyenne non pondérée sur les 60 paires. Les triplets comptent les gains, égalités et pertes en nombre de commandes acceptées.

| Demandes | Face à Max Available | Écart en points | Face à First Fit | Écart en points |
|---|---|---|---|---|
| 1 000 | 8 / 41 / 11 | −0,01667 | 35 / 5 / 20 | +1,09000 |
| 10 000 | 9 / 48 / 3 | +0,00217 | 36 / 14 / 10 | +0,22067 |
| 100 000 | 4 / 49 / 7 | −0,00027 | 30 / 20 / 10 | −0,00525 |

Ces comparaisons sont descriptives. Dix graines par scénario ne permettent pas de conclure à une supériorité générale. Le champ `sd_pct` donne l'écart type échantillonnal par groupe. Les décisions d'une même série dépendent du stock consommé précédemment.

## Protocole fixé avant la mesure

Données entièrement synthétiques, sans historique Olist. Le lanceur compile directement les classes de production du paquet `allocation`. [Poids et contraintes du moteur](innovation-smartstock.md) conservés, seuil 20 %. Chaque exécution recrée toute la séquence avec SplittableRandom, graine `2026121600 + seed + 100 × scénario + 1000 × n`, seed de 0 à 9, scénarios de 0 à 5 dans l'ordre du tableau. Les stratégies d'une paire reçoivent les mêmes états initiaux et demandes puis font évoluer leurs propres réservations. Leur ordre tourne selon `(seed + scénario + k) % 3`.

Cinq sites, 20 produits, quantité entière uniforme de 1 à 6. Stock physique par couple égal à l'arrondi de `46 × n/1000 × facteur × U[0,8 ; 1,2[`. Facteur 1 par défaut. Réservé initial arrondi par défaut à l'entier inférieur après multiplication par un tirage uniforme entre 0 et 15 %. Capacité commune de 125 % du total physique du site le plus chargé, tronquée. Chaque demande acceptée augmente le réservé, sans expédition ni réapprovisionnement.

- Uniforme répartit les demandes sur tous les produits.
- Concentrée tire 80 % des demandes sur deux produits et le reste sur l'ensemble, soit 82 % en espérance sur ces deux produits.
- Déséquilibre applique les facteurs 0,2 / 0,3 / 0,6 / 1,3 / 2,6 par site.
- Pénurie réduit le facteur à 0,60 dès le départ puis épuise progressivement le disponible.
- Seuil critique initialise les réservations entre 70 et 90 %.
- Montée en charge fixe la base à 46 et porte le catalogue à n/50 produits, soit jusqu'à 2 000. Le nombre de sites par décision reste constant.

## Mesure et reproduction

Depuis la racine, avec JDK 21 et Python 3 dans le PATH, sous PowerShell. La première commande recalcule les figures et le JSON à partir du CSV. La seconde remplace les artefacts par une nouvelle expérience.

```powershell
python scripts/smartstock/report.py
.\scripts\smartstock\benchmark.ps1
```

Intel Core i7-13620H, JDK 21.0.10, tas de 512 Mio, un thread et une JVM. Préchauffage de trois séries de 10 000 par stratégie hors mesures. Le rapport contrôle les appariements, les effectifs et l'ordre des quantiles. Le SHA-256 du JSON porte sur les octets du CSV, fins de ligne comprises.

- Satisfaction et refus comptent des demandes entières divisées par n. Une tentative de solde négatif incrémente `oversold` et est refusée. Une rupture est un passage à zéro. Un franchissement passe de plus de 20 % à 20 % ou moins du physique.
- Le CV final est l'écart type population des disponibles entre sites divisé par leur moyenne, puis moyenné entre produits. Un produit épuisé partout compte pour zéro, ce qui peut masquer la pénurie.
- Les quantiles de rang supérieur sont calculés par série sur les durées de l'appel Java avec System.nanoTime, puis moyennés. Les trois stratégies construisent aussi les explications. Le débit inclut la construction des candidats et la mise à jour, les demandes étant prégénérées. À 100 000 demandes, p95 moyen SmartStock de 1 020 à 1 160 ns et débit de 971 586 à 1 223 434 décisions/s selon le scénario. En uniforme, p50/p95/p99 valent 900/1 050/1 540 ns.
- Chronométrage sensible au JIT, au ramasse-miettes et à la charge de la machine. Ces chiffres excluent réseau, SQL, verrous, Saga et navigateur. Aucune conclusion sur la capacité HTTP ou les délais de livraison.

## Contrôle de la restitution

Le moteur, les pondérations et le protocole restent ceux de la mesure initiale. La recette finale réutilise les 540 lignes. La façade lit runs pour les effectifs et les surventes, et summary pour le tableau filtré. [Capture Chrome de l'onglet](assets/smartstock/mesures.png). Les chiffres d'en-tête portent sur toute l'expérience, quelle que soit la taille sélectionnée.
