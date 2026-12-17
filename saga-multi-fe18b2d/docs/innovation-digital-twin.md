# AquaSave Digital Twin | Décider sur un scénario vérifié

[Démo et intégration](demo-digital-twin.md) · [Validation](validation-digital-twin.md) · [API OpenAPI 3.1](../scripts/digital_twin/openapi.json) · [Schéma Advisor](../scripts/digital_twin/advice.json)

![Flux simulés à J3](assets/digital-twin/reseau.png)

L'utilisateur définit une hypothèse et un budget en unités. L'Advisor propose des changements autorisés. Java calcule leurs effets. L'utilisateur peut revoir une correction dans le simulateur. Aucune action du jumeau ne passe de commande ni ne met à jour Inventory.

## Séparation des responsabilités

- [API](../scripts/digital_twin/api.py) propose GET /api/twin/snapshot?source=inventory ou synthetic. Inventory utilise uniquement GET /v1/warehouses, GET /v1/inventory et le POST de comparaison en lecture pour obtenir les six poids et le seuil. Ces appels distincts ne garantissent pas une transaction commune. Une capture inclut horodatage UTC, provenance, quantités et occupation totale. Le jeu synthétique indépendant utilise des formules fixes et les poids SmartStock par défaut. Les deux sources de la démo sont synthétiques, même lorsque la lecture passe effectivement par Inventory.
- Une capture en mémoire est liée au sujet JWT ou à la session de démonstration, pendant quinze minutes, dans un cache de 32 captures par processus. Une capture expirée ou évincée demande une actualisation. Les paramètres du navigateur ne permettent pas de substituer des stocks. POST /api/twin/simulate retourne une chronologie. POST /api/twin/compare ajoute la référence et les trois stratégies. POST /api/twin/advisor retourne les propositions validées avec leur chronologie et les écarts. Les résultats restent dans la réponse et dans la page.
- [Adaptateur](../scripts/digital_twin/simulation.py) valide les paramètres, prépare la demande et lance le processus Java, puis contrôle les bilans et agrège les résultats. [Twin.java](../scripts/digital_twin/Twin.java) reçoit un protocole interne numérique sur entrée standard, avec identifiants de stratégie fermés. Il dépend uniquement du JDK 21 et du paquet allocation au commit 9b93c66. Chaque exécution recrée ses cellules à partir de la capture. Aucun client SQL, Kafka ou HTTP dans le moteur. Les trois stratégies passent directement par AllocationEngine.allocate.
- Les limites sont de 1 à 30 jours, 8 produits dans la capture, 12 sites, 200 demandes de référence par jour, variation de −100 à +400 %, au plus 6 000 demandes par série, 30 livraisons programmées et deux calculs simultanés par processus. La JVM est limitée à 192 Mio de tas et 18 secondes par lot. La compilation initiale dispose de 40 secondes. Employer un seul processus pour ce déploiement local.

## Temps et hypothèses

À J0, le stock physique inclut les réservations. Le disponible libre vaut physique moins réservé. Pour les produits sans ligne sur un site, les deux quantités commencent à zéro. L'occupation comprend aussi les produits non sélectionnés.

