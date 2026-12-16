# Journal de bord – partie data

Je note ici ce que je fais à chaque séance : ce qui marche, ce qui coince, et les commits qui vont avec. Les décisions sont reprises plus proprement dans [suivi.md](suivi.md).

## Mercredi 16 décembre

### Les producteurs de test sur le catalogue AquaSave (`b8e17db`, `28ffbea`)

Depuis ce matin, les services d'Ameni publient les formats attendus, mais mes preuves tournaient encore sur dix produits à des prix que j'avais posés en attendant. J'ai aligné les producteurs, sans attendre la fusion : le jour où ses services entreront dans le compose, un écart de chiffres ne pourra plus venir de mon jeu de test.

Le catalogue d'abord. `data/seed/aquasave_catalog.json` est le fichier qu'Ameni charge dans Catalog et Inventory. Je l'ai copié depuis sa branche, à l'identique et au même chemin : git ne verra pas de conflit tant qu'elle n'y touche pas. `produce_orders.py` y lit ses prix, 24 produits actifs de 290 à 8 990 centimes, et il n'y a plus de prix écrit en dur. Les lignes de commande portent `warehouse_id`, un entrepôt par commande, et un refus porte `reason` à `payment_failed`, comme son service Orders.

Ce que je n'avais pas vu venir : à ces prix, presque plus rien ne dépasse 200 €. Le taux de refus passe de 52 % à 8,9 %, et la rafale de refus, deux fois le produit 1004, ne refusait plus rien : 13,80 €. Elle commande maintenant le produit le plus cher, autant de fois qu'il faut pour dépasser la limite. Trois tests de plus, 278 en tout.

Deux preuves supposaient l'ancien catalogue (`28ffbea`). `payment-alerts` montait le seuil du pic à 100 refus par minute, parce que la moitié du flux était refusée ; avec 9 %, sa phase de panne longue n'aurait plus eu aucun pic. Elle tourne maintenant au seuil par défaut du job, 20, ce qui est plus honnête : c'est le réglage réel qui est prouvé. `stock-alerts` écrivait « 20 lignes » en dur dans son rapport : le nombre est compté dans Kafka, 48.

Puis j'ai tout rejoué. Les preuves d'exactitude d'abord : `T09` (2 755 commandes confirmées et 19 846 140 centimes, comme dans Kafka), `raw-staging` et `curated-events`, toutes OK. Les chronométrées ensuite, en mode Performance sur secteur, à la suite : `stock-alerts`, `warehouse-fill`, `payment-alerts`, `cart-abandonment`, `alerts`, `streaming`, `lag` et `metriques`, toutes OK, puis `objectifs`, 9 sur 9. La preuve de réplication à trois brokers repasse aussi, 26 contrôles sur 26, avec les mêmes constats : KPI exact, figé 49,2 s à la perte du contrôleur. Les délais ne bougent pas : 3,5 s au p95 pour la rupture proche, 3,22 s pour la saturation, 0,43 s au p99 pour un refus de paiement, 3,23 s pour le KPI. C'était attendu, le catalogue ne change pas la charge. Ces runs valident au passage six des sept scripts dont j'avais changé le jeton ce matin sans les rejouer.

Ce qui reste vrai : ce sont mes producteurs, pas ses services. Je n'ai pas repris sa commande à un seul produit, parce que la règle des lignes et les co-achats ont besoin de paniers ; je ne produis pas le refus de stock ; la preuve `stock`, qui appelle le vrai Inventory, attend la fusion. À dire à Ameni : sans panier à plusieurs produits, les recommandations n'auront pas de co-achat sur AquaSave (décision 114).

### Le rôle `customer` côté API : le jeton et les recommandations

L'enseignant a ajouté un sixième rôle, `customer` : un client consulte le site et le catalogue sans se connecter, commande, et ne lit que ses commandes. Pour ma partie, cela touche l'API Dashboard à deux endroits.

Le jeton d'abord (`cc2129e`). L'API ne vérifiait ni l'émetteur ni l'audience, et refusait de ce fait tout jeton de la gateway d'Ikram : PyJWT rejette un jeton qui porte `aud` quand on ne lui dit pas laquelle attendre. Elle vérifie maintenant `iss` et `aud`, et les exige. Conséquence à connaître : un jeton signé à la main sans ces deux champs reçoit 401. Huit scripts de preuve en signaient un, à dix endroits ; je les ai mis à jour, et j'ai rejoué la preuve `dashboard-api` sur la vraie pile (`run-20261216T111837Z`, OK, p95 de 10,5 ms). Les sept autres ne sont pas rejoués.

Les recommandations ensuite (`82b4a0e`). `GET /v1/recommendations` se lit sans jeton, comme le catalogue : le bloc s'affiche sur une fiche produit, qu'un visiteur consulte sans compte. Un jeton envoyé doit quand même être valide, sinon 401. Le contrat le dit, avec une sécurité facultative et sans 403. Sur l'API du compose, la route répondait 401 sans jeton ; elle répond maintenant 503, parce que les tables AquaSave n'existent pas encore.

Les trois routes du tableau de bord restent fermées à `customer` : il y recevait déjà 403, faute d'être dans une liste, et trois tests le montrent maintenant, avec le refus journalisé et son `sub`. 121 tests pour l'API, contre 108.

Il reste deux points qui attendent Ikram : le nom de la clé, et le compte technique avec lequel mon API appellera Stock. Ses jetons ne passent toujours pas, parce qu'ils portent `role` au lieu de `roles` (décision 113).

### La première chaîne complète, jouée par Ameni

Ameni a poussé ce matin (`dbd3a3a`) deux choses que j'attendais depuis le 13/12 : ses événements au format proposé, et une recette de bout en bout sur mon compose.

Les formats d'abord, relus dans son code. Le disponible publié est celui de la ligne après l'opération, une vente part en `stock_confirmed`, le `PUT` publie `stock_adjusted`, et l'état d'entrepôt part par entrepôt, avec le total et la capacité, sous verrou. Son relais route `warehouse_stock_updated` vers `logistics.events` et ne marque plus publié un événement non envoyé. La corrélation d'une commande est enregistrée, donc elle ne change plus après une reprise. Commandes demande maintenant le prix au Catalogue, et ses lignes portent `warehouse_id`. Les décisions 99 et 101 sont donc appliquées de son côté.

La recette ensuite, d'après son document : je ne l'ai pas rejouée. Elle part de mon compose au commit `2b7beb9`, avec ses API, le catalogue et la gateway en processus locaux. Trois commandes par la gateway, dont un refus et une reprise après l'arrêt de Payments, donnent 21 messages Kafka, 21 lignes en raw et en staging, aucune en quarantaine, puis 2 commandes et 7 500 centimes dans `/v1/dashboard/summary`, et une alerte de rupture proche dans `/v1/dashboard/alerts`. C'est la première fois qu'une vraie commande traverse toute la chaîne, et c'était le principal risque que je voyais au projet.

Ce qu'elle n'a pas couvert, et qui me revient en partie : le taux de rupture, mon API ne joignant pas Inventory à son adresse Docker ; le jeton de bout en bout ; `/v1/dashboard/warehouses` ; les recommandations, en 503 faute de tables AquaSave. Elle relève aussi qu'il n'y a pas de rôle `customer`, que l'enseignant a ajouté, et que ses services ne vérifient aucun jeton.

De mon côté, il reste à rejouer mes preuves d'alertes sur ses événements, et à passer mes producteurs de test sur son catalogue, ses prix et son format. Le suivi et `ameni.md` sont à jour.

## Mardi 15 décembre

### Le réglage du délai Kafka, retiré le soir même

Le soir, en mode Performance et sur secteur, j'ai rejoué la preuve de réplication pour avoir les durées du dossier. Le passage avec le délai de 10 s n'a pas tenu (`run-20261215T161952Z`) : la requête Spark s'est arrêtée environ 10 s après l'arrêt du broker, sur `Timeout of 10000ms expired before the position for partition … could be determined`, et le KPI est resté à 1 722 messages lus sur 6 724. Le passage sans réglage, lui, était bon.

La cause : le réglage raccourcit le délai de tous les clients Kafka du job, pas seulement de celui qui lit les fins de partition. Le lecteur des données attend alors 10 s au plus qu'une partition retrouve un chef, et l'élection en prend 13 à 17 quand le contrôleur tombe. À midi, en eco-silent, le même réglage avait tenu : le lecteur ne s'était pas trouvé en attente au mauvais moment.

Deux erreurs de ma part. J'ai conclu sur un seul run, avec une simple réserve sur la marge, et j'ai mis ce résultat dans le suivi et l'ADR, déjà poussés. Et mon script de preuve a planté au lieu de rapporter l'échec : il ne prévoyait pas un job arrêté, et les mesures de ce run sont perdues.

Un job arrêté est pire que le gel que le réglage devait corriger. Je l'ai donc retiré (décision 112) : `stream_orders.py` et son test sont revenus à leur état d'avant. La preuve ne rejoue plus que le job tel qu'il tourne, et rapporte un échec, avec sa cause, si la requête s'arrête.

Le run de référence est maintenant `run-20261215T165256Z`, en mode Performance, 26 contrôles sur 26. Un broker perdu, le contrôleur : écritures coupées 16,4 s à 3 copies, aucune erreur ni doublon ; à 1 copie, 549 envois en erreur et une partition muette 63,0 s. Deux brokers perdus : rien d'acquitté en `acks=all`, 492 messages acquittés avec une seule copie en `acks=1`, et 33 messages acquittés en double pour le producteur qui abandonne. Le job des KPI : 1 483 commandes et 15 562 710 centimes, comme dans Kafka, mais un KPI figé 48,1 s, reparti 3,4 s après le retour du broker, et un lag monté à 2 708 messages.

Ce qu'il faut dire au jury : sur un cluster répliqué, rien n'est perdu et le KPI reste exact, mais il se fige jusqu'au retour du broker, 65 s au plus. La panne, elle, est détectée en moins de 10 s. Le compose de démonstration n'a qu'un broker, donc ce cas ne s'y produit pas, et aucune exigence de l'énoncé ne porte dessus. Une piste est notée dans le suivi, pour plus tard : raccourcir la détection côté brokers, et la juger sur trois runs.

275 tests data, dont 1 ignoré.

### Le catalogue ne passait plus : 7 Mo par table ouverte

En voulant vérifier l'entrée de catalogue de la preuve de réplication, `build-catalog` est sorti en erreur : `java.lang.OutOfMemoryError: Java heap space`, deux fois de suite. Le dernier catalogue réussi datait du 8 décembre, avec 82 tables. Le lake en compte 267, dont 227 tables de preuve : chaque run d'une preuve crée les siennes.

J'ai d'abord mesuré, sans rien changer : la boucle du job rejouée avec ses propres fonctions, table par table, sans écrire dans le lake, en notant la mémoire occupée après nettoyage. Elle monte d'environ 7 Mo par table ouverte, même vide : 146 Mo à la 3ᵉ table, 551 à la 60ᵉ, 825 à la 101ᵉ, et l'échec à la 127ᵉ, sur un tas de 1 024 Mo. Aucune table n'est lourde en elle-même : la plus grosse, la géolocalisation Olist avec 738 305 lignes, passe au début. C'est l'état que Delta garde en mémoire pour chaque table ouverte.

Vérifié avant de coder : la même mesure en vidant ce cache après chaque table. Les 267 tables passent en 344 s, et la mémoire oscille entre 127 et 282 Mo sans tendance à monter.

Le correctif (`ae80bee`) : une fonction `clear_delta_cache` dans `spark.py`, appelée à la fin de `delta_metadata` dans `build_catalog.py`, et en tête des deux boucles de `compact_lake.py`, qui parcourt lui aussi tout le lake. Sa boucle de lecture, mesurée de la même façon, cassait à la 184ᵉ table sans le vidage et finit à 278 Mo avec. Je n'ai pas lancé `compact-lake` lui-même, qui compacte et passe `VACUUM`. Deux tests de plus : une écriture faite entre deux lectures est bien vue, et la libération est appelée à chaque lecture.

Le vrai job passe de nouveau : 267 tables toutes décrites, 78 entrées, trois contrôles OK (`run-20261215T153714Z`). J'ai aussi donné 1,5 Go à ces deux jobs dans le compose (`3b5140b`), cinq fois le pic mesuré ; les autres jobs gardent 1 Go, la valeur par défaut de Spark, vérifié sur `spark-orders`. Ce n'est pas la réparation, seulement une marge : avec le cache vidé, 1 Go suffisait déjà.

Une erreur de ma part à noter : j'avais lu « 267 ouvertures pour 265 tables » comme un double comptage. Le lake avait simplement reçu deux tables entre mes deux relevés.

276 tests data, dont 1 ignoré. Il reste à purger les anciennes tables de preuve avant le rendu : c'est une suppression de données, à décider à part.

### Kafka à trois brokers : ce que la réplication tient, et ce que Spark en fait

L'ADR-005 disait qu'un vrai déploiement se règle avec trois brokers, trois copies, `min.insync.replicas=2` et `acks=all`, sans rien pour le montrer. C'était aussi mon point le plus mince pour C1.4. J'ai donc monté une preuve à part, `data/validation/kafka-replication` : un compose complémentaire avec trois brokers Kafka 3.9 en KRaft, chacun broker et contrôleur, lancé par-dessus le compose racine pour partager son réseau. Le compose racine garde son broker unique et n'est pas modifié. Toutes les mesures du jour sont en mode eco-silent : les comptages n'en dépendent pas, les durées sont à refaire en mode Performance.

Un broker perdu d'abord (`f1a4dc4`). Deux topics de 3 partitions, dont chaque broker dirige une partition : l'un à 3 copies, l'autre à 1 copie comme le compose de démonstration. Un producteur par topic, idempotent et en `acks=all` comme `produce_orders.py`, à 50 messages/s ; un broker est tué 60 s puis relancé. À 3 copies : 5 500 messages acquittés sur 5 500, aucune erreur, chacun une seule fois dans le topic, et une coupure des écritures de 8,8 s puis 9,0 s sur deux runs (`run-20261215T095435Z`, `run-20261215T095814Z`). C'est le délai par défaut de Kafka avant de déclarer un broker perdu, 9 s (`broker.session.timeout.ms`). Je ne m'attendais pas à voir les trois partitions se taire : avec `acks=all`, les deux autres chefs attendent le broker arrêté tant qu'il compte parmi les réplicas synchronisés. À 1 copie, même panne : 596 envois en erreur et la partition du broker arrêté muette 65,9 s. Rien n'y est perdu, puisque le disque survit : c'est une perte de disponibilité, pas de données. Depuis l'étape suivante, la preuve tue le contrôleur actif, le pire cas d'une panne simple : la coupure passe à 13 à 16 s sur six runs, le temps d'élire un nouveau contrôleur.

Deux brokers perdus sur trois ensuite (`f34d3cb`). Je voulais vérifier qu'en `acks=all` rien n'est acquitté avec une seule copie, puis que tout message acquitté est dans le topic une seule fois. Le premier point tient. Le second a échoué au premier run (`run-20261215T101109Z`) : aucun message perdu, mais des doublons, y compris de messages acquittés. Mon producteur abandonnait un message après 15 s, pour que les refus se voient pendant les 30 s de panne. Le journal de la partition, lu avec `kafka-dump-log`, donne la cause : le broker restant écrit les messages sans pouvoir les confirmer ; à chaque abandon, le producteur repart avec une nouvelle époque et renvoie ce qu'il a encore en attente ; or le broker ne reconnaît un renvoi qu'à l'intérieur d'une même époque. Sur le run de référence : 11 époques, 510 numéros écrits plusieurs fois, chaque copie sous une époque différente, jusqu'à 7 copies d'un même message. J'ai donc mis trois producteurs. Celui qui attend plus longtemps que la panne, comme `produce_orders.py` avec son défaut de 300 s : 3 500 messages sur 3 500, aucune erreur, chacun une fois. Celui qui abandonne après 15 s : 1 589 erreurs, aucun message acquitté perdu, 118 acquittés présents plusieurs fois et 429 en erreur mais présents quand même. Celui en `acks=1`, la contre-épreuve : 498 messages acquittés avec une seule copie, tous sur la partition du broker restant. À retenir pour l'oral : une erreur d'envoi ne veut pas dire « non écrit », et l'idempotence du producteur ne tient que tant qu'il n'abandonne pas. C'est la raison mesurée de la déduplication par `event_id` en aval.

Le pipeline pour finir (`7bfb30b`) : le service `spark-orders` et `produce_orders.py`, sans changement de code, sur le cluster, avec la charge de T09 et le contrôleur tué 45 s pendant l'envoi. Le KPI est exact : 1 483 commandes et 15 562 710 centimes, comme dans Kafka, aucun lot écrit deux fois, et le job n'est ni arrêté ni relancé. Mais il reste figé bien plus longtemps que Kafka : 56,2 s, pour un lag monté à 3 184 messages. Le détail du lot le dit : 52,8 s à l'étape `latestOffset`, où Spark demande la fin de chaque partition avec le client Java de Kafka. La demande reste adressée à l'ancien chef. Elle aboutit quand il revient, ou échoue au délai par défaut de 60 s (`Timed out waiting for a node assignment. Call: listOffsets on broker 1`), et Spark la refait : vu sur un run où le broker est resté arrêté 69 s, avec un KPI reparti après 65 s (`run-20261215T104639Z`). Pendant la perte d'un broker, ni la cible de lag ni une reprise en 30 s ne tiennent donc avec le job tel qu'il est.

D'où un réglage, coupé par défaut (`91f7028`, `f0cd26d`, décision 110) : `ORDERS_KAFKA_TIMEOUT_MS` fixe les deux délais du client Kafka dans la source de `spark-orders` et porte de 3 à 5 les tentatives de lecture des offsets. La preuve joue maintenant le pipeline deux fois. Avec 10 s, le KPI repart 29,4 s après l'arrêt du broker, soit 16,4 s avant sa relance, et le lag ne dépasse pas 511 messages. J'attendais 20 s : les deux premières demandes échouent à 10,4 s puis 21,4 s, encore adressées à l'ancien chef, et la troisième aboutit vers 26 s. La cible de 30 s est tenue de 0,6 s, sur un seul run : à confirmer en mode Performance avant de l'activer.