1. Au début du jour, les sites concernés ferment sur l'intervalle [début, début + durée[ puis rouvrent automatiquement. Les unités restent présentes. Le disponible accessible exclut les sites fermés.
2. Les livraisons programmées arrivent dans l'ordre de la liste, avant les actions supplémentaires. Un site fermé refuse la livraison. Un site ouvert accepte au plus sa capacité restante. Le reliquat est compté comme non reçu, sans report.
3. Chaque demande représente une commande mono-ligne d'un seul produit, de 1 à 4 unités uniformément tirées. Toutes les unités doivent provenir d'un même site. Le nombre quotidien est la base multipliée par 1 + variation/100, arrondi à l'entier le plus proche, demi vers le haut. Les références sélectionnées sont équiprobables. Les quatre préréglages combinent une variation nulle ou +100 % et une fermeture désactivée ou de trois jours à partir de J3. Les paramètres restent modifiables.
4. Le générateur Python Random utilise graine × 100 + jour avec produits triés. Les séquences sont précalculées avant toute décision, indépendantes d'un jour à l'autre. Leur SHA-256 est joint aux résultats. Le scénario normal conserve stratégie choisie, graine, horizon, références et livraisons, sans hausse ni fermeture. En cas de pic, les demandes normales constituent le début de la séquence de chaque jour. Les stratégies perturbées reçoivent exactement les mêmes entrées. Les corrections gardent la demande et la panne, seules les actions autorisées varient.
5. Pour chaque ligne servie, la quantité est expédiée immédiatement, libérant de la capacité sans consommer les réservations initiales. Une ligne refusée ne prélève rien. Les invariants vérifiés après chaque journée sont physique final = initial + reçu − servi, physique ≥ réservé ≥ 0 et occupation comprise entre zéro et capacité.

## Lecture des indicateurs

Satisfaction = 100 × demandes servies / demandes. Sans demande, le taux est nul au sens JSON (null), les compteurs restent à zéro. Les unités non servies sont demandées moins servies. Chaque passage d'un solde libre positif à zéro compte une rupture produit-site. Une ligne déjà vide à J0 peut donc apparaître rouge sans nouvelle rupture. Une livraison peut rendre possible un nouveau passage. Le premier jour de rupture reste null en leur absence.

Le franchissement est le passage du libre de strictement au-dessus à au plus la fraction critique du physique capturé. Cette référence fixe permet de suivre l'épuisement pendant les expéditions. Le calcul SmartStock conserve sa propre référence au physique courant. Le réseau montre le produit le plus exposé parmi la sélection, la panne grise ayant priorité. Les flux sont des allocations calculées par jour, sans géographie ni distance.

Occupation = 100 × physique tous produits / capacité. Dispersion CV = écart type population du libre sélectionné entre sites / moyenne des sites, y compris les sites fermés. CV vaut null si tout est épuisé. Les quantités affichées et la satisfaction sont des conséquences de ces hypothèses. La demande synthétique ne constitue pas une prévision.

## AI Advisor

[Code et règles](../scripts/digital_twin/advisor.py). Le client compatible Chat Completions envoie uniquement un schéma fermé et un résumé numérique des paramètres, sites, produits, place disponible, évolution, ruptures et budget. Aucun nom de client ou site, identifiant de session, JWT ou ligne de commande. La clé fournisseur est limitée à l'en-tête d'authentification HTTP. Choisir un fournisseur autorisé à traiter ces agrégats. HTTPS obligatoire sauf boucle locale.

Le modèle sélectionne un diagnostic parmi PEAK, OUTAGE, SHORTAGE, FRAGMENTATION et STABLE. Chaque proposition désigne une stratégie et une justification codée BALANCE, AVAILABILITY, BUFFER ou DIVERT. Les explications françaises sont prédéfinies pour ces codes. Les seules actions supplémentaires sont des livraisons DELIVER avec site, product, day et units. Un changement de stratégie peut avoir une liste vide. Aucune instruction libre, requête SQL ou valeur de gain n'est acceptée.

Une à trois propositions, cinq livraisons au plus par proposition, au plus 1 000 unités supplémentaires selon le budget saisi pour chaque alternative. Les livraisons existantes restent communes. Les vérifications portent sur les types stricts, identifiants, dates, fermetures, budget, absence de doublons et capacité effective au moment des livraisons. Une réponse invalide est écartée en bloc. Sans fournisseur utilisable, le mode par règles essaie les deux autres stratégies et, si possible, une réserve à J1 selon la place et les soldes finaux. Il passe par le même contrôle.

Le classement utilise les demandes servies calculées par Java (même dénominateur), puis le moins de ruptures puis le moindre ajout prévu. La page affiche aussi le reçu net, car une livraison précoce peut réduire la place pour les suivantes. Le diagnostic reste une hypothèse. Les alternatives ne constituent pas une recherche exhaustive de l'optimum.