Deux erreurs de mesure de ma part, corrigées en route. Le temps de resynchronisation après la perte de deux brokers sortait à 0,2 s : sans majorité de contrôleurs, le broker restant annonce encore trois réplicas synchronisés, et je lisais cet état périmé. Il se lit maintenant après le dernier relevé où il en manquait un : 19,0 s. Et le premier relevé du lag du pipeline passait par `kafka-get-offsets`, un outil Java bloqué comme Spark : il donnait 731 messages au plus et avait laissé le broker arrêté 69 s au lieu de 45. Le lag vient maintenant d'un client à part, qui relève la fin des partitions chaque seconde.

Un défaut trouvé à côté, pas encore traité : `build-catalog` sort en erreur, par manque de mémoire. Le lake compte 265 tables Delta, dont 227 de preuve, contre 82 le 08/12, et le job les ouvre une par une. J'ai refait son contrôle sans Spark, avec ses propres fonctions : toutes les tables sont décrites, y compris celles de `consumption/preuve-replication`, ajoutées au catalogue.

Run de référence : `run-20261215T123335Z`, 37 contrôles sur 37, eco-silent. 274 tests data, dont 1 ignoré, avec le test du réglage.

### Le chantier B : deux mesures à corriger, aucun réglage

Hier soir, en mode Performance et sur secteur, j'ai rejoué sans rien changer les trois preuves du chantier B. Le lag tient déjà : 559 messages au plus à 150 messages/s, jamais au-dessus de 1 000 (`run-20261214T220810Z`). Les deux autres chiffres restaient mauvais, 6,2 s de délai et 35,0 s de reprise, mais aucun des deux ne venait du job.

Le délai d'abord. Dans la preuve, chaque appel au résumé durait 2,02 s : depuis le 13/12, l'API interroge le service Stock, absent de cette preuve, et attend sa borne de 2 s. Le sondeur passait donc toutes les 2 s au lieu de 0,5 s, et 2 s s'ajoutaient à chaque délai. La preuve donne maintenant à l'API une adresse de Stock qui refuse la connexion, comme la preuve du panier. Elle mesure aussi la durée d'un appel, et échoue si elle dépasse le pas du sondeur. Résultat (`run-20261215T004849Z`) : p95 de 3,41 s depuis l'envoi dans Kafka avec un lot toutes les 2 s, pour une cible de 5 s. Un appel dure 57 ms au p95.

La reprise ensuite. La preuve des métriques notait le moment où le lag vaut 0 et où le producteur a fini. Or il envoie encore 30 s après la relance : ce chiffre ne peut pas passer sous 30 s. Elle mesure maintenant le retour du lag à son niveau d'avant la panne, et garde l'ancien chiffre à côté. Résultat (`run-20261215T005419Z`) : 12,3 s, pour une cible de 30 s. Les journaux du job disent la même chose : 8,7 s de démarrage, puis un lot de 3 572 messages en 3,3 s. Sur la série de la veille, le même calcul donne 17,1 s.

Le bilan des objectifs passe de 7 à 9 sur 9 (`run-20261215T010050Z`). Je n'ai donc touché ni à `spark-orders` ni au démarrage de Spark (décision 107) : les réglages prévus pour la suite du chantier ne sont plus justifiés.

Un vrai défaut est sorti de cette mesure : tant que Stock est arrêté ou absent du compose, chaque résumé prenait 2 s, et l'onglet Overview avec lui. Après un appel en échec, l'API ne rappelle plus Stock pendant 10 s (décision 108). Vérifié sur l'API du compose, sans Stock : 2 appels sur 18 prennent 2 s, les autres 8 à 12 ms. 108 tests pour l'API, dont 5 nouveaux, et 11 mutations sur 11 repérées. Côté data, 273 tests, dont 1 ignoré.

Une erreur de ma part à noter : j'avais retenu « 1 024 pour 1 000 » pour le lag, un chiffre du 04/12. Le run du 12/12 donnait déjà 538.

## Lundi 14 décembre

### La panne longue, et la clôture du chantier A

La preuve des paiements ne pouvait pas voir le défaut du watermark : sa panne dure 10 s. J'ai ajouté une troisième phase (`c6c8312`) : 1 500 commandes à 5/s, le job et le consommateur tués 150 s, soit plus que le watermark de 2 min et plus d'un paquet de 500 messages à rattraper. Je l'ai d'abord lancée seule avec l'ancien watermark remis exprès : elle échoue bien, sur 3 contrôles, avec 757 alertes pour 782 et 28 paiements écartés. Avec le bon code, la preuve complète passe (`run-20261214T183019Z`, 27 contrôles) : 359, 5 739 et 782 alertes exactes, p99 de 0,43 s, 0,40 s et 0,47 s, et les refus de la panne servis 0,73 s puis 0,97 s après la relance.

J'ai ensuite rejoué les preuves des flux qui passent par `append_batch`, que les réglages du matin avaient touché. Toutes OK : T09 (1 483 commandes exactes, reprise en 13,7 s), le pic de commandes, la rupture proche (85 alertes sur 85, p95 de 3,31 s), la saturation (34 sur 34, p95 de 3,20 s) et le panier abandonné (fraîcheur p95 de 31,1 s avec des lots de 15 s, 61,5 s avec 30 s, comme avant).

Un contretemps au milieu : l'ordinateur est passé sur batterie à 19 h 57, puis en veille à 20 h 01, pendant la preuve de la rupture proche. Son chronomètre a sauté et elle a échoué. J'ai supprimé les deux runs interrompus et rejoué les trois dernières preuves une fois l'ordinateur rebranché, à 22 h 14. À retenir pour les mesures : secteur, mode Performance, capot ouvert.

Enfin les documents : la décision 106 dans le suivi, l'ADR-005, et les docs d'intégration d'Ikram et d'Ameni. Le chantier A est clos : l'alerte par refus tient 2 s. Il reste à dire à l'oral qu'elle est écrite hors de Spark, et que le pic de refus, lui, y reste.

### La bascule des refus sur le consommateur

La preuve ayant tenu la cible, j'ai branché le consommateur (`7b9d61e`). Le compose a un service `payment-failures`, et `spark-payments` ne garde que les pics : la requête des refus, sa fonction et ses tests sont retirés. L'exporteur lit le lag des refus dans les offsets du groupe Kafka, sous la même métrique et les mêmes libellés. Le consommateur valide ses positions de départ dès son démarrage, pour que ce lag existe avant le premier message. La table, ses colonnes, les routes de l'API et les noms de métriques ne changent pas.

Sur ma pile, j'ai placé le groupe là où la requête Spark s'était arrêtée, puis démarré le service. Et là, un vrai défaut : en rattrapant les 53 404 messages accumulés depuis la veille, le consommateur a écarté 7 916 paiements comme tardifs. Un retard se relit partition par partition, par gros blocs, donc dans le désordre, et mon watermark avançait à chaque paquet. Spark n'a pas ce défaut : il lit tout le retard dans un seul lot. Correction (`802277c`) : le watermark n'avance que lorsque le consommateur est à jour, c'est-à-dire quand un paquet n'est pas plein. Vérifié sur le même retard, dans une table d'essai : 27 326 alertes pour 27 326 paiements refusés distincts comptés à part dans Kafka, aucun écarté.

La vraie table a donc contenu un résultat faux pendant une dizaine de minutes. Je l'ai remise à sa dernière version écrite par Spark (1 163 lignes), puis j'ai refait la bascule avec le code corrigé : 28 489 lignes, toutes distinctes, lag nul. La preuve, avec sa panne de 10 s, ne pouvait pas voir ce défaut ; il faut un retard plus long que le watermark.

Autre erreur de ma part : un test des pics que je venais de réécrire choisissait la ligne courante d'une minute par le nombre de refus seulement. Il passait ou non selon l'ordre de lecture. Il compare maintenant paiements et refus.

Tout rejoué ensuite. La preuve des paiements passe par le service du compose (`70973fc`, `run-20261214T174421Z`) : p99 de 0,41 s puis 0,39 s, 359 sur 359 puis 5 739 sur 5 739, reprise en 0,66 s. Droits du lake : 558 tentatives conformes. Métriques : 12 contrôles sur 12. 273 tests data, dont 1 ignoré, et 103 pour l'API.

### La preuve du consommateur

J'ai ajouté le consommateur à la preuve des paiements (`c15d371`). Quatre phases : la requête Spark en référence, la requête Spark avec ses réglages, le consommateur, puis le consommateur avec l'arrêt brutal, les minutes au seuil et la rafale. Dans les deux dernières, le job Spark garde les pics et écrit ses refus dans une table à part : un seul écrivain par table, et de quoi comparer les deux sur le vrai flux.

La cible est tenue (`run-20261214T165804Z`, mode Performance) : p99 de 0,45 s et 0,46 s avec le consommateur, contre 4,05 s en référence et 3,62 s avec les réglages. Les comptes sont exacts, 347 sur 347 puis 5 739 sur 5 739, et la table du consommateur contient les mêmes alertes que celle de la requête Spark. Après l'arrêt brutal, les 22 refus de la panne sont servis 0,86 s après la relance. L'API n'est pas ralentie, au contraire : 169 ms au p95 contre 224 ms, car le consommateur compacte lui-même et laisse 5 à 15 fichiers.

Une limite de mesure : le débit de bout en bout, 932 paiements par seconde, est borné par le job Spark des pics, que la preuve attend aussi. Le consommateur traite la rafale en 1,1 s de travail cumulé. Et le pic de refus reste dans Spark, vers 4 s : la cible de 2 s n'est démontrée que pour l'alerte par refus.

### Un consommateur dédié aux refus de paiement

Les réglages n'ayant pas suffi, je sors l'alerte par refus de Spark. Avant d'écrire quoi que ce soit, j'ai mesuré un ajout Delta sans Spark, avec la bibliothèque `deltalake` que l'API utilise déjà : 32 ms en médiane sur MinIO, contre 1,3 s pour un micro-lot Spark. Le revers : un fichier par ajout, et relire 300 petits fichiers prend 0,6 s. Le consommateur doit donc compacter lui-même.

`data/payment_failures.py` (`0344100`) lit `payments.events` par paquets de 500 messages ou de 0,1 s, applique les règles de la requête Spark et ajoute les alertes à la même table : même contrôle des messages, déduplication par `payment_id`, retards de plus de 2 min écartés, mêmes colonnes. Il valide les offsets après l'écriture. S'il tombe entre les deux, le paquet est relu et la déduplication l'écarte, car l'état est relu dans la table au démarrage. Au-delà de 20 fichiers, il compacte. 17 tests sans Spark, en 0,4 s, plus un qui vérifie que le consommateur et la requête Spark donnent les mêmes lignes sur le même flux. Les 33 mutations sont détectées. L'image s'est reconstruite en 100 s avec les deux nouvelles dépendances.

L'essai sur la pile a trouvé un défaut que les tests ne pouvaient pas voir. Après un `docker kill`, le consommateur relancé attendait que Kafka oublie l'ancien membre du groupe : 45 s, plus que la cible de reprise. Il prend maintenant ses partitions d'office, sans rejoindre le groupe, qui ne sert plus qu'à garder les offsets. C'est cohérent avec la règle d'un seul écrivain par table. Second essai : 411 refus annoncés par le producteur, 411 lignes dans la table, aucune en double malgré l'arrêt, et une reprise en 0,7 s. Un paquet s'écrit en 20 à 40 ms, la compaction de 20 fichiers prend 50 ms.

Une différence avec Spark, à connaître : un paiement en retard est écarté dès le paquet suivant, alors que Spark attend deux lots. Rien n'est encore branché dans le compose : la requête Spark écrit toujours la vraie table.

### Les réglages de latence des paiements

La cible p99 < 2 s du rôle service_account est manquée depuis hier (4,04 s). Avant de sortir ce cas de Spark, j'ai voulu savoir où part le temps d'un lot. Le journal des lots le dit : presque tout est dans `addBatch`, le traitement et l'écriture Delta, 1,3 s en médiane pour 5 lignes. Le checkpoint du flux ne pèse que 50 ms. Un lot sur dix dépasse 2 s, au rythme du checkpoint que Delta écrit dans son journal toutes les 10 versions.

J'ai donc ajouté trois réglages à `spark-payments`, coupés par défaut (`63fd095`) : le lot gardé en mémoire, pour ne pas le calculer deux fois entre le test « lot vide » et l'écriture ; un checkpoint du journal Delta plus espacé ; un seuil de compaction automatique plus haut. Le contrôle des messages en UDF Python, mesuré à part, ne coûte qu'environ 0,12 s par lot : je n'y touche pas. 5 tests de plus, et les 8 mutations sont détectées.

La preuve compare maintenant quatre phases (`5dc83cf`) : la référence, puis les trois réglages avec des lots de 2 s, 1 s et 0,5 s. Elle lit le détail de chaque lot et le journal Delta de chaque table, et vérifie que le job a bien lu les réglages de sa phase. Le premier run ne vaut rien, pour une raison sans rapport avec le code : l'ordinateur était en mode eco-silent, et tout était deux fois plus lent, avec un p99 de 9,35 s en référence (`run-20261214T141043Z`, à ne pas comparer). En mode Performance, la référence retrouve les chiffres d'hier : 3,85 s. Je mesure désormais dans ce mode, sur secteur.

Le résultat est net : aucune phase n'atteint 2 s (3,55 s, 3,93 s et 3,93 s). Le checkpoint espacé fait ce qu'on attend, 1 checkpoint au lieu de 11 et un p90 d'écriture de 1,3 s au lieu de 1,9 s. Mais la médiane bouge à peine, 5 à 7 % avec le lot en mémoire, et des lots plus courts ne changent rien. Et l'API paie : avec plus de fichiers et moins de checkpoints à lire, le p95 d'un appel passe de 209 à 488 ms. Je laisse donc les trois réglages coupés (décision 105). Le plancher est le coût fixe d'un lot, environ 1,3 s : un refus attend la fin du lot en cours, puis le sien.

Une chose apprise au passage : après une relance du job, la compaction automatique tourne après presque chaque écriture. La phase où le job est relancé compte 55 compactions pour 126 écritures, contre 4 pour 113 en référence : sur une table neuve, elle attend 50 petits fichiers.

### Le panier abandonné

Dernier cas temps réel cité par l'énoncé pour Overview, et le rôle analyst : « fenêtre de session de 30 min », micro-lots de 30 s à 1 min, fraîcheur < 60 s, API p95 < 500 ms, taille moyenne des fichiers Delta et part des événements tardifs écartés. Je sers une alerte par panier abandonné et le taux d'abandon du jour (décision 104).

Rien ne publie dans `web.events`. J'ai donc fixé le format (`cart_updated`, `checkout_started`, `product_clicked`, clé `session_id`) et écrit un producteur de test, `data/produce_web.py` (`def4c55`). Il simule des sessions de clics et de panier, avec un passage en caisse ou un abandon, et donne l'oracle : les sessions closes, l'heure à laquelle chacune peut se clore, et les nombres et taux par jour. Il peut accélérer le temps, pour faire passer trois heures simulées en quelques minutes avec le vrai écart de 30 min. Deux erreurs vues à l'essai sur la pile (`5d62535`). Le fichier d'oracle écrasait la liste des sessions par leur nombre. Et le temps accéléré, envoyé au vrai job, pousse son watermark dans le futur : les vrais événements suivants sont écartés comme tardifs, jusqu'à ce que l'horloge rattrape l'heure simulée. Le temps réel est donc le défaut, et l'accéléré est réservé aux preuves, qui ont leur propre checkpoint.

Puis Spark (`e8564b7`) : une quatrième requête dans `spark-alerts`, qui dédoublonne par `event_id` puis groupe les événements de panier par `session_window` de 30 min et par `session_id`. Une ligne par session close, payée ou non, dans `consumption/cart_sessions`, et une alerte si la session n'est pas passée en caisse. Spark accepte bien les deux opérations à état à la suite en mode append. Les 8 tests et les 10 mutations passent ; une session ne se clôt qu'un lot après celui qui porte le watermark au-delà de sa fin. Sur la pile, 57 sessions sur 57 et 15 alertes identiques à l'oracle, sans doublon après relance. Ensuite le lag de `web.events` dans l'exporteur (`6b8f5b6`), puis l'API (`ce5a6e5`) : le type `panier_abandonne` dans `/alerts`, et dans `/summary` le nombre et le taux des sessions closes le jour même, qui valent `null` si la table manque.

La preuve (`ef4a241`) envoie 300 sessions, 30 % d'abandons et 5 % de doublons en temps accéléré, tue `spark-alerts` pendant l'envoi, puis envoie 10 événements en retard après coup. Tout est exact dans les deux phases : sessions, alertes, taux de `/summary` et retards écartés, égaux à une relecture de Kafka. La relance rattrape le retard en 16,6 s, avec 98 sessions ouvertes au moment de l'arrêt. Mais avec des lots de 30 s, la fraîcheur manque la cible : p95 de 61,4 s. Le calcul l'explique : jusqu'à deux lots d'attente, plus la durée du lot. Avec des lots de 15 s, elle tient (30,6 s), pour des fichiers à peine plus petits (5,1 Ko contre 5,6 Ko en moyenne). La compaction automatique de Delta les regroupe. J'ai donc mis 15 s par défaut (`dd6339e`), sous la fourchette de l'énoncé, et je le note. `/summary` et `/alerts` répondent en moins de 200 ms au p95.

J'ai rejoué avec la nouvelle requête les preuves des droits du lake (558 tentatives conformes), du pic, de la rupture proche et de la saturation : toutes OK, et les deux dernières restent sous 5 s au p95 (3,87 et 3,4 s).

## Dimanche 13 décembre

### Les alertes de paiement

Overview doit afficher l'alerte « échec de paiement », et le rôle service_account demande de détecter un échec ou un pic avant la fin de la commande : p99 < 2 s, écart de comptage nul, reprise en moins de 30 s (décision 103).

D'abord le producteur (`2fab22e`) : `--failure-burst` envoie une série de commandes au-dessus de 200 €, donc refusées par la règle d'Ameni, pour faire un pic. `--payment-replays` republie un paiement avec un nouvel `event_id`, comme le ferait un relais qui renvoie après une erreur.

Puis un job à part, `spark-payments` (`370b355`), pour ne pas partager le driver de `spark-alerts`. Il a deux requêtes : une alerte par refus, et les paiements et refus par minute, avec une alerte critique au-dessus du seuil. Les deux dédoublonnent par `payment_id` et non par `event_id`, sinon un paiement republié serait compté deux fois. Un test a d'abord échoué : je croyais qu'un événement en retard était écarté au lot qui suit l'avancée du watermark. Spark ne l'écarte qu'au lot d'après. Sur la pile, 1 145 refus et 3 pics identiques à une relecture de Kafka, et une relance sans doublon. Ensuite le lag des deux requêtes dans l'exporteur (`dd43221`), et les deux types dans `/alerts` (`61dd475`), avec un `threshold` qui peut valoir `null`, car un refus n'a pas de seuil.

La preuve (`a6ce834`) compare des lots de 2 s et de 0,5 s, et tue le job pendant la seconde phase. Tout est exact : 359 et 5 739 alertes de refus, 6 pics sur 6, la minute à 100 refus pile sans alerte, et une reprise en 16,6 s. Mais la cible de 2 s n'est pas atteinte : p99 de 4,04 s avec des lots de 2 s, et pire avec des lots de 0,5 s (5,25 s). Un lot dure 1,4 à 1,6 s même presque vide : avec des lots de 0,5 s, ils s'enchaînent sans pause, et un événement qui arrive juste après le début d'un lot attend sa fin. J'ai donc mis 2 s par défaut (`d7caa55`), et je note l'écart tel quel. Pour passer sous 2 s, il faudrait sortir des micro-lots.

J'ai aussi rejoué la preuve des droits du lake, avec les nouvelles tables : 531 tentatives conformes.

### La zone curated des événements Kafka

Les événements Kafka s'arrêtaient en staging, alors que l'énoncé demande quatre zones et, pour la logistique, « raw puis curated ». L'architecture dit de curated : règles métier validées, erreurs en quarantaine (décision 102).

D'abord le producteur (`17d3293`). Il ne publiait aucun paiement : avec `--payments`, chaque commande a maintenant son `payment_succeeded` ou son `payment_failed`, au format du service Payments d'Ameni, entre la création et l'issue. Avec `--incoherent`, il ajoute des événements valides en staging mais faux pour le métier : issue sans création, issues contradictoires, montant de l'issue ou des lignes différent du total, paiement d'un autre montant ou sans commande. `ingest-raw` prend aussi ses offsets de départ dans `RAW_EVENTS_STARTING_OFFSETS`, pour qu'une preuve ne lise que ses messages.

Puis le job batch `curate-events` (`4302060`) : six tables métier dans `curated/events/`, une quarantaine avec un motif par événement, et `consumption/sales_daily`. Une commande fautive part entière en quarantaine, avec ses paiements. Le job contrôle à chaque lancement que rien ne se perd (lus = retenus + quarantaine), et sort en erreur sinon. Les 15 tests passent du premier coup et les 8 mutations sont détectées ; l'une n'avait d'abord rien changé, car son motif `sed` contenait un « é », mal transmis à Docker depuis Git Bash. Essai sur le vrai staging : il ne contient que 35 800 commandes de début décembre, publiées avant l'ajout de `currency`, et toutes partent en quarantaine. C'est la règle, et le KPI les écarte aussi.

La preuve (`fae64ee`) a d'abord échoué au premier envoi, sur un vrai bug : depuis `d340156`, le producteur règle son débit sur `event["event_id"]`, et le message cassé « event_id absent » le faisait planter avec `--invalid`. Aucune preuve qui utilise `--invalid` n'avait été rejouée depuis. Corrigé (`6165d70`) : un message cassé ne prend jamais de créneau. Le second run est OK du premier coup : les sept tables égalent une référence qui relit Kafka, et le KPI temps réel égale exactement les ventes curated plus les 51 confirmations écartées en quarantaine, que le flux compte faute de voir la création.

J'ai rejoué la preuve raw-staging, puisque `ingest-raw` a changé. Elle attendait sans fin le rattrapage du staging : elle comparait les lignes lues à la somme des offsets de fin, comme si chaque topic commençait à 0. Or la rétention de 7 jours de Kafka a effacé 111 734 messages de début décembre. La référence, elle, lisait déjà les premiers offsets gardés. Corrigé (`fefb0a8`) : OK, 220 233 messages identiques en raw et 20 lots du KPI identiques à la référence.

### La saturation d'entrepôt

Dernier trou visible de T10 (« entrepôt > 90 % ») et de l'onglet Logistique : taux de remplissage de chaque entrepôt, statut normal ou saturation proche, alerte au-dessus de 90 %, et pour le rôle logistics un entrepôt vu avant d'être plein, en moins de 5 s au p95. Le taux vient de Kafka puis du lake, comme le demande l'énoncé, plutôt que d'un appel à Inventory : l'écran et l'alerte ont ainsi les mêmes chiffres (décision 101).

Inventory ne publie rien d'utilisable : son `warehouse_stock_updated` part par ligne produit, avec des quantités à 0 en dur, sans total ni capacité, et son relais ne le route même pas. Il le marque publié sans l'envoyer. Mes `stock_*` ne donnent que le disponible d'une ligne. J'ai donc proposé un format par entrepôt, avec le total physique après l'opération et la capacité, et un producteur de test qui donne l'oracle (`2ef2d69`). Une contre-épreuve survivait d'abord dans les tests, le seuil « ≥ » au lieu de « > » : aucune minute du scénario ne culminait à 90 % pile. Le test prend maintenant une graine qui en contient une. Le premier scénario était aussi trop brutal, avec 32 saturations brutales sur 35 : avec 5 entrepôts et une grosse livraison sur 200 opérations, la plupart deviennent progressives.

Ensuite Spark (`2518e50`) : une troisième requête dans `spark-alerts`, qui garde par entrepôt et par minute le pic et le dernier état, dans une seule table `consumption/warehouse_fill` écrite par ajout. Le pourcent est arrondi au-dessus en entiers, pour que « > 90 » corresponde exactement à un taux réel au-dessus de 90 %. Les preuves du pic et de la rupture proche lancent le même job : elles isolent maintenant aussi la nouvelle requête vers des tables de preuve. Sur la pile, 300 opérations donnent 5 alertes et 5 états identiques à l'oracle. La preuve des droits du lake a d'abord échoué, pour une raison sans lien : `reco-olist`, ajouté au lot 5, manquait dans sa liste des services (`7df546f`).

Puis le lag de `logistics.events` dans l'exporteur (`ed20760`), avec un test qui vérifie que chaque checkpoint de flux est suivi. Avec la clé `warehouse_id`, les 5 entrepôts ne tombent que sur 2 des 3 partitions : sans effet à ce volume, je le note.

Puis l'API (`b35cec8`) : `GET /v1/dashboard/warehouses`, avec les droits de `GET /v1/warehouses` (admin, analyst, logistics), et l'alerte `saturation_proche` dans `/alerts`. Le statut suit le taux courant, pas le pic de la minute : un entrepôt qui vient d'expédier repasse « normal », l'alerte de la minute reste dans l'historique.

Enfin la preuve (`f477816`). Le premier run a échoué sur la seule contre-épreuve « ≥ 90 % ». La rafale envoie 20 000 messages à la même heure : ils sont tombés dans la seule minute qui culminait à 90 % pile, et l'ont portée à 100 %. Plus rien ne distinguait « > » de « ≥ ». La rafale attend maintenant la minute suivante, et le second run est OK : 34 alertes exactes dont 27 critiques, états identiques à Kafka, p95 de 3,43 s, les 14 saturations progressives annoncées avec 11,7 s d'avance médiane, 1 696 messages/s en rafale. Les preuves du pic et de la rupture proche, rejouées avec la troisième requête, restent OK.

Le format est détaillé pour Ameni dans `docs/data/integration/ameni.md`, avec deux précautions pour un total exact. Il faut verrouiller l'entrepôt aussi à la confirmation d'une vente. Il faut aussi prendre l'heure de l'événement après le verrou : `NOW()` donne le début de la transaction.

### La panne détectée en moins de 10 s

La preuve des métriques du 12/12 avait détecté la panne du job des KPI en 10,8 s, au-dessus de la cible de l'énoncé (rôle admin). Le calcul l'expliquait : collecte toutes les 5 s, délai de collecte de 4 s, évaluation des règles toutes les 5 s, soit 14 s dans le pire cas. La cible ne tenait que si la panne tombait au bon moment.

Le délai de collecte compte en entier : un conteneur tué sort du DNS de Docker, et la résolution met environ 4 s à échouer, comme pour Inventory hier. Chaque collecte ratée a duré 3,95 s dans la preuve. J'ai donc réglé chaque job sur son temps de réponse réel : collecte toutes les 3 s, évaluation toutes les 1 s, délai de 1 s pour Spark, 2 s pour l'exporteur et 3 s pour l'API, qui peut mettre 2,1 s à répondre quand MinIO est arrêté. Pire cas : 5, 6 et 7 s. L'exporteur abandonne Kafka après 1 s au lieu de 2 : sinon, Kafka arrêté, sa collecte dépassait son propre délai, et c'est l'exporteur qui paraissait en panne. Un test vérifie ce délai ; remis à 2 s, deux tests échouent.

La preuve `data/validation/metriques` est refaite en avant/après (`6f5b92a`). Deux Prometheus, l'ancien réglage et le nouveau, observent les mêmes pannes, et le délai est exact : heure de déclenchement de l'alerte moins heure d'arrêt du conteneur, plus de sondage. 3 tours de pannes sur le job des KPI, l'exporteur et l'API, puis 2 pannes de Kafka. Résultat (`run-20261213T171034Z`, 12 contrôles sur 12) : 5,7 s au plus avec le nouveau réglage, contre 12,8 s avec l'ancien, qui manque la cible deux fois sur 11, toutes deux sur l'API (11,7 et 12,8 s). La preuve n'utilise plus le compte root de MinIO : comme celles du stock, elle demande Kafka et MinIO déjà initialisés.

Le Prometheus d'Ikram (`observability/`) est encore à 5 s / 4 s / 5 s avec un seul job : je lui signale le réglage à reprendre.

### L'alerte de rupture proche

L'énoncé demande au moins un cas temps réel parmi la rupture de stock proche, le pic de fraude et le panier abandonné. Le pic de commandes n'en fait pas partie : j'ai fait la rupture proche, pour le rôle logistique, en plusieurs étapes, chacune présentée avant d'être codée.

D'abord le format des événements de stock et un producteur de test (`2f847a1`). `stock_confirmed` et `stock_adjusted` rejoignent `inventory.events`, `available_quantity` est le disponible après l'opération, et une quantité négative ou décimale part en quarantaine. Le producteur `data/produce_stock.py` simule ventes, annulations, réapprovisionnements et ventes en gros sur 20 lignes produit/entrepôt.

Ensuite la détection dans Spark (`595d383`) : une seconde requête de `spark-alerts`, le disponible le plus bas par minute et par ligne, et une table à part écrite par ajout. Deux surprises. Un événement en retard n'est écarté qu'au 3e lot : avec deux opérations à état, le watermark d'un lot ne s'applique qu'au suivant, comme pour le KPI. Et la preuve du pic lance `alerts.py` : avec la nouvelle requête, elle aurait écrit dans la vraie table de stock et passé à `inventory.events` des offsets de départ propres à `orders.events`, que Spark refuse. Elle a maintenant sa table, son checkpoint et ses offsets pour le stock, et ne lit plus que les logs du pic. Sur la pile, 200 mouvements donnent 15 alertes, les mêmes qu'un recalcul direct depuis Kafka.

Puis l'API (`1ef067a`) : `/alerts` fusionne les deux tables, `/summary` donne `low_stock`. En l'écrivant, j'ai vu qu'une ligne vide dans un entrepôt n'apparaissait nulle part quand un autre entrepôt avait du stock : le taux de rupture ne la compte pas, et la liste prévue commençait à 1. La liste prend donc aussi les lignes à 0.

Enfin les preuves (`576ee01`). Le premier run de `data/validation/stock-alerts` était OK, mais comptait 29 ruptures annoncées alors que seules 23 pouvaient l'être : une alerte restée affichée d'un épisode précédent, dans la même minute, suffisait à « annoncer » une rupture brutale. La règle demande maintenant une alerte nouvelle ou plus basse entre le passage sous le seuil et la rupture, et le run a été rejoué : 102 alertes exactes, délai p95 de 3,6 s, 19 ruptures annoncées sur 20 quand elles laissaient au moins 5 s, et 2 863 messages/s en rafale. La preuve du stock, rejouée sur le vrai Inventory d'Ameni, vérifie aussi `low_stock` : 7 contrôles sur 7.

### Le taux de rupture vérifié sur le vrai service Stock

J'ai construit Inventory depuis la branche d'Ameni (`9fd61fd`) et je l'ai lancé avec son compose d'intégration, Postgres et Inventory seulement. Première surprise, sans lien avec mon code : la construction échoue sous Windows. Git extrait `mvnw` avec des fins de ligne CRLF, et le shell de l'image ne trouve plus `/bin/sh` (code 127). Sa branche n'a pas de `.gitattributes`. J'ai extrait ma copie en LF, sans rien changer à son code, et je le lui signale.

La preuve `data/validation/stock/validate.py` relie Inventory au réseau du compose racine sous le nom `inventory`, comme après la fusion. Elle crée cinq produits sur deux entrepôts, puis les fait bouger avec les vraies routes : un produit entièrement réservé, un autre vendu, la réservation libérée, un produit réapprovisionné. À chaque étape, elle compare le résumé de l'API à un recalcul fait par une autre route, `GET /v1/inventory?product_id=`, produit par produit. Elle ne lit jamais la base d'Ameni.

Premier passage : tout est exact, sauf un point. Inventory arrêté, l'API répond bien 200 avec un taux `null`, mais en 4,0 s au lieu de 2. Mesuré dans le conteneur : un nom inconnu met 3,95 s à échouer, et httpx avec `timeout=2` attend 4,04 s, parce que son délai ne couvre pas la résolution DNS. Un conteneur arrêté disparaît du DNS de Docker, qui transmet alors le nom au DNS de la machine. Mes tests ne pouvaient pas le voir : le faux service tournait sur 127.0.0.1, sans résolution.

Correction : l'appel entier, résolution comprise, tourne dans un fil à part et le résumé ne l'attend que 2 s. Un nouveau test simule une résolution de 3 s ; l'ancien client y échoue. 64 tests côté API.

Second passage : OK sur les cinq contrôles. Avec les cinq produits du premier passage encore en stock, l'API donne 20 %, 40 %, 30 % puis 20 % sur 10 produits, égal au recalcul à chaque étape, en 26 à 41 ms. Inventory arrêté : 200 en 2,0 s, source « indisponible », KPI des commandes toujours servi. Le taux revient dès qu'Inventory répond.

Pour lancer l'API, la preuve utilise `--no-deps` : `minio-init` recrée les buckets et les comptes avec le compte root, alors qu'ils existent déjà dans le volume.

### Le taux de rupture lu dans le service Stock

Ameni a ajouté le 12/12 la lecture de tout le stock : `GET /v1/inventory` sans `product_id` renvoie chaque ligne produit/entrepôt, avec `available_quantity` égal au stock physique moins le réservé. C'est ce qu'il fallait pour le taux de rupture, que l'énoncé veut lu via le service Stock.

L'API Dashboard l'appelle maintenant (`app/clients/inventory.py`, le dossier prévu par le découpage pour les appels aux autres services). Un produit est en rupture quand aucun de ses entrepôts n'en a de disponible. Compter par ligne aurait fait monter le taux dès qu'un seul entrepôt est vide, alors que le client peut encore commander. Le taux n'est donné que pour le jour en cours : le stock n'a pas d'historique. Si Stock ne répond pas en 2 s, le résumé reste servi avec un taux `null` et la source « indisponible ».

Les tests tournent contre un vrai petit serveur HTTP local, pas un simulacre : le client, son délai et le décodage sont testés. 63 tests côté API (7 nouveaux : rupture par produit avec réservé et multi-entrepôts, aucun produit, service arrêté, réponse qui n'est pas une liste, ligne incomplète, service lent, autre jour). Cinq mutations détectées : comptage par ligne, quantité physique au lieu du disponible, stock lu pour tous les jours, réponse hors contrat non rattrapée, appel sans délai.

Pas encore d'essai sur le vrai service : sans réseau, Maven ne peut pas construire Inventory, et il n'est pas encore dans le compose racine. Deux écarts relevés au passage : le contrat d'Ameni garde `product_id` obligatoire, et la gateway d'Ikram ne transmet pas `GET /v1/inventory`.

### Le KPI ne compte que les euros

L'audit d'Ameni (constat F15) relève que l'API affiche « EUR » par une constante, sans que le job des KPI regarde la devise. Une commande en BRL serait additionnée aux euros, toujours marquée « EUR ». Ça n'arrive pas aujourd'hui, mais rien ne l'empêchait.

Le job lit maintenant `currency` et ne garde que `EUR`. Une autre devise, ou une devise absente, est écartée et comptée à part : `autre_devise` dans la ligne de chaque lot, et la métrique `aquasave_stream_other_currency_events_total`. Si un service oublie la devise, le KPI tombe et le compteur le montre, au lieu d'un chiffre faux qu'on ne repère pas. L'alerte de pic suit la même règle, ainsi que les oracles de T09 et de la preuve du délai.

Tests : 138 côté data (1 nouveau : une confirmation en BRL et une sans devise écartées et comptées, une création en BRL ignorée), 56 côté API. Quatre mutations détectées : filtre retiré, devise absente acceptée, compteur qui compte tout, métrique non alimentée.

Sur la vraie pile, `spark-orders` est reparti sur son checkpoint sans rien effacer : le filtre agit avant la déduplication, l'état ne change pas. 300 commandes envoyées, 140 confirmées pour 1 433 960 centimes : l'API donne exactement ces chiffres, `autre_devise=0` à chaque lot.

En regardant le dépôt, Ameni a poussé dans la nuit les Outbox de Commandes, Paiement et Stock. Ses événements de commande ont la même enveloppe que les miens et portent tous `currency`.

## Samedi 12 décembre

### Le KPI ne compte plus que les commandes payées et confirmées

Ikram demande que le chiffre d'affaires ne compte que les commandes payées et confirmées, et de vérifier la déduplication, le JWT de l'API, les recommandations, le test sur un vrai broker et les droits MinIO. Personne n'avait poussé de changement sur `data/` : le seul point à développer était le chiffre d'affaires. La déduplication, le broker réel et les droits MinIO étaient déjà prouvés ; le JWT attend l'alignement de la gateway, et les recommandations AquaSave les événements d'Ameni.

Ce qui change :

- le job des KPI compte les `order_confirmed` au lieu des `order_created`. L'alerte de pic reste sur les créations ;
- la déduplication se fait par `order_id`. Une confirmation republiée avec un nouvel `event_id` ne compte qu'une fois ;
- le producteur de test envoie, après chaque commande, sa confirmation ou son refus (au-dessus de 200 €), avec une option pour republier des confirmations ;
- le contrat de l'API et le catalogue de données le disent.

En chemin, un vrai problème : le producteur numérotait ses commandes à partir de 1 à chaque lancement. Avec la déduplication par commande, deux lancements rapprochés auraient fusionné des commandes différentes. Les identifiants partent maintenant de l'instant du lancement.

Tests : 137 côté data (6 nouveaux), 54 côté API. Trois mutations essayées sont détectées : déduplication par `event_id`, KPI sur les créations, commande sans identifiant acceptée. Le test du producteur passe aussi sur le vrai broker Kafka.

T09 rejouée : 3 000 commandes créées, 1 517 refusées, 1 483 confirmées, autant dans la table que dans Kafka, malgré 649 doublons, 75 confirmations republiées et un arrêt brutal du job. Chiffre d'affaires identique au centime, reprise en 16,8 s.

Sur la vraie pile, j'ai supprimé la table `consumption/orders_per_minute` et les checkpoints de `spark-orders` et `spark-alerts`, dont l'état n'était plus compatible. La table des alertes est gardée. Le topic ne contenait plus que les messages du jour, déjà au nouveau format. Après relance, 600 commandes envoyées font monter le résumé de l'API de 285 commandes et 2 878 560 centimes, exactement les commandes confirmées du producteur, malgré 315 refus, 115 doublons et 12 confirmations republiées. La preuve de l'API passe : refus et accès attendus, chiffres égaux au recalcul depuis la table, p95 de 45,5 ms.

### Les métriques passent à `aquasave_*`

Décision d'équipe : les métriques de tous les services commencent par `aquasave_`, le préfixe qu'Ikram utilisait déjà. J'ai renommé mes douze métriques (5 dans les jobs Spark, 4 dans l'exporteur, 3 dans l'API) sans toucher au reste du nom, aux unités ni au libellé `stream`.

Changer le préfixe ne suffisait pas pour l'API Dashboard. L'onglet Observabilité d'Ikram interroge `aquasave_http_requests_total` par `status_class` et la jauge `aquasave_service_ready`. Avec mes anciens libellés, l'API n'y serait pas apparue. L'API compte donc maintenant les appels par classe de code (`2xx`, `4xx`, `5xx`), prend les paliers d'histogramme d'Ikram, et publie `aquasave_service_ready` : 1 si elle lit la table des KPI, 0 si la table manque ou si MinIO ne répond pas.

En essayant sur la vraie pile, MinIO arrêté, `/metrics` ne répondait plus : delta-rs réessayait pendant 45 s. Prometheus abandonne une collecte au bout de 4 s : il aurait vu l'API en panne au lieu de lire la jauge à 0. Les lectures du lake par l'API sont maintenant bornées (connexion 1 s, requête 2 s, une seule nouvelle tentative) : `/metrics` répond en 2,1 s avec la jauge à 0, puis repasse à 1 au redémarrage de MinIO. Un test le vérifie avec un MinIO injoignable.

Tests : 137 côté data, 56 côté API (2 nouveaux). Cinq mutations sont détectées : code exact au lieu de la classe, autres paliers, jauge toujours à 1, MinIO injoignable non traité, nouvelles tentatives non bornées.

Preuve des métriques, relancée deux fois sur la vraie pile, à 50 messages/s. Le premier passage (`run-20261212T204933Z`, avant la borne des lectures) est OK sur les 9 contrôles : panne du job des KPI détectée en 7,5 s, 125 814 messages comptés par l'exporteur comme dans Kafka, 5 appels sans jeton comptés en 4xx, API prête. Le second (`run-20261212T205859Z`, code final) passe 8 contrôles sur 9 : la panne est détectée en 10,8 s, au-dessus de la cible de 10 s. La chronologie l'explique : Prometheus voit la cible absente au scrape suivant, 6,5 s après l'arrêt, puis l'alerte attend l'évaluation suivante des règles. Avec une collecte et une évaluation toutes les 5 s, le pire cas dépasse 10 s : la cible n'est pas garantie par ces réglages. Le passer à 2 ou 3 s pour les cibles data reste à décider.

### La preuve du lag rejouée

Adaptée le matin aux deux messages par commande, elle n'avait pas été relancée. Même charge en messages qu'au 04/12 : 75 commandes/s, soit 150 messages/s, puis une rafale. Résultat OK (`run-20261212T211452Z`) et même conclusion : un lot toutes les 2 s au lieu de 10 fait passer le lag maximal de 1 849 à 538 messages, et le temps au-dessus de 1 000 de 41 % à 0 %. 12 partitions au lieu de 3 ne font pas mieux (585 au maximum) et allongent les lots de 890 à 1 203 ms. Dans chaque configuration, les 17 340 commandes confirmées sont dans la table une fois chacune.

## Mardi 8 décembre

### Lot 5 : le point de départ

Le lot 5 porte sur le feature store et un modèle de recommandation simple. Ce n'est pas une exigence de l'énoncé, mais une initiative de l'équipe, prévue après le premier parcours de commande complet, qui n'existe pas encore. Je garde donc un périmètre limité.

Avant d'écrire du code, j'ai mesuré ce qu'Olist permet. J'ai pris deux coupures, au 1er mars et au 1er juin 2018, avec trois mois de test après chacune :

- seuls 431 clients de test sur 18 577 avaient déjà acheté avant la coupure. Pour presque tout le monde, la seule réponse possible est la liste des produits populaires ;
- 42 à 45 % des cas ne contiennent que des produits jamais vendus avant la coupure. Aucun modèle fondé sur les ventes passées ne peut les trouver ;
- sur une fiche produit, avec 4 recommandations, la cascade co-achat, puis catégorie, puis popularité retrouve un autre produit de la commande dans 9,9 % et 7,9 % des cas, contre 1,0 % et 0,2 % pour les produits les plus populaires. Sans co-achat (catégorie, puis popularité), on obtient 4,9 % et 1,8 %.

Le plan validé : la méthode se prouve sur Olist, le seul historique réel, puis le service portera sur le catalogue AquaSave. Je ne mets pas un produit Olist en correspondance avec un produit AquaSave : ce serait une donnée inventée.

Le point sur l'équipe aujourd'hui. Ameni a ajouté Payments et Orders, avec la Saga, en euros et un produit par commande ; aucun service ne publie encore d'événements dans Kafka. Elle a aussi chargé dans MongoDB un catalogue de démonstration : 24 produits (1001 à 1024), 6 catégories de 4. Ikram n'a pas encore poussé le catalogue GraphQL, la gateway ni l'interface.

### Lot 5, étape E1 : le compte `lake-features` et le feature store Olist

Un neuvième compte MinIO, `lake-features`, lit curated et écrit `consumption/features/*`, ainsi que `consumption/reco/*` pour l'étape suivante. Le secret est dans `.env`, et `.env.example` donne son nom.

Le job `data/features_olist.py` (service `features-olist`) écrit deux tables :

- `consumption/features/olist_products` : une ligne par produit et par instantané, le 1er de chaque mois, soit 25 instantanés d'octobre 2016 à octobre 2018. On y trouve la catégorie, le prix moyen par article arrondi au centavo, le nombre de commandes sur 30, 90 et 365 jours et au total, et la date de première vente ;
- `consumption/features/olist_copurchase` : les paires de produits achetés dans une même commande, rangées dans les deux sens, avec leur nombre de commandes.

Le point clé est de ne jamais voir le futur. Un instantané ne compte que les ventes strictement antérieures à sa date, à 0 h UTC, et un produit n'y apparaît qu'après sa première vente : l'existence même d'un produit est une information datée. La popularité est comptée en commandes distinctes : un client qui prend deux exemplaires compte une fois. J'ai laissé de côté la note des avis : AquaSave n'en a pas, le modèle ne s'en sert pas, et les avis ne sont pas en zone curated.

Le job vérifie six points :

- le dernier instantané contient tous les produits vendus et toutes les lignes (commande, produit) ;
- aucun produit n'apparaît avant sa première vente ;
- les fenêtres sont cohérentes : 30 j ≤ 90 j ≤ 365 j ≤ total ;
- aucun total ne baisse d'un instantané au suivant ;
- toute paire porte sur un produit présent dans l'instantané.

Il tourne en 24 s. Le dernier instantané compte 32 729 produits et 8 108 paires.

La preuve, `data/validation/features/validate.py`, recalcule les deux tables depuis les CSV, en Python pur, avec sa propre copie des règles : ventes, conversion en UTC, centavos, instantanés. Résultat : 339 143 lignes de variables et 76 502 paires, identiques au lake, sans ligne absente, en trop ou différente. La contre-épreuve tourne à chaque run : elle reprend les fonctions du job, mais avec des instantanés calculés le 2 du mois et datés du 1er, donc qui voient un jour de ventes futures. Elle trouve 991 lignes en trop et 8 297 différentes, ainsi que 226 paires en trop et 14 différentes. Enfin, le compte de l'API Dashboard lit les variables et les co-achats d'un produit en 27,3 ms en médiane et 31,6 ms au p95, sur 200 produits tirés au hasard.

Aux deux coupures de l'évaluation, 3 009 produits sur 20 967 et 3 967 sur 26 708 ont au moins un co-achat.

Les 8 tests du job détectent les 8 mutations essayées : instantané qui inclut sa date, fenêtre sans son premier jour, ventes non filtrées, articles comptés au lieu des commandes, prix tronqué, paire d'un produit avec lui-même, instantanés décalés d'un mois, fenêtre de 31 jours. La preuve des droits est rejouée avec les 9 comptes : 396 tentatives, toutes conformes. Une politique élargie à tout consumption pour `lake-features` fait trouver 5 écarts. Le catalogue passe à 33 entrées pour 80 tables, toutes décrites.

Commits : `b740b50`, `d7e084d` et `b69567a`, poussés.

### Lot 5, étape E2 : le modèle et son évaluation face à la popularité

Le job `data/reco_olist.py` (service `reco-olist`, compte `lake-features`) teste trois façons de remplir la fiche d'un produit :

- la popularité, la référence : les produits les plus commandés ;
- la catégorie puis la popularité : les produits populaires de la même catégorie d'abord ;
- la cascade : les produits le plus souvent achetés avec celui-ci, puis la catégorie, puis la popularité.

Le modèle ne lit que l'instantané du feature store à la date de la coupure. La catégorie du produit consulté vient du catalogue : on la connaît même pour un produit qui n'a jamais été vendu. Un produit ne se recommande jamais lui-même, et un produit déjà proposé n'apparaît pas deux fois. Seuls les produits vendus dans la fenêtre de popularité sont proposés par catégorie ou par popularité. « unknown » n'est pas une catégorie : ces produits passent directement à la popularité.

L'évaluation suit le protocole fixé avant le code (décision 83). Un cas, c'est un produit consulté dans une commande d'au moins deux produits, dans les trois mois qui suivent la coupure. Le cas est réussi si l'un des 4 produits proposés fait partie de la même commande. On obtient 1 478 cas à la coupure de mars et 1 360 à celle de juin.

| Réussite à 4 produits | 1er mars 2018 | 1er juin 2018 |
|---|---|---|
| Popularité | 1,8 % (1,3 à 2,6) | 0,5 % (0,2 à 1,1) |
| Catégorie puis popularité | 5,3 % (4,2 à 6,5) | 1,8 % (1,2 à 2,6) |
| Cascade | 10,2 % (8,8 à 11,9) | 7,4 % (6,1 à 8,9) |

Entre parenthèses, l'intervalle de confiance à 95 % (Wilson). Les deux candidats battent la popularité aux deux coupures, sans recouvrement des intervalles. La cascade est donc retenue et servie. Que la catégorie seule batte aussi la popularité compte pour AquaSave : avec une commande à un seul produit, il n'y aura pas de co-achat.

Ce qu'il faut savoir pour lire ces chiffres :

- 668 cas sur 1 478 et 570 sur 1 360 sont inatteignables : les autres produits de la commande n'avaient jamais été vendus avant la coupure. Sur les cas atteignables, la cascade réussit 151 fois sur 810 en mars, soit 18,6 % ;
- à 4 produits, 75 à 76 % des cas de la cascade proposent au moins un produit de la catégorie d'un produit de la commande, contre 36 à 43 % pour la popularité ;
- à 10 produits, la cascade monte à 12,7 % et 9,7 % ;
- la fenêtre de popularité retenue est de 365 jours. La règle la choisit sur la seule première coupure : 27 réussites, contre 18 pour 30 jours et 15 pour 90 jours. L'écart est faible, mais je suis la règle fixée d'avance, sans la changer après avoir vu les résultats. L'exploration avait suggéré 90 jours, mais sur une autre mesure, sans produit consulté.

Le job écrit deux tables dans `consumption/reco` :

- `olist_evaluation`, 12 lignes : 3 modèles, 2 coupures, 4 et 10 produits. On y trouve le taux de réussite, l'intervalle, la catégorie, la couverture, les cas inatteignables et la décision ;
- `olist_recommendations` : les 10 produits recommandés pour chacun des 32 951 produits du catalogue au dernier instantané, avec leur raison (`co_achat`, `categorie`, `populaire`), plus la liste servie sans produit consulté, soit 329 520 lignes.

Il garde aussi la version du feature store qu'il a lue. Le tout prend 42 s.

La preuve, `data/validation/reco/validate.py`, recalcule tout depuis les CSV, en Python pur, avec sa propre copie des règles. Elle vérifie que la fenêtre choisie, les 12 lignes d'évaluation, le modèle servi et les 329 520 recommandations sont identiques. Sa contre-épreuve reprend les fonctions du job avec l'instantané du mois qui suit chaque coupure : le modèle voit alors le premier mois de la période de test. La cascade passe de 10,2 % à 37,3 % en mars, et de 7,4 % à 38,2 % en juin. C'est exactement l'erreur que la règle point-in-time de E1 empêche : avec un mois de fuite, on présenterait un modèle quatre à cinq fois meilleur qu'il n'est.

Les 13 tests du job détectent les 17 mutations essayées. Parmi elles : un produit qui se recommande lui-même, des étapes mélangées, des égalités mal départagées, des produits inactifs proposés, une période de test qui inclut sa date de fin, des commandes non vendues dans les cas, une catégorie inconnue comptée comme une réussite, une réussite comptée à n'importe quel rang, un intervalle à 90 %, la décision prise sur le taux brut ou sur une seule coupure. La suite complète passe à 131 tests, et le catalogue à 35 entrées pour 82 tables.

Commits : `8f7c927`, `f89bd28` et `3df2ab1`, poussés.

### Lot 5, étape E3 : le contrat de `GET /v1/recommendations`

Le contrat est écrit avant le code, dans `data/api/openapi.yaml`, à côté de `/summary` et `/alerts`.

- `product_id` est l'entier du catalogue, comme chez Ameni. Il est facultatif : sans lui, c'est la liste d'un visiteur sans produit consulté.
- `limit` va de 1 à 10, avec 4 par défaut, la taille d'une catégorie AquaSave.
- Un produit sans liste calculée, neuf ou inconnu, reçoit 200 avec les produits populaires et `fallback` à vrai, plutôt qu'un 404 : une fiche toute neuve affiche quand même des produits.
- Seuls des produits actifs du catalogue sont renvoyés, donc au plus `limit` produits.
- Chaque produit porte son rang, sa raison (`co_achat`, `categorie`, `populaire`), sa catégorie, son prix moyen et ses commandes sur la fenêtre, lus dans le feature store. La raison rend chaque recommandation explicable et testable.
- La réponse dit aussi quel modèle est servi, la fenêtre, l'instantané `as_of`, et la table lue avec sa version et son âge.
- Les rôles sont ceux de `/summary` : admin, catalog_manager, analyst et logistics. `service_account` reçoit 403, puisqu'aucun service n'en a besoin.

Les modèles Pydantic sont dans `data/api/app/schemas/recommendations.py`, et `test_contract.py` vérifie qu'ils ont les mêmes champs que le contrat. Le test qui exige que chaque route du contrat soit servie échoue, comme prévu, tant que la route n'existe pas : c'est l'étape E4. Je n'ai pas pu passer un validateur OpenAPI : depuis les conteneurs, PyPI échoue sur un certificat SSL.

### Lot 5, étape E4 : la route dans l'API Dashboard

La route lit trois tables de consumption, la seule zone que le compte `lake-api` peut lire :

- les listes de recommandations ;
- les variables du feature store, au même instantané ;
- le statut des produits du catalogue.

Ce seront les tables AquaSave de l'étape E6 (`consumption/reco/aquasave_recommendations`, `consumption/features/aquasave_products` et `consumption/reco/aquasave_catalog`), et leurs chemins se changent par variable d'environnement. Tant qu'elles n'existent pas, la route répond 503, comme le taux de rupture aujourd'hui. Je l'ai vérifié sur la vraie pile : 503 avec un rôle autorisé, 403 pour `service_account`, 401 sans jeton, et `/summary` répond toujours.

Le fonctionnement :

- la route prend le dernier instantané de la table des listes, puis la liste du produit consulté ;
- si ce produit n'a pas de liste, elle prend la liste sans produit consulté, avec `fallback` à vrai ;
- elle écarte les produits qui ne sont pas actifs dans le catalogue au moment de servir, garde les `limit` premiers et les renumérote ;
- un produit absent du catalogue n'est pas servi : en cas de doute, on refuse ;
- la catégorie, le prix moyen et les commandes sur la fenêtre viennent du feature store, au même instantané que la liste.

Les 20 nouveaux tests tournent sur des tables Delta locales. Ils couvrent la liste d'un produit sans ses produits inactifs, les variables du bon instantané, le repli pour un produit absent ou inconnu, `limit`, la source, les rôles (401, 403, 200), les paramètres hors bornes (422), et le 503 pour chacune des trois tables manquantes ou une table vide. Un nouveau test de contrat compare les bornes et les valeurs par défaut des paramètres du contrat avec celles que FastAPI sert, pour les trois routes. Les 10 mutations essayées sont détectées : produits inactifs servis, ancien instantané lu, autre instantané des variables, mauvaise fenêtre, pas de repli, rang du calcul au lieu de la position servie, `limit` jusqu'à 20, 10 produits par défaut, `service_account` accepté, statut non vérifié.

Deux corrections en route. Une mutation a d'abord survécu, parce que le jeu de test écrivait l'ancien instantané en premier : le bon passait par chance. Il est maintenant écrit en dernier. J'avais aussi converti la liste d'identifiants au type de chaque colonne, en pensant qu'Arrow ne le faisait pas. Un essai montre qu'il le fait, même pour une liste vide ou un autre type entier : j'ai retiré cette conversion. Les tests gardent des identifiants `int64` d'un côté et `int32` de l'autre, comme Spark peut les écrire. L'API passe à 54 tests.

Commits : `6be9e96` (le contrat), `cfb724c` (la route) et `7cdf074`, poussés. Le contrat est commité avant la route, et ce premier commit garde un test rouge jusqu'au second.

### Lot 5, étape E5 : l'ADR-006

`docs/adr/ADR-006-feature-store-recommandation.md` reprend le lot sur le modèle de l'ADR-005 :

- le contexte : AquaSave sans historique, Olist comme seul historique réel, et pourquoi aucun produit n'est mis en correspondance ;
- les options : Feast, des tables Delta par instantané ou un calcul à la demande pour le feature store ; popularité, catégorie, cascade, ALS ou embeddings pour le modèle ; le batch ; l'emplacement de la route ;
- la décision et le protocole d'évaluation fixé d'avance ;
- les mesures des preuves E1, E2 et E4 ;
- ce que l'on accepte, le compromis BASE entre le catalogue et les listes, et les évolutions possibles.

En relisant les chiffres, j'ai corrigé une formule : avec un mois de fuite, le modèle paraîtrait quatre à cinq fois meilleur qu'il n'est (37,3 % contre 10,2 %, et 38,2 % contre 7,4 %), et non « presque quatre fois ».

## Vendredi 4 décembre

### Lot 4, étape D6a : un compte MinIO par étape du pipeline

Jusqu'ici, tous les jobs et l'API se connectaient à MinIO avec le compte root. Choix retenus : un compte par étape du pipeline plutôt qu'un par job, le bucket `checkpoints` ouvert en entier aux jobs, et un compte `analyst` pour montrer un refus sur raw.

Huit comptes, avec leurs politiques dans `data/minio/policies/` : `lake-ingest` (raw), `lake-staging` (lit raw, écrit staging et le rapport de qualité), `lake-curated` (lit staging, écrit curated et le KPI Olist), `lake-streaming` (les deux tables des flux), `lake-api` (lit consumption), `lake-exporter` (lit les checkpoints), `lake-maintenance` (compaction, catalogue, purge) et `analyst` (lit curated et consumption). `minio-init` les crée à chaque démarrage, et une deuxième exécution ne change rien. Les services lisent maintenant `MINIO_ACCESS_KEY` et `MINIO_SECRET_KEY`. Les secrets sont dans `.env`, et `.env.example` donne les noms. Le compte root ne sert plus qu'à `minio-init`.

Deux ajustements en chemin. Un compte qui écrit une table Delta doit aussi la lire, pour son journal : « écrit raw » veut donc dire « lit et écrit raw ». Et les preuves qui tournaient avec le compte des flux écrivent leurs tables dans `consumption/preuve-*` : j'ai ouvert ce préfixe à `lake-streaming`, ainsi que `t09`. Le contrôle de la preuve A1 à A3 lisait raw et staging avec le compte des flux. Il passe maintenant par le service `stage-events`, dont le compte a ces deux lectures.

La preuve, `data/validation/lake-acces/validate.py`, se lance depuis l'hôte, sans Kafka. Pour chaque compte et un chemin de chaque table, elle tente de lire un objet témoin posé par root, d'écrire le sien puis de le supprimer. Elle compare le résultat à un tableau des droits écrit dans le script, indépendamment des politiques. Elle vérifie aussi :

- l'accès sans compte ;
- la configuration du compose : quel service reçoit quel compte, et aucun ne reçoit root ;
- deux usages réels : l'API lit son KPI avec `deltalake`, et un job Spark écrit une table Delta.

Résultat : 304 tentatives, toutes conformes. Sans compte, liste, lecture et écriture répondent 403. L'API lit 117 lignes de son KPI et se voit refuser `raw/kafka_events`. Le job des flux écrit 3 lignes en consumption et se voit refuser curated. Aucun objet témoin ne reste dans le lake. La contre-épreuve donne l'écriture sur consumption à `lake-api` : la preuve trouve 5 écarts, un par table de consumption.

Avec les comptes restreints, toute la chaîne batch repasse sans un seul refus : `load-olist`, `stage-olist`, `quality-olist`, `curate-olist`, `build-catalog` et `compact-lake`.

Pour les preuves qui ont besoin de Kafka, je n'ai pas arrêté les conteneurs de l'autre projet cette fois. Un fichier compose complémentaire, gardé hors du dépôt, publie notre broker sur le port 19094 de l'hôte, et les preuves passent par le réseau interne. La preuve des alertes et celle de l'API repassent. Pour les alertes, le seuil a été franchi pendant l'arrêt du job, et l'alerte est partie 28,8 s après, au premier lot qui suit la relance.

**La preuve A1 à A3 a échoué une fois, sans lien avec les comptes.** Le job des KPI a été tué juste après avoir validé son lot 5, avant d'avoir écrit sa ligne de journal : 1 095 rejets comptés pour 1 101 en quarantaine, soit les 6 rejets de ce lot. C'est la limite que j'avais notée à l'étape D5, et la fenêtre n'est pas si courte. La preuve lit maintenant dans le checkpoint du job les offsets de chaque lot validé, compte les rejets de référence dans chaque intervalle, et compare chaque lot journalisé à ce compte. Un lot validé mais non journalisé est signalé à part. Relancée, elle passe : 111 705 messages, raw identique à Kafka, 103 450 `event_id` en staging, 1 270 messages en quarantaine, et 11 lots du KPI identiques à la référence, pour 1 252 rejets.

Entre deux runs, le PC s'est mis en veille pendant 8 heures malgré le blocage de la veille, puis Docker Desktop s'est arrêté. Le premier run des alertes a échoué sur le rattrapage pour cette raison, et je l'ai relancé.

### Lot 4, étape D6b : ce qui peut être exposé, et combien de temps on garde

Chaque entrée du catalogue dit maintenant son exposition et sa durée de conservation, et `build-catalog` échoue si l'une manque.

- Raw et staging sont internes et jamais exposés. Curated est réservée à l'équipe data, consumption est exposable.
- Les événements bruts et la quarantaine sont gardés 30 jours, parce qu'ils contiennent les messages en clair. Le staging des événements est gardé 1 an.
- Olist et les agrégats sont gardés sans limite.

`purge-lake` (`data/purge_lake.py`) lit ces règles dans le catalogue et supprime les lignes trop anciennes. Il ne fait pas de commit quand il n'y a rien à supprimer. Comme un seul écrivain est sûr par table sur S3, il refuse une table qui a reçu un commit dans les 2 dernières minutes : on arrête d'abord les flux, et ils reprennent sur leur checkpoint. Sur le vrai lake, il passe sur les trois tables concernées et ne trouve encore rien d'assez ancien.

La preuve, `data/validation/conservation/validate.py`, écrit 61 jours d'événements au format de raw, 20 par jour, avec une adresse e-mail fictive dans chaque message. Elle les purge à 30 jours avec la même fonction, puis passe `VACUUM` sans délai, sur cette table seulement. Les 600 lignes de plus de 30 jours sont supprimées, et les 620 autres gardées. Avant `VACUUM`, les 600 e-mails restent lisibles en relisant la version d'avant la purge. Après, les fichiers des 30 jours purgés sont effacés, et seulement eux, et cette version n'est plus lisible. C'est le point à retenir pour les données personnelles : un `DELETE` seul ne fait rien disparaître du disque.

**Une première version qui passait à tort.** Pour vérifier que l'ancienne version n'était plus lisible, je faisais un `count()`. Il répondait quand même après le `VACUUM` : Delta sert le nombre de lignes à partir des statistiques de son journal, sans ouvrir les fichiers. La preuve lit donc vraiment le contenu des messages et compte les e-mails.

### Lot 4, étape D6c : objectifs de latence, de débit et de capacité

`data/validation/objectifs/validate.py` reprend le dernier run réussi de chaque preuve et mesure la capacité du lake pendant le run. Il compare 9 objectifs :

- ceux de l'énoncé pour la latence, la fraîcheur, l'API, l'alerte et la reprise ;
- trois objectifs d'équipe : tenir 50 événements/s, rattraper un retard à au moins 10 fois ce débit, et garder la conservation prévue sous la moitié du disque libre à 5 événements/s en moyenne.

Résultat : 7 sur 9. Les deux manqués :

- 6,4 s de latence pour 5 s ;
- 40,7 s de reprise après une minute de panne à 50/s, pour 30 s. La reprise de T09, après 20 s de panne à 25/s, tient en 23,8 s.

Le rattrapage atteint 1 057 messages/s pour 500 visés. Il était de 1 516 au run précédent, sur un historique plus court. Un événement prend 140 octets en raw et 129 en staging. La conservation prévue demande donc 21 Go à 5 événements/s, et le disque de la démo tiendrait environ 114 événements/s en moyenne. Ces chiffres sont tirés de nos petits volumes, d'où la marge de moitié.

### Lot 4, étape D7 : ADR-003 et ADR-005

Deux ADR dans `docs/adr/`, à relire en équipe :

- **ADR-003, MinIO, Delta Lake et les quatre zones :** les options étudiées, le rôle de chaque zone et le moment où une donnée passe à la suivante, puis la gouvernance (catalogue, qualité, versions), les droits, l'exposition et la conservation. Il se termine par les mesures, les simplifications assumées et le compromis CAP/BASE.
- **ADR-005, Kafka et Spark Structured Streaming :** l'adéquation du streaming à chaque rôle, et pourquoi pas de flux pour l'analyste et le gestionnaire du catalogue. Il compare les options, puis décrit les jobs, les fenêtres, le watermark et la sémantique de traitement de bout en bout. Viennent ensuite les mesures, dont les deux cibles manquées, et les compromis.

### Lot 4, complément : l'effet d'un réglage sur le lag

L'énoncé demande de montrer qu'une optimisation fait bouger le lag, avec l'exemple « plus de partitions → moins de lag ». Pour changer le nombre de partitions sans toucher à `orders.events`, le job des KPI et le producteur acceptent maintenant un autre topic (`ORDERS_TOPIC` et `--topic`). Chaque configuration lit son propre topic, créé pour le run puis supprimé.

La preuve, `data/validation/lag/validate.py`, compare trois réglages du job :

- 3 partitions et un lot toutes les 10 s, l'ancien réglage ;
- 3 partitions et un lot toutes les 2 s, le réglage actuel ;
- 12 partitions et un lot toutes les 2 s.

Pour chacun : un échauffement, 12 000 commandes à 150/s avec 5 % de doublons, puis une rafale de 60 000 commandes d'un coup. Un petit sondeur mesure le lag toutes les 0,5 s avec les fonctions de `data-exporter`. À la fin, la table est relue avec le compte de l'API : chaque commande doit être comptée une fois. Deux runs, avec les mêmes conclusions :

| Sous charge soutenue, run 1 / run 2 | 10 s, 3 partitions | 2 s, 3 partitions | 2 s, 12 partitions |
|---|---|---|---|
| Lag maximal | 1 974 / 2 056 | 1 024 / 860 | 844 / 976 |
| Lag médian | 997 / 1 006 | 433 / 439 | 460 / 546 |
| Temps au-dessus de 1 000 | 48 % / 54 % | 1 % / 0 % | 0 % / 0 % |
| Retour à 0 après l'envoi | 9,0 s / 9,0 s | 2,5 s / 2,5 s | 3,5 s / 3,5 s |
| Durée médiane d'un lot | 1,9 s / 1,8 s | 1,6 s / 1,8 s | 2,0 s / 2,4 s |

Les 72 300 commandes sont comptées exactement dans les six tables. Ces tables de preuve ont leur entrée dans le catalogue, et `build-catalog` passe avec 31 entrées et 78 tables.

Le levier qui marche, c'est l'intervalle entre deux lots. Le lag suit à peu près le débit multiplié par l'intervalle plus la durée d'un lot : 150 × (10 + 1,8), soit environ 1 800 messages au pire, contre 150 × (2 + 1,8), soit environ 570 en régime. Les pics vers 900 à 1 000 viennent des lots plus lents, quand Delta écrit le checkpoint de son journal toutes les 10 écritures.

Plus de partitions ne réduit pas le lag, et l'augmente même un peu : le lag médian passe de 433 à 460, puis de 439 à 546, et les lots s'allongent de 20 à 30 %. Le détail des lots l'explique. Un lot de 300 messages prend déjà 1,6 à 1,8 s, un lot de 60 000 en prend 2,5 à 3,6 : presque tout le temps d'un lot est fixe (écriture Delta sur MinIO, état de la fenêtre et de la déduplication, planification). Les partitions accélèrent seulement la lecture de Kafka, qui n'est pas le goulot, et ajoutent des tâches. Le job regroupe d'ailleurs sur 3 partitions de shuffle, quel que soit le topic. Elles serviraient avec plusieurs consommateurs en parallèle, ou un traitement bien plus lourd par message. Je garde donc 3 partitions.

En explorant, j'ai aussi mesuré le levier noté à l'étape D3 : garder le lot en cache pour que le test « lot vide » ne le calcule pas deux fois. Pour une rafale de 60 000, le lot passe de 3,3 à 3,2 s avec 3 partitions, et de 3,9 à 3,7 s avec 12. Spark réutilise déjà l'étape la plus coûteuse, donc je ne le garde pas.

Une première version de l'exploration est restée bloquée. Elle attendait le lot 1 sur un topic vide, alors que Spark ne déclenche pas de lot sans données. Elle attend maintenant le lot 0.

## Jeudi 3 décembre

### Lot 4, étape D2 : les alertes, en commençant par le pic de commandes

Choix validés : un job Spark dédié, seul écrivain de la table des alertes ; un seuil fixe et réglable (`ORDER_PEAK_PER_MINUTE`, 900 commandes par minute par défaut) ; une alerte qui part dès que le seuil est franchi, puis mise à jour tant que la minute se remplit ; et une route qui renvoie par défaut les dernières 24 heures.

Le job `data/alerts.py` (service `spark-alerts`) lit `orders.events` avec les mêmes fonctions que le job des KPI : même contrôle des événements, même déduplication, même fenêtre d'une minute. Le nombre de commandes d'une alerte est donc calculé exactement comme le KPI. Il garde les minutes qui dépassent le seuil et les écrit dans `consumption/alerts` par un `MERGE` sur un identifiant fait du type et de la minute (`pic_commandes:2026-12-03T09:32Z`). Il y a une seule alerte par minute : sa valeur est mise à jour, et sa date de détection reste celle du premier dépassement. Comme pour le KPI, le numéro de lot fait ignorer à Delta un lot rejoué. J'ai fait un job à part plutôt que d'ajouter ce calcul au job des KPI : les alertes de paiement et de stock viendront dans ce même job, qui restera le seul à écrire dans la table. Cela coûte une JVM de plus et une deuxième lecture du topic.

Dans l'API, la route `GET /v1/dashboard/alerts` renvoie les alertes les plus récentes d'abord, avec les paramètres `since` et `limit` (50 par défaut, 500 au maximum), et la fraîcheur de la table. Les droits sont les mêmes que pour `summary`. J'ai renommé `OrdersSource` en `TableSource` dans le contrat et dans les modèles, puisque la même description de source sert maintenant aux deux routes. La table et la preuve sont ajoutées au catalogue.

En testant le job sur un vrai flux, mon test a d'abord vu un troisième lot que je n'attendais pas. C'est un lot sans données que Spark déclenche pour faire avancer le watermark. Le job n'écrit rien dans ce cas, c'est le test qui l'enregistrait à tort.

Avant de pouvoir lancer ces tests, Docker s'est bloqué : les nouveaux conteneurs restaient à l'état « Created ». Un simple redémarrage de Docker Desktop n'a pas suffi. Il a fallu arrêter WSL (`wsl --shutdown`) puis relancer Docker.

La preuve, `data/validation/alerts/validate.py`, se lance depuis l'hôte comme T09. Elle envoie 3 minutes de trafic normal (5 commandes par seconde), puis 90 secondes de pic (25 par seconde), avec 5 % de doublons. Elle tue le job 30 secondes après le début du pic, le relance 10 secondes plus tard, puis compare la table à une relecture de Kafka :

- pendant le trafic normal (202 à 300 commandes par minute), aucune alerte ;
- la minute de 9 h 31 monte à 879 commandes, juste sous le seuil : pas d'alerte, comme prévu ;
- la minute de 9 h 32 monte à 1 469 commandes : une seule alerte, avec exactement cette valeur, malgré l'arrêt brutal ;
- l'API sert les mêmes alertes que la table ;
- Spark a détecté le dépassement 5,1 secondes après le moment où le seuil a été franchi, et l'alerte était visible dans l'API 9 secondes après.

Le vrai service `spark-alerts` a ensuite relu tout l'historique du topic. Il a retrouvé les pics des runs T09 du 30 novembre et du 1er décembre (jusqu'à 1 500 commandes par minute) et celui de la preuve. L'API les sert tous.

### Lot 4, étape D3 : le délai entre l'événement et le KPI

Choix validés : mesurer le délai jusqu'à l'API, pas seulement jusqu'à la table ; comparer un lot toutes les 10 s et toutes les 2 s ; utiliser un job des KPI et une API dédiés à la mesure, pour ne pas toucher aux vraies tables ; juger le résultat sur les cibles de l'énoncé (p95 < 5 s pour la logistique, fraîcheur < 60 s pour l'analyse, lag < 1 000 messages).

La preuve, `data/validation/streaming/validate.py`, se lance depuis l'hôte comme T09. Pour chaque intervalle, elle démarre un job des KPI sur une table à part, une API qui lit cette table et un petit conteneur qui interroge l'API toutes les 0,5 s. Elle envoie ensuite 2 400 commandes à 20 par seconde, avec 5 % de doublons. Pour le calcul, elle relit Kafka : la k-ième commande est visible dès que l'API affiche au moins k commandes. Son délai est l'heure de ce sondage moins son heure d'événement.

**Première mesure, avec le `MERGE` : bien loin de la cible.** Le p95 était de 28,8 s avec un lot toutes les 10 s, et de 13,0 s toutes les 2 s. Un lot durait 4 à 5 s en médiane, pour une ou deux lignes à écrire. C'était le vrai problème : à 2 s d'intervalle, les lots s'enchaînaient sans pause.

**Le diagnostic.** J'ai ajouté au journal de chaque lot le détail de sa durée, étape par étape (`detail=` dans `ProgressLog`). Presque tout le temps passait dans l'écriture (`addBatch`, 2,7 à 3,7 s) : 0,5 à 0,7 s pour le test « lot vide », et 1,9 à 3,1 s pour le `MERGE`. Deux hypothèses se sont révélées fausses :

- je pensais que le lot était recalculé plusieurs fois. En le calculant une seule fois avant le `MERGE`, celui-ci prenait encore 3,3 à 5,1 s ;
- j'ai coupé la compaction automatique : aucun gain.

Dans le `MERGE`, les tâches Spark ne font qu'environ 2,2 s, dont une écriture de 1,45 s. Le reste, environ 2 s, se passe côté driver : Delta relit le journal et les fichiers concernés, réécrit le fichier qui contient la minute, puis valide le commit sur MinIO. Sur du stockage objet, c'est cher pour une ligne.

**Le levier : un simple ajout à la place du `MERGE`.** En mode `update`, Spark envoie à chaque lot la valeur complète des minutes qui ont bougé. J'ajoute donc ces lignes à la table, avec `updated_at`, sans rien réécrire. Les lecteurs prennent ensuite le maximum de chaque minute : une minute ne fait que croître, puisque les doublons sont retirés avant le calcul. L'idempotence reste la même : chaque ajout porte le numéro du lot (`txnAppId` et `txnVersion` en options d'écriture), et Delta ignore un lot déjà écrit. Résultat : l'écriture tombe à 0,23 à 0,37 s, et un lot complet à environ 1 s. Toutes les 10 écritures, Delta écrit un checkpoint de son journal, et ce lot-là prend environ 3 s.

Ce changement touche tous ceux qui lisent la table. L'API (`lake.py`) regroupe par minute et prend le maximum, comme T09 (`current_windows` dans `stream_orders.py`), la preuve de l'API et le catalogue, dont la clé devient `window_start` plus `updated_at`. Un test vérifie que l'API compte une minute mise à jour deux fois une seule fois, avec sa dernière valeur.

**Un biais dans ma mesure.** Le producteur de test date ses commandes avant de se connecter à Kafka. J'ai mesuré un écart médian de 3,2 à 3,9 s entre l'heure d'événement et l'envoi réel. Ce délai ne vient pas du pipeline. La preuve mesure donc aussi le délai depuis l'heure d'envoi dans Kafka (l'horodatage du message), et c'est celui-là qui est comparé à la cible.

Résultat final, avec l'ajout (run `run-20261203T124923Z`) :

| | Lot toutes les 10 s | Lot toutes les 2 s |
|---|---|---|
| Événement → API, p50 / p95 | 11,0 s / 17,3 s | 7,0 s / 10,1 s |
| Envoi Kafka → API, p50 / p95 | 7,4 s / 11,8 s | 3,6 s / 6,4 s |
| Durée d'un lot, médiane | 2,2 s | 2,1 s |
| Lag maximal | 290 | 234 |
| Commits Delta | 14 | 53 |
| Fichiers à la fin | 16 | 5 (une compaction) |

Avant/après sur le p95 depuis l'heure d'événement : de 28,8 à 17,3 s à 10 s d'intervalle, et de 13,0 à 10,1 s à 2 s. La fraîcheur et le lag sont dans les cibles dans tous les cas, et toutes les commandes de Kafka sont vues par l'API. La cible de 5 s n'est pas atteinte : on est à 6,4 s au mieux.

J'ai passé le job des KPI à un lot toutes les 2 s par défaut (`ORDERS_TRIGGER_SECONDS`). Le délai est presque divisé par deux, pour environ quatre fois plus de commits, que la compaction automatique absorbe. Je m'arrête là pour l'instant. Il reste des leviers, notés pour plus tard : éviter que le test « lot vide » calcule le lot une deuxième fois (environ 0,5 s par lot), descendre à un lot par seconde, et refaire la mesure sur une machine moins chargée (le cluster kind tournait à côté).

J'ai relancé T09 avec l'ajout (`run-20261203T125605Z`), encore avec un lot toutes les 10 s : 3 000 commandes sur 3 000, le même chiffre d'affaires (76 608 690 centimes), aucun doublon, 10 lots écrits pour 10 numéros distincts, reprise en 23,8 s, lag maximal de 1 423 messages. La reprise est un peu plus lente que le 30 novembre (19,6 s), mais la machine était plus chargée.

Trois mutations ont été détectées : une somme au lieu du maximum dans `current_windows` (2 tests en échec), l'option `txnVersion` retirée (4 en échec), et une somme dans l'API (1 en échec).

Pour lancer cette preuve, j'ai dû arrêter trois conteneurs Kafka d'un autre projet qui occupaient le port 9094.

### Lot 4, étape D4 : les métriques pour Prometheus

Choix validés : le lag est calculé par un petit exporteur qui lit les checkpoints des jobs ; les jobs publient leurs propres métriques avec `prometheus-client`, depuis `ProgressLog` ; les noms commencent par `market_`, à proposer à l'équipe ; la configuration et les règles d'alerte sont rangées dans `data/prometheus/`, et un Prometheus temporaire sert à la preuve. Le dossier `observability/` reste à Ikram.

**Le lag.** Spark ne passe pas par un groupe de consommateurs Kafka : il garde ses offsets dans son checkpoint. Le lag habituel, celui d'un groupe, ne voit donc rien. `data/exporter.py` (service `data-exporter`) lit pour chaque job le dernier lot validé dans `commits/`, puis les offsets de ce lot dans `offsets/`, et les compare à la fin de chaque partition dans Kafka. Il y avait deux pièges. Les fichiers se trient par nom (`99` arrive après `100`), il faut donc prendre le plus grand numéro. Et un lot présent dans `offsets/` est seulement planifié : c'est `commits/` qui dit qu'il a été écrit. L'avantage de cette méthode, c'est que le lag reste mesuré quand le job est arrêté, c'est-à-dire justement quand il compte. L'exporteur publie aussi le nombre de messages par partition (`market_kafka_messages_total`, d'où on tire le débit), l'état de Kafka et l'heure du dernier checkpoint de chaque job.

**Les jobs.** `ProgressLog` alimente maintenant cinq métriques en plus du log : messages lus, rejetés et en retard, durée des lots (un histogramme) et heure du dernier lot. Chaque job les publie sur le port 9108. Le libellé s'appelle `stream` et non `job`, parce que Prometheus ajoute déjà son propre libellé `job`.

**L'API.** Un middleware compte les appels et mesure leur durée par méthode, route et code de réponse. La route est comptée par son modèle (`/v1/dashboard/summary`), pas par l'URL réelle, pour ne pas créer une série par paramètre ; une route inconnue est comptée sous « autre ». `/metrics` n'est pas compté et ne demande pas de jeton : c'est Prometheus qui l'appelle, depuis le réseau interne. Cette route publie aussi l'âge du KPI (`market_kpi_age_seconds`), relu à chaque collecte.

**Les alertes.** `data/prometheus/alerts.yml` en définit trois : un service data qui ne répond plus (`DataServiceDown`), Kafka injoignable, et un lag de plus de 1 000 messages pendant 15 s (`KafkaLagHigh`). `DataServiceDown` part sans délai d'attente : avec une collecte toutes les 5 s, attendre une deuxième collecte ratée dépasserait la cible de 10 s. La contrepartie, c'est qu'une seule collecte ratée suffit à la déclencher.

En écrivant les tests, une mutation a survécu : remplacer par 200 le code 500 que le middleware note par défaut. Une erreur non gérée aurait alors été comptée comme un succès. J'ai ajouté un test qui fait planter la route et vérifie qu'un 500 est bien compté. Au final, 11 mutations sur 11 sont détectées : lecture des checkpoints, calcul du lag, état de Kafka, compteurs du job, route et âge du KPI dans l'API.

La preuve, `data/validation/metriques/validate.py`, se lance depuis l'hôte. Elle démarre Kafka, MinIO, le job des KPI, l'exporteur et l'API, puis un Prometheus temporaire avec `data/prometheus/`. Elle envoie 6 000 commandes à 50 par seconde, tue le job des KPI au bout de 30 s, le laisse arrêté 60 s, puis le relance. Résultat (run `run-20261203T211820Z`) :

- les 12 métriques attendues sont collectées ;
- l'exporteur compte exactement les messages présents dans Kafka (76 235), et Prometheus mesure un débit de 50,1 messages par seconde ;
- les 5 appels sans jeton sont comptés en 401 par l'API ;
- l'alerte `DataServiceDown` part 8,9 s après l'arrêt du job, sous la cible de 10 s ;
- pendant la panne, le lag monte jusqu'à 3 035 messages et `KafkaLagHigh` part au bout de 34 s ;
- après la relance, Prometheus collecte de nouveau le job au bout de 12,7 s, le lag retombe à 0 en 40,7 s et les deux alertes sont levées ;
- après la reprise, le KPI a 12 s d'âge.

Le p95 de la durée d'un lot ressort à 8,5 s, mais il est calculé sur les 2 dernières minutes, qui contiennent le gros lot de rattrapage d'après la relance. En régime normal, à 50 commandes par seconde, un lot prend 3 à 4 s, contre environ 2 s à 20 par seconde lors de l'étape D3. Avec un lot toutes les 2 s, le job enchaîne donc ses lots sans pause à ce débit.

Le premier essai a échoué pour une raison toute bête : le PC s'est mis en veille en pleine panne simulée et ne s'est réveillé que deux heures plus tard. Les journaux des conteneurs sautaient de 19 h 01 à 21 h 16, et le journal système de Windows confirmait la mise en veille. J'ai relancé la preuve en empêchant la mise en veille, et j'ai encore dû arrêter les trois conteneurs Kafka de l'autre projet pour libérer le port 9094.

Les 106 tests de la partie Spark et les 34 tests de l'API passent.

### Lot 4, étape D5 : rejouer A1 à A3 devant le jury

Les contrôles des étapes A1 à A3 avaient été faits à la main. Il fallait pouvoir les rejouer avec une seule commande. Choix validés : des tables et des checkpoints propres à chaque run, comme pour T09 ; une référence calculée en relisant Kafka, avec la même fonction `event_errors` que le staging ; les rejets du KPI lus dans les logs du job ; et un script hôte qui pilote, avec un script de contrôle monté dans l'image `market-data`.

La preuve, `data/validation/raw-staging/validate.py`, démarre les trois jobs (raw, staging, KPI) sur des tables à part. Ils relisent tout l'historique des topics, environ 90 000 messages, ce qui leur prend une minute. Elle envoie ensuite 3 000 commandes à 50 par seconde, avec 10 % de doublons et 5 % de messages cassés, plus 2 messages non UTF-8 dans `web.events`. Chaque job est tué à un moment différent de l'envoi, puis relancé 10 s plus tard. Pour finir, `check.py` relit Kafka message par message et compare le résultat aux trois tables.

Ce que la référence ne vérifie pas : elle applique les mêmes règles que le staging, donc elle ne dit rien de la justesse de ces règles. Ce sont les tests unitaires qui la couvrent. La preuve vérifie que le pipeline ne perd, ne double et ne mélange aucun message.

**Une première version trop indulgente.** Pour vérifier que la preuve sait échouer, j'ai coupé la déduplication du staging entre les lots (le `MERGE` insère tout). La preuve passait quand même. En effet, les doublons du producteur arrivent dans le même lot que l'original, où un `dropDuplicates` les retire, et un lot rejoué après un arrêt est déjà protégé par le numéro de lot. La déduplication sans limite de temps, qui est tout l'intérêt du staging, n'était jamais mise à l'épreuve. J'ai ajouté un rejeu : après l'envoi, 300 messages déjà envoyés sont renvoyés à l'identique, comme le ferait un producteur qui réessaie. Ils tombent forcément dans un autre lot que l'original.

Résultat (run `run-20261203T215658Z`), sur 90 221 messages dans Kafka, dont 3 721 ajoutés pendant le run (157 invalides et 300 rejoués) :

- A1 : 90 221 lignes en raw, aucune absente, en trop ou en double, et un contenu identique octet pour octet, vérifié par empreinte. Les 2 messages non UTF-8 sont gardés tels quels ;
- A2 : 85 150 lignes en staging, exactement les `event_id` valides, une fois chacun, et 4 417 doublons écartés. La quarantaine contient exactement les 654 messages invalides, avec les mêmes motifs que la référence. Le bilan tombe juste : 85 150 + 654 + 4 417 = 90 221 ;
- A3 : le job des KPI a compté 644 rejets, autant que de messages de `orders.events` en quarantaine ;
- après la fin de l'envoi, les trois jobs ont tout rattrapé en 32,5 s.

Les deux contre-épreuves font bien échouer la preuve :

- **staging sans déduplication entre les lots** : 88 409 lignes pour 88 150 `event_id`. Les 259 copies valides du rejeu sont passées, et le bilan ne tombe plus juste ;
- **checkpoint du job raw perdu à la relance** : le job relit tout, et la zone raw contient 94 404 doublons. Le staging les absorbe pour les événements valides grâce à sa déduplication, mais la quarantaine double (1 790 lignes pour 961 invalides), et les rejets du KPI ne correspondent plus.

J'ai ajouté les tables de preuve au catalogue de données (4 motifs). `build-catalog` trouve 60 tables Delta, toutes décrites.

Une limite à connaître : si le job des KPI est tué juste après avoir validé un lot, mais avant d'avoir écrit sa ligne de progression, ce lot n'est jamais journalisé et ses rejets manquent au compte. La fenêtre est très courte, et cela ne s'est pas produit sur les trois runs.

Comme pour D4, j'ai dû arrêter les trois conteneurs Kafka de l'autre projet pendant les runs.

## Mercredi 2 décembre

### Lot 3, étape C3 : time travel et compaction

Choix validés : le time travel se démontre sur la vraie table du KPI Olist, une règle automatique décide quelles tables compacter, et on garde la rétention par défaut de Delta.

**Les petits fichiers venaient d'abord de mes jobs batch.** En relisant le catalogue, j'ai vu que `consumption/data_catalog` avait 23 fichiers pour 23 lignes. `createDataFrame` répartit les lignes sur autant de partitions que de cœurs, et chaque partition donne un fichier. L'historique Delta le confirme : 24 fichiers par écriture pour le rapport de qualité et le catalogue, 10 pour le bilan du staging. J'ai ajouté un `coalesce(1)` aux trois endroits. Après relance, chaque écriture ne donne plus qu'un fichier. Ce cas ne relève pas de la compaction : il fallait corriger la cause.

**La compaction (`data/compact_lake.py`).** Le job parcourt toutes les tables Delta du lake. Il compacte celles qui ont au moins 10 fichiers d'une taille moyenne inférieure à 32 Mo. Les tables Olist, réécrites en 3 fichiers de quelques Mo, ne sont pas touchées. Pour la mesure, il compare deux versions de la même table, celle d'avant `OPTIMIZE` et celle que `OPTIMIZE` a créée. Ce sont exactement les mêmes données, mais découpées différemment. La comparaison reste juste même si la table a bougé entre-temps. Le job vérifie que le contenu est identique avec une empreinte de toutes les lignes. Il mesure le temps d'une lecture complète : une lecture de chauffe, puis la médiane de 3 lectures. Il passe ensuite `VACUUM` sur toutes les tables. Le rapport sort dans `data/validation/compaction/run-<horodatage>/`. Le job se lance avec `docker compose run --rm compact-lake`.

Pour la mesure, j'ai fait tourner la pile streaming avec 12 000 commandes envoyées en 20 minutes. Pendant la compaction, 3 000 autres arrivaient :

| Table | Fichiers | Taille moyenne | Lecture complète |
|---|---|---|---|
| `raw/kafka_events` | 148 → 4 | 24 Ko → 784 Ko | 3 063 → 1 497 ms |
| `staging/events` | 46 → 1 | 63 Ko → 2,7 Mo | 1 433 → 601 ms |
| `consumption/olist_quality` | 49 → 1 | 2,4 Ko → 4,3 Ko | 2 117 → 656 ms |
| `staging/olist/_bilan` | 19 → 1 | 4,2 Ko → 5,5 Ko | 1 252 → 432 ms |

Le contenu est identique pour les quatre tables. `raw/kafka_events` garde 4 fichiers parce que la compaction se fait par partition (topic et jour).

J'avais un doute sur `staging/events`. Le flux y fait un `MERGE` à chaque lot, et un `MERGE` peut entrer en conflit avec une compaction qui réécrit les mêmes fichiers. J'ai prévu une nouvelle tentative dans le job, et j'ai vérifié l'effet sur les flux. Résultat : aucun conflit, aucun redémarrage des trois conteneurs de streaming. Après coup, il y a 25 094 messages dans Kafka et 25 094 en raw, sans doublon. Staging contient 23 800 événements, tous distincts, et la quarantaine 74. L'écart de 1 220 correspond exactement aux doublons envoyés exprès par les producteurs.

**Ce résultat ne suffisait pas.** En relisant mes simplifications, je suis retombé sur une limite que j'avais notée : avec la configuration par défaut sur S3, une seule application doit écrire dans une table Delta. J'ai vérifié : Delta tourne avec `S3SingleDriverLogStore`. Ce LogStore ne protège que les écritures faites depuis un même programme Spark. Si deux programmes valident un commit au même moment, l'un peut écraser l'autre, et des données se perdent sans erreur. Un `OPTIMIZE` lancé par `compact-lake` sur une table alimentée par un flux, c'est exactement ce cas. L'essai s'est bien passé, mais par chance, pas par construction. Le `VACUUM`, lui, ne pose pas ce problème : l'historique ne contient aucun commit de `VACUUM`, il supprime seulement des fichiers plus vieux que la rétention.

J'ai donc changé l'organisation. Les tables écrites par un flux se compactent elles-mêmes, avec la compaction automatique de Delta (`delta.autoOptimize.autoCompact`), présente dans notre version 3.3.3 de Delta. Elle tourne dans le programme qui écrit déjà la table, juste après ses commits. Chaque flux pose la propriété sur ses tables au démarrage (`auto_compact` dans `spark.py`), y compris pour une table qu'il créera à son premier lot. `compact-lake` saute les tables qui portent cette propriété, avec la raison dans le rapport. Il garde la compaction des tables batch et le `VACUUM` de tout le lake. Les mesures du tableau ci-dessus restent valables pour l'effet de la compaction. C'est la façon de la lancer qui change.

J'ai refait la même charge de 20 minutes (12 000 commandes) avec la compaction automatique. Sans elle, `raw/kafka_events` était monté à 148 fichiers et `staging/events` à 46. Avec elle, il en reste 7 et 1. Les flux ont fait 42 et 40 compactions, sans erreur ni redémarrage. Après la charge, Kafka et raw contiennent 37 309 messages, sans doublon. Staging contient 35 800 événements, tous distincts, et la quarantaine est restée à 74 : aucun lot n'a été relu à cause des compactions.

Je pensais qu'elle attendrait une cinquantaine de fichiers. L'historique montre qu'elle se déclenche dès 4 petits fichiers dans une partition de raw, et 2 dans staging. Elle réécrit à chaque fois la partition du jour. Les lots sont passés d'environ 2,5 s à 6,4 s en raw, et de 5,6 s à 9 s en staging. Cette comparaison n'est pas propre : une partie de la charge a tourné en même temps que mes tests. Mais on reste loin des 30 s entre deux lots, donc la fraîcheur ne change pas. À plus gros volume, il faudrait espacer les compactions. Ce sera un bon sujet pour l'avant/après des mesures du streaming.

Le `VACUUM` n'a rien supprimé, et c'est voulu. Avec la rétention de 7 jours, les fichiers remplacés restent lisibles pour le time travel. Le rapport donne quand même, table par table, ce qui sera libéré. Par exemple, `consumption/orders_per_minute` traîne 153 anciens fichiers : chaque `MERGE` du job des KPI réécrit la table. Un test montre l'autre face : une fois la rétention passée, `VACUUM` supprime les fichiers et l'ancienne version n'est plus lisible.

Le premier lancement a pris 17 minutes, sans mesure par phase. `VACUUM` y était lancé deux fois par table, une fois en simulation (`DRY RUN`) pour compter, puis pour de vrai. J'ai remplacé la simulation par un listing du bucket avant et après, qui ne coûte presque rien. Au deuxième lancement, le job a pris 5 min 30 : 66 s pour la compaction et les mesures, 258 s pour `VACUUM` sur les 23 tables. Les deux lancements ne sont pas tout à fait comparables, puisque le premier tournait pendant une charge et compactait quatre tables. Ce deuxième lancement a de nouveau compacté `raw/kafka_events` (31 → 4 fichiers, lecture 1 251 → 367 ms) et `staging/events` (10 → 1), alimentés entre-temps par les 3 000 commandes.

**Le time travel (`data/validation/time-travel/validate.py`).** J'ai simulé un vrai incident sur `consumption/olist_sales_daily` : une réécriture du KPI qui oublie d'exclure les commandes annulées et indisponibles. Le script fait quatre choses :

- il retrouve l'écart en relisant la version précédente : 447 lignes changées ou ajoutées, et un chiffre d'affaires qui passe de 1 349 440 074 à 1 359 164 370 centavos. C'est exactement le total des prix en staging, puisque plus rien n'est exclu ;
- il relit l'état de la table juste avant l'incident, par numéro de version et par date ;
- il remet la table en état avec `RESTORE`, en 8,6 secondes, et vérifie qu'elle est identique ligne à ligne à la version d'avant ;
- il vérifie que l'historique garde l'écriture fautive et la restauration, et que la version fautive reste lisible pour l'enquête.

Les quatre contrôles sont OK.

Deux choses à retenir. D'abord, le premier lancement a planté sur la lecture par date : l'heure de commit affichée par l'historique (21:08:00) est un peu antérieure à la date du fichier de journal sur MinIO, que Delta utilise. J'ai donc lu l'état de la table « à l'heure de l'incident », ce qui est de toute façon la vraie question qu'on se pose. Ensuite, la remise en état est dans un `finally`, et ce choix a servi tout de suite. Malgré le plantage, la table a été restaurée, et je n'ai pas eu à réparer le KPI à la main.

### Lot 4, étape D1 : l'API Dashboard, route `summary`

Plan du lot 4 validé, avec quatre choix : l'API lit les tables Delta avec `deltalake` (sans Spark), le contrat et le JWT sont provisoires et seront proposés à l'équipe, la première alerte sera le pic de commandes, et l'avant/après du streaming portera sur l'intervalle du job des KPI. Pour D1, quatre autres choix validés : un paramètre `date` facultatif, un service à part sur le port 8010, la table gardée en mémoire entre deux appels, et un JSON en anglais avec l'euro comme devise supposée.

Avant d'écrire le code, j'ai vérifié que `deltalake` 1.1.4 lisait bien nos tables sur MinIO : 57 lignes de `orders_per_minute` (275 versions) en 180 ms à la première ouverture, et 18 928 lignes du KPI Olist en 30 ms. Petite surprise : depuis la version 1, `deltalake` n'installe plus `pyarrow` tout seul, il faut l'ajouter.

L'API est dans `data/api/`, avec sa propre image légère (Python, sans Java ni Spark) et les dossiers du découpage du prof : `routers`, `schemas`, `services`, `repositories`, `security`, `core`. J'ai écrit le contrat `openapi.yaml` avant le code. Un test vérifie que les champs du contrat et ceux des modèles Pydantic restent les mêmes, et que la route est déclarée avec la sécurité.

`GET /v1/dashboard/summary` renvoie, pour une journée UTC (aujourd'hui par défaut) :

- le nombre de commandes, le chiffre d'affaires et le panier moyen ;
- les commandes heure par heure ;
- l'état des sources : la version Delta lue, la date de dernière mise à jour du KPI et son âge en secondes.

Le taux de rupture de stock vaut `null`, avec une source « indisponible » : il se lira via le service Stock d'Ameni, qui n'existe pas encore. Je ne voulais pas d'un chiffre inventé.

Pour la sécurité, l'API vérifie le JWT (HS256, `sub`, `roles` et `exp` obligatoires, clé `JWT_SECRET` dans `.env`). Elle renvoie 401 sans jeton, avec un jeton expiré ou mal signé, ou si `roles` n'est pas une liste. Elle renvoie 403 si aucun rôle n'est autorisé : seuls `admin`, `catalog_manager`, `analyst` et `logistics` peuvent lire, comme dans la matrice de l'énoncé. Chaque refus est journalisé avec la date, l'utilisateur, l'action et le motif.

La table est gardée en mémoire entre deux appels, et seules les nouvelles versions du journal Delta sont relues. Un verrou protège cet objet partagé entre les requêtes.

La preuve, `data/validation/dashboard-api/validate.py`, tourne dans un conteneur à côté de l'API :

- les six cas d'accès donnent ce qui est attendu (trois fois 401, un 403, deux fois 200) ;
- pour chacun des trois jours présents dans la table, les chiffres de l'API sont égaux à un recalcul fait directement sur la table, heure par heure : 6 000, 2 800 et 27 000 commandes ;
- sur 300 appels, la latence est de 12,6 ms en médiane et 14,4 ms au p95, pour un objectif de 500 ms ;
- la lecture de la table prend 26,9 ms en la rouvrant à chaque fois, contre 9,8 ms avec l'objet gardé en mémoire.

Contre-épreuve : j'ai lancé une seconde API avec un calcul du chiffre d'affaires volontairement faux. La preuve a signalé un écart sur les trois jours et renvoyé le code 1.

## Mardi 1er décembre

J'ai relu tout le lot 1 en le comparant aux documents de cadrage (énoncé, découpage du prof, répartition, architecture AquaSave). La partie temps réel tient la route, mais j'ai trouvé trois choses à corriger :

- mon script de preuve T09 était rangé dans `artifacts/`, un dossier qui n'existe pas dans la structure demandée par le prof ;
- le job de streaming écrit directement l'agrégat en zone consumption, sans garder les événements bruts en zone raw ;
- les événements invalides sont simplement filtrés, sans être comptés ni mis en quarantaine.

Le premier point est réglé : le script est maintenant dans `data/validation/T09/` (`08d2b8f`). J'en ai profité pour exclure `validation/` de l'image Spark, sinon les résultats des runs se retrouvaient copiés dedans. Les deux autres points seront traités au début du lot 2.

J'ai décidé de ne pas versionner les dossiers de résultats des runs, seulement les scripts. N'importe qui dans l'équipe peut relancer la preuve et obtenir son propre résultat.

J'ai aussi créé l'arborescence du prof (`contracts/`, `services/` avec les cinq services, `data/`, `gateway/`, `observability/`, `ci/`, `ui/`) sur une branche à part, `chore/structure-depot` (`43cc824`). Ce sont juste des dossiers vides avec un `.gitkeep`. Je n'ai déplacé aucun fichier d'Ikram ou d'Ameni. La branche est poussée, il reste à ouvrir la PR et à les prévenir.

En testant les fusions, j'ai vu que la branche `feature/olist-etl` d'Ameni est déjà en conflit avec `main` sur `.gitignore` et `docker-compose.yml`. Ce n'est pas lié à la nouvelle structure, mais il faudra le régler à un moment.

Pour finir, j'ai poussé `feat/data-platform`.

### Lot 2, étape A1 : les événements bruts en zone raw

J'ai validé le plan du lot 2 avec quatre choix : le job des KPI continue de lire Kafka directement, les dates Olist seront converties en UTC, les clients seront pseudonymisés avec un HMAC et une clé dans `.env`, et les CSV Olist sont ignorés par Git.

Le nouveau job `data/ingest_raw.py` lit les six topics et range chaque message tel quel dans la table Delta `raw/kafka_events`. Je garde le message en octets, sans le décoder, et j'ajoute seulement sa provenance (topic, partition, offset, horodatage Kafka), la version de schéma quand elle est lisible, et la date d'ingestion. La table est partitionnée par topic et par date Kafka. Un lot part toutes les 30 secondes : il n'y a pas besoin de fraîcheur ici, et des lots plus espacés font moins de petits fichiers.

J'ai déplacé le journal de progression des jobs dans `spark.py` pour le partager entre les deux jobs.

Pour le contrôle, j'ai envoyé 1 500 commandes (153 doublons) et deux messages illisibles dans `web.events`, et j'ai tué le job au bout de 15 secondes avant de le relancer. J'ai ensuite comparé la table à une relecture complète de Kafka, message par message, avec une empreinte du contenu : 8 321 messages des deux côtés, aucun manquant, aucun en trop, aucun doublon. Les deux messages illisibles sont bien gardés, avec une version de schéma vide. La table fait 1,1 Mo répartis en 10 fichiers Parquet, ce qui servira de point de départ pour la compaction.

Au passage, j'ai remarqué que les CSV Olist que je venais de déposer dans `data/raw/olist/` auraient été copiés dans l'image Spark (121 Mo). Je les ai exclus de l'image, en plus de les ignorer dans Git.

### Lot 2, étape A2 : contrôle des événements et quarantaine

J'ai ajouté une option `--invalid` au producteur. Elle envoie, en plus des commandes, des messages cassés de quatre façons : JSON illisible, montant décimal, `event_id` absent, heure hors UTC. Je ne tire le hasard que si l'option est active. La même graine redonne donc toujours les mêmes commandes : j'ai vérifié que le scénario T09 produit encore exactement 3 333 messages et 76 608 690 centimes.

Le job `data/stage_events.py` relit la table raw en continu. Pour chaque message, il appelle la même fonction `check_event` que le producteur, avec en plus les cas « message non UTF-8 » et « JSON illisible ». Les règles ne sont écrites qu'à un seul endroit.

Les événements valides vont dans `staging/events`. On y trouve les champs de l'enveloppe typés, le payload gardé en texte JSON et la provenance Kafka. Un événement n'y est inséré que si son `event_id` est inconnu : les doublons sont écartés sans limite de temps, et un retardataire valide n'est pas perdu. Les invalides partent dans `staging/quarantine_events`, avec le message brut et la liste de leurs motifs.

Pour le contrôle, j'ai envoyé 1 000 commandes avec 101 doublons et 44 messages cassés, et j'ai tué le job de staging en pleine réception. Le bilan tombe juste : 9 466 lignes en raw, soit 8 500 en staging, 46 en quarantaine et 920 doublons écartés. Les identifiants de staging sont exactement ceux des messages valides de raw, et la quarantaine contient exactement les messages invalides. Les motifs correspondent à ce que le producteur a envoyé (15 `event_id` absents, 12 heures hors UTC, 7 montants décimaux, 11 JSON illisibles), plus le message de test incomplet d'A1. Chaque table n'a qu'une écriture par lot.

Deux choses apprises en route :

- J'avais écrit dans un commentaire qu'il fallait deux identifiants de lot différents pour les deux tables. En cassant volontairement le code, je me suis rendu compte que c'était faux : Delta garde ces identifiants dans le journal de chaque table, donc le même identifiant convient aux deux. J'ai simplifié.
- Le journal de progression plantait pour ce job : quand la source est une table Delta, Spark donne une position qui n'est pas du JSON valide. Le job tournait, mais n'affichait plus ses mesures. C'est corrigé et couvert par un test.

J'ai aussi mesuré le coût du contrôle en Python : un lot de 55 955 messages passe en 2,9 secondes, soit environ 19 000 messages par seconde, écritures comprises. C'est très largement suffisant pour notre flux.

### Lot 2, étape A3 : le job des KPI compte ses rejets

Jusqu'ici, le job des KPI écartait les messages invalides sans le dire. Maintenant, il applique exactement la même règle que la quarantaine. J'ai déplacé `event_errors` dans `events.py`, à côté de `check_event`, pour que les deux jobs utilisent la même fonction. Les compteurs passent par `observe` de Spark : pas de requête en plus, et chaque ligne de progression affiche `lus=` et `rejetes=`.

Effet de bord voulu : le KPI est un peu plus strict qu'avant. Un `event_id` écrit en majuscules, par exemple, était compté avant et ne l'est plus, comme en staging.

Contrôle sur toute la chaîne (KPI, raw et staging démarrés ensemble) : j'ai envoyé 300 commandes et 28 messages cassés. Le job des KPI a compté 44 rejets dans l'historique, puis 5 et 23 dans les nouveaux lots, soit 72. La quarantaine contient aussi 72 messages venant de `orders.events`. Les deux côtés sont d'accord.

### Lot 2, étape B1 : Olist déposé en zone raw

J'ai téléchargé le jeu Olist sur Kaggle : 9 fichiers CSV, 121 Mo. Le script `data/load_olist_raw.py` les dépose tels quels dans MinIO, sous `raw/olist/ingestion_ts=<horodatage>/`, avec un `_manifest.json`. Pour chaque fichier, le manifeste donne sa taille, son empreinte SHA-256, ses colonnes et son nombre d'enregistrements. Il indique aussi la source, la licence, le responsable, la devise (BRL) et le fuseau d'origine des dates (São Paulo). Le script se lance à la demande avec `docker compose run --rm load-olist`. Il ne démarre pas avec le reste de la plateforme.

Je comptais d'abord ranger les dépôts par jour, puis je suis passé à un dossier horodaté. Avec un dossier par jour, un fichier modifié puis rechargé le même jour aurait écrasé la version précédente et son manifeste.

Pour compter les enregistrements, j'ai utilisé un vrai lecteur CSV : les commentaires des avis contiennent des retours à la ligne. Il y a 99 224 avis pour 104 719 lignes, et 99 441 commandes, ce qui correspond aux chiffres connus du jeu Olist.

Contrôles :

- J'ai relu les 9 fichiers depuis MinIO : leurs empreintes sont identiques à celles du manifeste et des fichiers d'origine.
- Une deuxième exécution ne dépose rien : les empreintes déjà connues sont ignorées.
- Avec une copie modifiée d'un fichier, seul celui-ci part dans un nouveau dossier, avec son propre manifeste, et le premier dépôt reste intact. J'ai supprimé ce dépôt de test ensuite, pour ne pas laisser de fausses données en zone raw.

Le premier dépôt prend environ 30 secondes, conteneur compris.

### Lot 2, étape B2 : Olist en staging

Avant d'écrire les règles, j'ai relu les scripts de contrôle d'Ameni et j'ai profilé les 9 fichiers. Il n'y a presque aucun champ vide et aucune clé étrangère orpheline. Les vrais défauts sont ailleurs : des dates qui se contredisent, des paiements à zéro, des copies exactes dans la géolocalisation, et un `review_id` qui n'est pas unique (un même avis peut porter sur plusieurs commandes).

Le job `data/stage_olist.py` lit la dernière version de chaque fichier en zone raw et écrit une table Delta par fichier sous `staging/olist/`. Il se lance avec `docker compose run --rm stage-olist`, après `load-olist`. Ce qu'il fait :

- Toutes les colonnes sont lues en texte, puis typées une par une. Une valeur illisible part ainsi en quarantaine avec son motif au lieu de devenir un `null` silencieux.
- Les montants passent en centavos entiers, via un décimal : `0.29 * 100` en flottant donne `28.999…`. La devise BRL est écrite à côté.
- Les dates passent de l'heure de São Paulo à l'UTC, heure d'été comprise. La date de livraison prévue et la date de création des avis sont toujours à minuit : je les garde comme de vraies dates, sans heure.
- `customer_unique_id` est remplacé par un HMAC-SHA256 calculé avec `PSEUDO_KEY`. Le calcul se fait avant le tri, pour que la quarantaine ne contienne pas non plus l'identifiant en clair.
- Une ligne inutilisable part en quarantaine. C'est le cas d'une clé absente ou mal formée, d'une valeur illisible, d'un montant négatif, d'une note hors de 1 à 5, d'une référence inconnue, d'une même clé avec deux contenus différents ou d'un point hors du Brésil.
- Une ligne suspecte mais réelle est gardée, avec ses motifs dans une colonne `anomalies`. C'est le cas d'une chronologie incohérente, d'un paiement à zéro, d'une catégorie absente, etc.
- Les copies exactes sont écartées et comptées.

Une table n'est contrôlée qu'après celles qu'elle référence. Par exemple, un article dont la commande est en quarantaine y part aussi, pour que les jointures restent justes plus loin.

Le profilage m'a évité une erreur. Avec ma première limite est du Brésil (-34,7), j'aurais mis en quarantaine 11 vrais points de Fernando de Noronha. J'ai élargi le rectangle aux îles.

Résultat sur les vrais fichiers, en une minute environ :

| Table | Lues | Chargées | Quarantaine | Copies écartées | Signalées |
|---|---|---|---|---|---|
| commandes | 99 441 | 99 441 | 0 | 0 | 203 |
| lignes de commande | 112 650 | 112 650 | 0 | 0 | 0 |
| paiements | 103 886 | 103 886 | 0 | 0 | 11 |
| avis | 99 224 | 99 224 | 0 | 0 | 0 |
| clients | 99 441 | 99 441 | 0 | 0 | 0 |
| produits | 32 951 | 32 951 | 0 | 0 | 628 |
| vendeurs | 3 095 | 3 095 | 0 | 0 | 0 |
| catégories | 71 | 71 | 0 | 0 | 0 |
| géolocalisation | 1 000 163 | 738 305 | 27 | 261 831 | 0 |

Les 203 commandes signalées se répartissent ainsi : 166 remises au transporteur avant l'achat, 23 livrées avant la remise au transporteur, 8 livrées sans date de livraison et 6 annulées avec une date de livraison. Ce sont exactement les chiffres du profilage.

Contrôles :

- Pour chaque table, le nombre d'enregistrements lus est comparé à celui du manifeste ; le job s'arrête en cas d'écart.
- Les totaux en centavos des articles, des frais de port et des paiements sont identiques au centavo près à la somme calculée directement sur les CSV.
- 96 096 `customer_key` distincts, autant que d'identifiants clients d'origine. Aucun identifiant en clair ne se retrouve en staging.
- Une relance redonne les mêmes chiffres et crée simplement une deuxième version de chaque table, toujours lisible.

Deux surprises avec Spark. Il enlève lui-même la marque BOM du fichier des catégories : la ligne que j'avais écrite pour ça ne servait à rien, je l'ai retirée. Il remplace aussi `\r\n` par `\n` dans les commentaires. C'est sans conséquence, et le fichier exact reste en zone raw.

### Lot 2, étape B3 : le rapport de qualité d'Olist

Le job de staging enregistre maintenant son bilan dans `staging/olist/_bilan`, avec une ligne par table et par lancement. Toutes les tables d'un même lancement portent le même `staged_at`. Le bilan est écrit en dernier : il n'existe donc que pour un lancement allé jusqu'au bout.

Le nouveau job `data/quality_olist.py` relit ce bilan, les tables de staging et la quarantaine, puis vérifie pour chaque table :

- que le bilan est exact ;
- que les lignes annoncées sont bien dans les tables ;
- que la clé est unique ;
- que les colonnes obligatoires sont remplies ;
- que le taux de quarantaine reste d'au plus 1 % ;
- que toutes les tables viennent du même lancement.

Les colonnes obligatoires sont écrites dans le job de qualité lui-même, comme un contrat de la table. Le contrôle ne dépend donc pas des règles qu'il vérifie.

Il reprend aussi les contrôles entre tables des scripts d'Ameni, à titre informatif : montants des articles comparés aux paiements, statuts des commandes sans articles, champs clients absents.

Il écrit ses résultats à deux endroits :

- la table `consumption/olist_quality`, qui garde l'historique d'un lancement à l'autre et pourra être lue par l'API Dashboard ;
- un `rapport.md` et un `results.json` dans `data/validation/olist-qualite/run-<horodatage>/`, qui ne sont pas versionnés.

Il se lance avec `docker compose run --rm quality-olist` et renvoie un code d'erreur s'il y a une alerte.

Résultat sur les vraies données : 63 contrôles OK, aucune alerte, en 40 secondes. Les contrôles entre tables retrouvent exactement les chiffres du script d'Ameni :

- 98 362 commandes aux montants égaux à un centavo près ;
- 264 commandes payées plus que leurs articles, et 39 moins ;
- 775 commandes sans articles, dont 603 `unavailable` et 164 `canceled` ;
- 1 commande sans paiement ;
- aucun client avec un champ absent, aucune commande dont le client est inconnu.

Le rapport m'a fait trouver un défaut dans B2. Il comptait 58 256 commentaires vides, alors que le profilage en trouvait 58 274. Les 18 qui manquaient ne contenaient que des retours à la ligne, et `trim` de Spark n'enlève que les espaces. La lecture CSV considère maintenant comme vide toute valeur faite uniquement de blancs. Après correction, on retrouve 58 274.

### Lot 3, étape C1 : la zone curated d'Olist et le KPI par catégorie

Le lot 2 terminé, j'ai fait valider le plan du lot 3 en trois étapes : C1 pour la zone curated et l'analyse multisource, C2 pour le catalogue de données, C3 pour le time travel et la compaction. Pour C1, trois choix ont été validés : le chiffre d'affaires provisoire se calcule sans les frais de port et sans les commandes annulées ou indisponibles, le KPI est compté par date UTC, et les produits sans catégorie sont rangés sous `unknown`.

Le job `data/curate_olist.py` écrit trois tables dans `curated/olist/` :

- `orders` : une ligne par commande, avec le client pseudonymisé, les totaux, le montant payé, le cas de cohérence des montants et l'indicateur `is_sale` ;
- `sales` : une ligne par article, avec la date d'achat, le statut et la catégorie. C'est là que les commandes et le catalogue se croisent par `product_id` ;
- `products` : chaque produit avec sa catégorie traduite.

Il écrit aussi `consumption/olist_sales_daily`, le KPI par date et catégorie. La zone curated ne rejette rien : elle ajoute des indicateurs, puisque les règles métier attendent encore l'avis d'Ameni. La fonction qui classe les écarts de montant est maintenant partagée avec le rapport de qualité, pour que les deux donnent toujours le même résultat.

En écrivant le job, je comparais d'abord le montant payé au seul prix des articles, en oubliant les frais de port. Je l'ai vu en relisant le code, avant le premier lancement, et un test le couvre maintenant.

Résultat, en 42 secondes : 99 441 commandes, 112 650 articles et 32 951 produits, exactement comme en staging. Le KPI a 18 928 lignes, et son chiffre d'affaires (13 494 400,74 BRL) est égal à celui des ventes en curated. On compte 1 242 commandes qui ne sont pas des ventes : 625 annulées, 609 indisponibles, et 8 sans articles.

Pour la preuve, j'ai écrit `data/validation/olist-multisource/validate.py`. Il recalcule le KPI depuis les CSV d'origine, en Python pur, avec sa propre copie des règles : rien du job contrôlé n'est réutilisé. Il compare ensuite le résultat ligne par ligne avec le lake. Résultat : 0 ligne absente, 0 en trop, 0 différente et 0 doublon. Le script vérifie aussi trois commandes connues, qui ressortent à l'identique :

- une commande livrée ;
- une commande annulée, bien exclue des ventes ;
- une commande passée à 21 h 42 à São Paulo, qui compte bien pour le lendemain en UTC.

Pour être sûr que la preuve peut échouer, je l'ai relancée avec une règle différente (les commandes annulées comptées comme ventes). Elle a bien échoué, avec 51 lignes absentes et 392 différentes.

### Lot 3, étape C2 : le catalogue de données

Choix validés : les descriptions sont dans un fichier JSON versionné, les tables de preuve T09 sont décrites par un motif, et une table non décrite bloque le job.

Le catalogue a deux parties :

- `data/catalog.json`, écrit à la main. Il contient ce qu'aucune métadonnée ne peut donner : la description, l'origine (fichier Kaggle, topic Kafka et service qui le publie, tables en amont), le responsable, la fréquence de mise à jour, le job qui produit les données, les transformations, la clé et les données personnelles présentes ;
- `data/build_catalog.py`, qui complète chaque entrée avec ce qu'il lit dans le lake : schéma, nombre de lignes, version Delta, date et type de la dernière écriture, nombre de fichiers, taille et partitions. Pour `raw/olist`, qui n'est pas une table Delta, il lit les manifestes.

Le résultat va dans `consumption/data_catalog`, et sous forme de `catalogue.md` et `catalogue.json` dans `data/validation/catalogue/run-<horodatage>/` (non versionnés). Il se lance avec `docker compose run --rm build-catalog`.

Pour la recette, le job fait trois vérifications : toute table Delta trouvée dans le lake est décrite, toute entrée du catalogue existe, et l'origine, le responsable et la fréquence sont remplis partout. Il renvoie une erreur sinon. On ne peut donc pas ajouter une table sans la décrire.

Résultat sur le vrai lake, en une minute et demie : 23 entrées, 23 tables Delta, et les trois contrôles OK. Le catalogue se décrit lui-même. Sa ligne est relue après l'écriture : au premier lancement, la table n'existe pas encore au moment où on la décrit.

Contre-épreuve : j'ai créé une table `consumption/essai_non_decrit`. Le job l'a signalée par son nom et a renvoyé le code 1. J'ai ensuite supprimé la table et relancé le job pour repartir d'une version propre.

## Lundi 30 novembre

### Le producteur de test (`d1bb962`)

J'ai écrit `data/produce_orders.py`, qui envoie des commandes fictives dans `orders.events`. On peut régler le débit, fixer une graine pour rejouer exactement le même scénario, et ajouter des doublons ou des événements en retard. La clé Kafka est l'`order_id`, pour que tous les messages d'une commande aillent dans la même partition.

Sur un scénario de démo de 300 commandes, j'ai obtenu 29 doublons et 12 retards, soit 329 messages, sans aucune erreur. En envoyant 200 000 messages sans limite de débit, ça passe en un peu plus d'une seconde (environ 189 000 messages par seconde). C'est mesuré sur un seul broker en local, donc à prendre comme un ordre de grandeur, pas comme une perf de prod.

### Le job Spark (`e355464`, `2f71c09`)

J'ai choisi Spark 3.5.9 avec Delta 3.3.3 plutôt que la branche 4.x, parce que la combinaison est bien documentée et que l'accès à MinIO est connu. Pour l'écriture, j'ai pris `foreachBatch` avec un `MERGE` : le KPI est mis à jour toutes les 10 secondes, alors qu'en mode append il aurait fallu attendre la fin du watermark, soit une dizaine de minutes.

La première construction de l'image a pris plus d'une heure à cause des téléchargements. Depuis, elle se reconstruit en quelques secondes.

J'ai rencontré plusieurs problèmes en route :

- `dropDuplicatesWithinWatermark` ne marche qu'en streaming. Mes premiers tests utilisaient des données statiques et plantaient, alors je les ai réécrits avec un vrai flux.
- Le filtre des événements en retard a un lot de décalage quand on enchaîne deux opérations avec état, ici la déduplication puis l'agrégation. Un événement trop vieux n'est écarté qu'à partir du deuxième lot après celui qui a fait avancer le watermark. C'est le comportement normal de Spark, il faudra l'expliquer à l'oral.
- Les lots vides créaient des versions Delta vides, ce qui aurait été gênant pour la démo du time travel. Je les ignore maintenant.
- Docker Desktop s'est arrêté en plein milieu des tests. Je n'ai rien perdu, j'ai juste relancé.

Pour le test de bout en bout, j'ai envoyé 1 200 commandes avec 128 doublons. La table contenait bien 1 200 commandes et un chiffre d'affaires de 31 472 980 centimes, exactement ce que j'ai recalculé à part. Ensuite j'ai relancé le job et envoyé 600 commandes dont 72 antidatées de 15 minutes. Les 72 ont été écartées et la table est passée à 1 728 commandes (44 727 040 centimes), toujours le bon chiffre. Le job a bien repris là où il en était.

Chaque lot est traité en 1 à 2 secondes, avec un lot toutes les 10 secondes. Le KPI a donc une douzaine de secondes de retard au maximum.

### La preuve T09 (`52865a5`, `9630839`)

J'ai ajouté la position Kafka du job dans ses logs, ce qui permet de calculer le lag de l'extérieur. Ensuite, j'ai écrit un script qui joue le scénario complet tout seul : il envoie 3 000 commandes, tue le job au bout de 30 secondes avec `docker kill`, attend 20 secondes, le relance, puis compare la table au contenu réel de Kafka.

Résultat : les 3 000 commandes sont toutes là, aucune en double, avec le même chiffre d'affaires des deux côtés (76 608 690 centimes). Le job a mis 19,6 secondes à repartir, démarrage de Java compris. Le retard est monté jusqu'à 1 057 messages pendant la panne, puis il a été rattrapé en trois lots.

J'avais fait un premier run, OK lui aussi, mais je l'ai supprimé pour corriger le rapport. Il indiquait qu'un lot n'avait pas été terminé avant l'arrêt alors qu'il l'avait été : sa ligne de log n'avait simplement pas eu le temps de s'afficher. Dans ce cas, c'est la table Delta qui fait foi.

## Dimanche 29 novembre

### État des lieux

Avant de commencer, j'ai fait le tour du dépôt. Sur `main`, il n'y a que le travail de départ d'Ikram : le compose avec Postgres et Mongo, un script SQL et le diagramme d'architecture. Les deux branches d'Ameni (schémas, rôles, partitionnement, analyse d'Olist) ne sont pas encore fusionnées. Le dossier `contracts/` n'existe pas, donc aucun contrat d'API ni d'événement n'est écrit.

J'ai aussi remarqué que `product_id` n'a pas le même type partout : `BIGINT` sur `main`, `integer` chez Ameni, et les identifiants Olist sont des chaînes hexadécimales. Il faudra en parler en équipe.

J'ai créé ma branche `feat/data-platform` à partir de `main`.

### Kafka et MinIO (`3a95965`, `2a368a2`)

Kafka tourne en mode KRaft avec un seul broker, et un petit conteneur crée les six topics au démarrage. J'ai désactivé la création automatique des topics : une faute de frappe dans un nom provoque une erreur au lieu de créer un topic vide. J'ai vérifié les topics, l'envoi et la lecture d'un message, le refus d'un nom mal écrit, et la persistance après un redémarrage.

Pour MinIO, mauvaise surprise : les images officielles ont été retirées de Docker Hub. J'ai pris `pgsty/minio`, un fork qui garde le même logiciel. J'ai créé un bucket par zone du lake, plus un bucket pour les checkpoints de Spark. Une lecture sans identifiants est bien refusée (403).

### Le format des événements (`3939d4c`)

En attendant que l'équipe décide du format commun des événements, j'ai écrit une version provisoire dans `data/events.py`. Elle crée les événements et les vérifie : UUID, date en UTC, montants en centimes entiers. Il y a 26 tests, et j'ai vérifié qu'ils échouent bien quand on casse volontairement une règle.
