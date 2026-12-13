# Suivi – partie data

Ce fichier me sert à savoir où j'en suis, ce qui a été décidé et pourquoi, et ce qui reste à trancher avec l'équipe. Le détail jour par jour est dans le [journal](journal.md).

Dernière mise à jour : 8 décembre 2026, branche `feat/data-platform`.

## Où j'en suis

| Tâche | État | Commentaire |
|---|---|---|
| Kafka et Spark | bien avancé | Fenêtres, watermark, déduplication et reprise sur checkpoint fonctionnent sur `orders.events` (preuve T09). Une première alerte, le pic de commandes, est détectée en streaming et servie par l'API. Les alertes de paiement et de stock attendent les événements des services d'Ameni. |
| Lakehouse et indicateurs | en cours | MinIO et les buckets par zone sont en place. Tous les événements Kafka arrivent en raw, sont contrôlés et dédupliqués en staging, et les invalides vont en quarantaine avec leurs motifs. La zone consumption reçoit l'agrégat. Olist passe par les quatre zones : raw, staging avec rapport de qualité, curated, puis un KPI par date et catégorie en consumption. Il reste le curated des événements Kafka (en attente du format d'équipe) et l'API Dashboard. |
| Chargement Olist avec Ameni | fait côté data | Les 9 CSV sont en zone raw avec leur manifeste, puis en staging : typés, en UTC, en centavos, avec les clients pseudonymisés, la quarantaine et les anomalies signalées. Le rapport de qualité présente le bilan des lignes chargées et rejetées. Il reste la validation des règles par Ameni et son chargement PostgreSQL. |
| Analyse multisource | fait sur Olist | Commandes et catalogue sont croisés par `product_id` pour donner un KPI par date et catégorie. Le recalcul indépendant depuis les CSV donne exactement le même résultat, sans doublon ni rejet. Il faudra le refaire sur les vraies commandes quand le format de `product_id` sera fixé. |
| Sécurité du lake avec Ikram | fait côté data | Un compte MinIO par étape du pipeline, limité à ses zones ; le compte root ne sert plus qu'à `minio-init`. Chaque jeu de données a une exposition et une durée de conservation dans le catalogue, et `purge-lake` applique les durées. Les objectifs de latence, de débit et de capacité sont comparés aux mesures (7 sur 9 atteints). Reste la validation du tableau des droits par Ikram. |
| Mesures du streaming | fait | Débit, durée des lots, lag, temps de reprise, et délai entre l'événement et l'API avec un avant/après : écrire le KPI par ajout plutôt que par `MERGE`, et un lot toutes les 2 s. Délai p95 de 6,4 s depuis l'envoi dans Kafka : la cible de 5 s n'est pas atteinte, les leviers restants sont notés dans « La suite ». Le lag a aussi son avant/après à 150 commandes/s : un lot toutes les 2 s le fait passer d'environ 2 000 à moins de 1 000 messages, et 12 partitions au lieu de 3 ne l'améliorent pas. |
| Qualité et catalogue de données | fait | Le rapport de qualité d'Olist a son historique dans `consumption/olist_quality`. Le catalogue décrit les 35 jeux de données du lake (origine, responsable, fréquence, transformations, données personnelles), avec leurs métadonnées réelles, dans `consumption/data_catalog`. |
| Time travel et compaction | fait | Un incident simulé sur le KPI Olist est retrouvé en relisant la version précédente, puis annulé par `RESTORE`. Les tables écrites par un flux se compactent elles-mêmes ; `compact-lake` compacte les tables batch et passe `VACUUM` partout, avec la rétention de 7 jours. Mesures avant/après dans le rapport. |
| Cas temps réel pour la démo | à décider | Le pic de commandes fonctionne déjà de bout en bout. Je propose d'y ajouter la rupture de stock pour le rôle logistique, quand `inventory.events` existera. |
| Routes `/v1/dashboard/summary` et `/alerts` | fait côté data | L'API lit le KPI temps réel dans le lake et vérifie le JWT et le rôle. Le contrat est proposé dans `data/api/openapi.yaml`. Le taux de rupture est lu dans le service Stock d'Ameni (décision 97), testé sur un faux service, pas encore sur le sien. Restent la validation du contrat et du JWT par l'équipe, le passage par la gateway et le branchement de l'onglet Overview par Ikram. |
| Métriques Prometheus | fait côté data | Les jobs Spark, l'exporteur et l'API publient leurs métriques : débit, lag lu dans les checkpoints, rejets, retards, durée des lots, appels et âge du KPI. Les règles d'alerte sont dans `data/prometheus/`. La preuve montre une panne détectée en 7,5 à 10,8 s selon les passages, pour une cible de 10 s. Restent l'intégration dans le Prometheus et le Grafana d'Ikram, et le passage de son tableau de bord sur mes cibles. Les noms sont passés à `aquasave_*` (décision 95). |
| Feature store et recommandation | en cours | Initiative de l'équipe, hors énoncé, donc à périmètre réduit. La méthode se prouve sur Olist, le seul historique réel, et le service portera sur le catalogue AquaSave. Le feature store Olist est en place (étape E1) : 25 instantanés mensuels qui ne voient jamais le futur, identiques à un recalcul indépendant. Le modèle est évalué (E2) : la cascade co-achat, catégorie, popularité réussit 10,2 % et 7,4 % des cas à 4 produits, contre 1,8 % et 0,5 % pour la popularité, et elle est servie. Le contrat de la route est écrit (E3) et la route est servie par l'API Dashboard (E4), avec une réponse 503 tant que les tables AquaSave manquent. L'ADR-006 est rédigé (E5). Reste le passage sur AquaSave, qui attend les vraies commandes et le catalogue (E6). |
| ADR-003, ADR-005 et ADR-006 | proposés | `docs/adr/ADR-003-lakehouse-minio-delta.md`, `docs/adr/ADR-005-kafka-spark-streaming.md` et `docs/adr/ADR-006-feature-store-recommandation.md`, à relire en équipe. |

Tests de recette me concernant : T09 est fait. T10 (alertes de stock) est à faire. T13 (qualité en staging) est fait : quarantaine des événements et d'Olist, identifiants clients pseudonymisés. Les deux se rejouent devant le jury : la preuve A1 à A3 pour les événements, et le rapport de qualité pour Olist. T14 (tout démarrer avec le compose) est en partie fait : Kafka, MinIO et le job Spark démarrent déjà avec le compose racine.

## Ce qui a été décidé

1. **Kafka en mode KRaft avec un seul broker** (29/11). C'est suffisant pour une démo en local. Les six topics ont trois partitions, réglables avec `KAFKA_TOPIC_PARTITIONS`. La création automatique de topics est désactivée pour éviter les topics fantômes créés par une faute de frappe.

2. **MinIO via le fork `pgsty/minio`** (29/11). Les images officielles ne sont plus publiées. J'ai hésité avec `bitnamilegacy/minio`, mais elle n'est plus maintenue. Le fork garde le même logiciel, donc on reste dans ce que demande l'énoncé. Les versions sont figées pour que la démo reste reproductible.

3. **Un bucket par zone** (`raw`, `staging`, `curated`, `consumption`), plus un bucket `checkpoints` (29/11). Avec un seul bucket et des préfixes, les droits par zone auraient été plus pénibles à mettre en place.

4. **Un format d'événement provisoire dans `data/events.py`** (29/11). Le vrai format doit être décidé en équipe et rangé dans `contracts/`. En attendant, tout passe par ce module : il n'y aura qu'un seul endroit à modifier.

5. **Les tests tournent dans Docker** (29/11). Mon Python local est en 3.15 et PySpark ne le supporte pas. Comme ça, tout le monde a le même environnement.

6. **Spark 3.5.9 et Delta 3.3.3** (30/11). La 4.x était possible, mais la 3.5 est plus documentée et son accès à MinIO est connu.

7. **Écriture avec `foreachBatch` et `MERGE`** (30/11). En mode append, une fenêtre n'est écrite qu'après le watermark, soit une dizaine de minutes de retard sur le dashboard. Avec le `MERGE`, le chiffre est à jour à chaque lot. Chaque lot est enregistré avec son numéro dans Delta, ce qui évite de l'écrire deux fois après un redémarrage. *Le `MERGE` a été remplacé par un ajout le 03/12 (décision 54).*

8. **Fenêtre d'une minute, watermark de 10 minutes, un lot toutes les 10 secondes** (30/11). L'énoncé vise moins de 60 secondes de fraîcheur. *Passé à un lot toutes les 2 secondes le 03/12 (décision 55).* J'ai aussi limité Spark à trois partitions pour l'état, une par partition Kafka, au lieu de 200 par défaut.

9. **Spark en mode local dans un seul conteneur** (30/11). Pas de cluster, ça suffit pour la démo. Les jars sont intégrés à l'image pour que le job démarre sans réseau.

10. **Les lots vides n'écrivent rien** (30/11). Sinon on se retrouve avec des versions Delta vides, ce qui rend la démo du time travel confuse.

11. **Les scripts de preuve vont dans `data/validation/`** (01/12). Seuls les scripts sont versionnés : chacun relance la preuve pour obtenir ses propres résultats.

12. **L'arborescence du prof est sur une branche à part** (01/12). Elle concerne toute l'équipe, donc elle doit pouvoir être fusionnée sans attendre mon travail. Je n'ai pas touché aux fichiers des autres.

13. **Le job des KPI continue de lire Kafka directement** (01/12). Le faire passer par staging donnerait une traçabilité complète, mais ajouterait 10 à 20 secondes à chaque étage. La qualité est assurée en parallèle par la chaîne raw puis staging.

14. **La zone raw garde les messages tels quels** (01/12). Le contenu reste en octets, avec sa provenance Kafka. La table est partitionnée par topic et par date Kafka, pour qu'un même message tombe toujours dans la même partition, et un lot part toutes les 30 secondes.

15. **Les dates Olist seront converties en UTC** (01/12). Elles sont en heure de São Paulo dans les fichiers, et la règle du projet est de tout stocker en UTC.

16. **Les clients Olist seront pseudonymisés avec un HMAC-SHA256** (01/12). La clé est rangée dans `.env` (`PSEUDO_KEY`). Un simple SHA-256 aurait été plus facile à inverser en essayant des identifiants. Olist n'a pas d'e-mail : c'est `customer_unique_id` qui joue ce rôle.

17. **Les CSV Olist restent hors du dépôt et hors de l'image** (01/12). La ligne ajoutée au `.gitignore` est la même que sur la branche d'Ameni, pour limiter les conflits.

18. **En staging, les doublons sont écartés par un `MERGE` sur `event_id`** (01/12). On n'insère que les identifiants inconnus. J'ai préféré cette méthode à un watermark comme dans le job des KPI : il n'y a pas de limite de temps, et un événement valide arrivé en retard est gardé. Pour l'analyse, c'est une donnée comme une autre.

19. **Une seule table `staging/events` pour tous les types d'événements, avec le payload en JSON** (01/12). Les tables typées par domaine (commandes, paiements, stocks) viendront en zone curated. Faire une table par type dès maintenant aurait multiplié les jobs.

20. **Le contrôle en staging réutilise `check_event` dans une fonction Python** (01/12). Les règles n'existent qu'à un seul endroit, partagé avec le producteur. C'est plus lent qu'avec des expressions Spark natives, mais j'ai mesuré environ 19 000 messages par seconde, alors que notre flux en fait 25 à 50.

21. **Le job des KPI applique la même règle de validité que la quarantaine** (01/12). Il compte ses rejets avec `observe`, sans requête supplémentaire. Le KPI et la quarantaine donnent donc les mêmes chiffres, ce qui se vérifie et s'explique facilement à l'oral.

22. **Les CSV Olist sont déposés en zone raw tels quels, avec un manifeste** (01/12). Le manifeste sert de preuve de provenance et d'intégrité : empreinte, colonnes, nombre d'enregistrements, source, licence, responsable, devise et fuseau. Chaque dépôt a son dossier horodaté, et un fichier déjà déposé n'est pas recopié.

23. **Le dépôt passe par le client Python `minio`** (01/12). C'est une dépendance légère, en version figée. Passer par Spark aurait été lourd pour copier des fichiers, et l'outil `mc` ne permettait pas de calculer le manifeste dans le même script.

24. **Les jobs batch sont des services du compose rangés dans un profil `batch`** (01/12). Ils ne démarrent pas avec la plateforme et se lancent avec `docker compose run --rm load-olist`. Les CSV sont montés en lecture seule, puisqu'ils sont exclus de l'image.

25. **En staging Olist, deux niveaux de qualité** (01/12). Une ligne inutilisable part en quarantaine avec ses motifs : clé absente ou mal formée, valeur illisible, montant négatif, note hors de 1 à 5, référence inconnue, même clé avec deux contenus différents, point hors du Brésil. Une ligne suspecte mais réelle est gardée avec ses motifs dans une colonne `anomalies`. Par exemple, une commande dont les dates se contredisent a bien existé : c'est la date source qui est fausse. Les copies exactes sont écartées et comptées, sans passer en quarantaine.

26. **Une table Olist par fichier, réécrite à chaque lancement** (01/12). La source est un instantané complet, donc le plus simple est de tout réécrire. Delta garde les versions précédentes, ce qui servira pour le time travel. Les tables sont traitées dans l'ordre des références : une ligne qui pointe vers une ligne rejetée est rejetée aussi.

27. **Les identifiants et les valeurs d'Olist sont conservés** (01/12). Les identifiants hexadécimaux, les statuts d'origine et la devise BRL restent tels quels. Seuls les noms de colonnes convertis changent (`price_cents`, `order_purchase_ts`), ainsi que la faute « lenght » de la source. Chaque ligne garde son origine : `ingestion_ts`, `source_file` et `staged_at`. La correspondance avec les statuts AquaSave viendra en zone curated.

28. **Les commentaires d'avis et la géolocalisation passent en staging** (01/12). Les commentaires pourraient servir pour un bonus IA. La géolocalisation passe par le même parcours que les autres fichiers, sans ses 261 831 copies exactes.

29. **Le staging Olist enregistre son bilan dans `staging/olist/_bilan`** (01/12). C'est une ligne par table et par lancement, écrite en dernier. Le rapport n'a donc pas besoin de relire les CSV, et un lancement interrompu ne laisse pas de bilan.

30. **Le rapport de qualité a des seuils clairs** (01/12). Bilan exact, lignes présentes, clé unique, colonnes obligatoires remplies, taux de quarantaine d'au plus 1 %, tables du même lancement : en cas d'écart, le rapport passe en `ALERTE` et le job renvoie une erreur. Les colonnes obligatoires sont écrites dans le job de qualité, comme un contrat indépendant du staging. Les contrôles entre tables (montants, statuts) restent informatifs en attendant l'avis d'Ameni.

31. **Le rapport sort à deux endroits** (01/12). La table `consumption/olist_quality` garde l'historique et pourra être lue par l'API Dashboard et le catalogue. Le `rapport.md` et le `results.json` locaux servent au dossier, et ne sont pas versionnés, comme les runs de T09.

32. **La zone curated d'Olist ajoute des indicateurs, sans rejeter** (01/12). Le staging a déjà écarté les lignes inutilisables. Les règles métier qui restent (ce qui compte comme vente, montants qui ne correspondent pas) attendent la validation d'Ameni. Les tables `orders`, `sales` et `products` les portent donc sous forme de colonnes (`is_sale`, `amount_check`, `anomalies`). Si une règle change, on la recalcule sans recharger les données.

33. **Définition provisoire du chiffre d'affaires Olist** (01/12). C'est le prix des articles, sans les frais de port, pour les commandes qui ne sont ni `canceled` ni `unavailable`. Les frais de port sont dans une colonne à part. La règle tient en une seule ligne (`NOT_SALES` dans `curate_olist.py`).

34. **Le KPI est compté par date UTC** (01/12). C'est la règle du projet, et ce sera cohérent avec les KPI temps réel. Une vente faite à 22 h 30 à São Paulo compte donc pour le lendemain.

35. **Une catégorie manquante ne fait pas disparaître le produit** (01/12). Les 610 produits sans catégorie sont rangés sous `unknown`, et les deux catégories sans traduction gardent leur nom portugais. Le chiffre d'affaires total reste ainsi juste. Dans le KPI, une commande dont les articles sont dans deux catégories compte dans chacune d'elles.

36. **Le catalogue mélange une description écrite à la main et des métadonnées lues dans le lake** (01/12). L'origine, le responsable, la fréquence et les transformations ne se déduisent pas d'une table, donc ils sont écrits dans `data/catalog.json`, versionné avec le code. Le schéma, les volumes, la version et la date de dernière écriture sont lus au moment du catalogage, pour ne jamais être périmés.

37. **Une table non décrite fait échouer le catalogue** (01/12). Le job compare les tables Delta trouvées dans les buckets aux entrées du catalogue, dans les deux sens. Les tables de preuve T09, une par run, sont couvertes par un motif (`consumption/t09/*/orders_per_minute`).

38. **Le catalogue est lui-même une table du lake** (01/12). `consumption/data_catalog` est réécrite à chaque lancement, et Delta garde les versions précédentes. L'API Dashboard pourra la lire.

39. **Un seul fichier par écriture dans les jobs batch** (02/12). Le rapport de qualité, le catalogue et le bilan du staging écrivent quelques dizaines de lignes. Sans `coalesce(1)`, Spark en faisait 24 fichiers, un par cœur. Il valait mieux corriger la cause que compacter ensuite.

40. **Une règle de compaction plutôt qu'une liste de tables** (02/12). `compact-lake` compacte toute table d'au moins 10 fichiers d'une taille moyenne inférieure à 32 Mo. Une nouvelle table est donc couverte sans toucher au code. Il mesure sur deux versions de la même table, avant et après `OPTIMIZE`, et vérifie avec une empreinte que le contenu n'a pas changé.

41. **Les tables écrites par un flux se compactent elles-mêmes** (02/12). Delta tourne avec `S3SingleDriverLogStore`, qui ne protège que les écritures d'un même programme Spark. Un `OPTIMIZE` lancé par un autre job pendant que le flux écrit pourrait faire perdre un commit. Les flux activent donc `delta.autoOptimize.autoCompact` sur leurs tables, et `compact-lake` ne touche jamais une table qui porte cette propriété.

42. **La rétention par défaut de Delta** (02/12). Un fichier remplacé reste 7 jours avant que `VACUUM` puisse le supprimer, et le journal garde 30 jours. Le time travel est donc garanti sur une semaine. Une rétention par zone se décidera avec Ikram, avec la sécurité du lake. `VACUUM` ne crée pas de commit et ne supprime que des fichiers hors rétention : il peut tourner pendant les flux.

43. **Le time travel se démontre sur une vraie table** (02/12). L'incident est simulé sur `consumption/olist_sales_daily`, que l'API ne lit pas encore. La remise en état est dans un `finally`, pour que le KPI ne reste jamais faux, même si le script plante.

44. **L'API Dashboard lit le lake avec `deltalake`, sans Spark** (02/12). La bibliothèque lit les tables Delta directement sur MinIO, en quelques millisecondes, dans une image légère. Une session Spark dans l'API mettrait plusieurs secondes à démarrer et à répondre.

45. **Le contrat de l'API est écrit avant le code** (02/12). Il est dans `data/api/openapi.yaml`, en attendant d'être proposé à l'équipe pour `contracts/`. Un test vérifie que ses champs restent ceux des modèles de l'API, et que la route est déclarée avec la sécurité.

46. **Un JWT provisoire, vérifié par l'API elle-même** (02/12). HS256, avec `sub`, `roles` et `exp` obligatoires, et la clé `JWT_SECRET` dans `.env`. Les droits suivent la matrice de l'énoncé : `admin`, `catalog_manager`, `analyst` et `logistics` lisent, `service_account` reçoit 403. Chaque refus est journalisé. La gateway vérifiera aussi le jeton : l'API ne lui fait pas confiance aveuglément.

47. **Aucun chiffre inventé** (02/12). Le taux de rupture vaut `null` avec une source « indisponible » tant que le service Stock n'existe pas. La réponse donne aussi la version Delta lue et l'âge du KPI : on voit d'où vient le chiffre et s'il est frais. Le taux est lu dans le service Stock depuis la décision 97 : le `null` reste pour un service injoignable ou un autre jour que celui en cours.

48. **La table est gardée en mémoire par l'API** (02/12). Entre deux appels, seules les nouvelles versions du journal Delta sont relues. Mesuré : 26,9 ms en rouvrant la table, 9,8 ms en la gardant. Un verrou protège l'objet partagé entre les requêtes.

49. **L'API est un service à part, sur le port 8010** (02/12). Elle a sa propre image (Python, sans Java) et démarre avec la plateforme. Le port 8000 est laissé aux services d'Ameni et d'Ikram.

50. **Un job dédié aux alertes, seul écrivain de sa table** (03/12). `spark-alerts` relit `orders.events` avec les fonctions du job des KPI : une alerte compte les commandes exactement comme le KPI. Les alertes de paiement et de stock viendront dans ce même job, pour qu'une seule application écrive dans `consumption/alerts`. Le prix est une JVM de plus et une deuxième lecture du topic.

51. **Un seuil fixe et réglable pour le pic de commandes** (03/12). `ORDER_PEAK_PER_MINUTE`, 900 commandes par minute par défaut. C'est simple à expliquer et à vérifier. Un seuil relatif (par exemple trois fois la moyenne des 30 dernières minutes) serait plus juste, mais demande un état entre fenêtres bien plus complexe en streaming.

52. **L'alerte part dès que le seuil est franchi** (03/12). Elle n'attend pas la fin de la minute. Il y a une alerte par type et par minute : son identifiant est fait du type et de la minute, sa valeur suit la minute qui se remplit, et sa date de détection reste celle du premier dépassement.

53. **La route des alertes renvoie les dernières 24 heures par défaut** (03/12). Les plus récentes d'abord, avec `since` et `limit` (50 par défaut, 500 au maximum), et les mêmes droits que `summary`, en attendant la décision d'équipe.

54. **Le KPI temps réel est écrit par ajout, et non plus par `MERGE`** (03/12). Chaque lot ajoute la valeur complète des minutes qui ont bougé, avec `updated_at`. Les lecteurs (API, T09, preuves) prennent le maximum de chaque minute, puisqu'une minute ne fait que croître. Le `MERGE` prenait 2 à 3 s par lot pour une ou deux lignes, l'ajout 0,3 s. Le numéro du lot reste passé à Delta (`txnAppId`, `txnVersion`), qui ignore toujours un lot rejoué.

55. **Un lot toutes les 2 secondes pour le job des KPI** (03/12). Réglable avec `ORDERS_TRIGGER_SECONDS`. Mesuré : délai p95 de 6,4 s depuis l'envoi dans Kafka, contre 11,8 s avec un lot toutes les 10 s, pour environ quatre fois plus de commits. La compaction automatique garde la table à quelques fichiers.

56. **Le délai est mesuré jusqu'à l'API, depuis l'envoi dans Kafka** (03/12). C'est ce que voit l'utilisateur. Le producteur de test date ses commandes 3 à 4 s avant de les envoyer : le délai depuis l'heure d'événement est donné aussi, mais la cible est jugée depuis l'horodatage du message Kafka.

57. **Le lag est lu dans les checkpoints de Spark** (03/12). Spark ne garde pas ses offsets dans un groupe de consommateurs Kafka : la mesure de lag habituelle ne le voit pas. `data-exporter` compare les offsets du dernier lot validé (`commits/`) à la fin de chaque partition. Le lag reste ainsi mesuré quand le job est arrêté.

58. **Chaque job publie ses propres métriques** (03/12). `ProgressLog` alimente avec `prometheus-client` les messages lus, rejetés et en retard, la durée des lots et l'heure du dernier lot, sur le port 9108. Je n'ai pas pris d'exporteur JMX : c'est plus simple, et ce sont les chiffres déjà présents dans les logs.

59. **Des noms en `market_` et un libellé `stream`** (03/12). Les compteurs finissent par `_total` et les durées sont en secondes. Le libellé s'appelle `stream` parce que Prometheus ajoute déjà `job`. Les noms sont à valider en équipe, puisque le découpage demande les mêmes noms partout. Remplacée par la décision 95 pour le préfixe.

60. **`/metrics` sans jeton dans l'API, et les appels comptés par modèle de route** (03/12). Prometheus appelle `/metrics` depuis le réseau interne, et la gateway ne doit pas l'exposer. Compter par modèle de route évite de créer une série par paramètre.

61. **La configuration Prometheus de la partie data est dans `data/prometheus/`** (03/12). On y trouve les cibles et les règles d'alerte, qu'Ikram intègre dans `observability/`. Pour la preuve, un Prometheus temporaire est lancé avec ces fichiers.

62. **`DataServiceDown` part dès la première collecte ratée** (03/12). Il n'y a pas de délai `for` : avec une collecte toutes les 5 s, attendre une deuxième collecte dépasserait la cible de 10 s. `KafkaLagHigh` attend 15 s au-delà de 1 000 messages pour ignorer un pic passager.

63. **La preuve A1 à A3 relit tout l'historique** (03/12). Les trois jobs tournent sur des tables et des checkpoints propres au run, et repartent du début des topics. La comparaison porte donc sur environ 90 000 messages, pas seulement sur ceux du run, pour une minute de rattrapage.

64. **La référence reprend les règles du staging** (03/12). `check.py` relit Kafka avec la même fonction `event_errors`. La preuve vérifie que le pipeline ne perd, ne double et ne mélange aucun message ; la justesse des règles est couverte par les tests unitaires.

65. **Les rejets du KPI sont lus dans les logs, une fois par numéro de lot** (03/12). Le compteur Prometheus repart de zéro à chaque redémarrage, et un lot rejoué après un arrêt est journalisé deux fois.

66. **La preuve renvoie 300 messages déjà envoyés** (03/12). Sans eux, aucun doublon n'arrive dans un autre lot que l'original, et une déduplication limitée à un lot passait la preuve. La contre-épreuve l'a montré.

67. **Un compte MinIO par étape du pipeline** (04/12). Huit comptes : `lake-ingest`, `lake-staging`, `lake-curated`, `lake-streaming`, `lake-api`, `lake-exporter`, `lake-maintenance` et `analyst`. Chacun lit la zone d'avant et écrit la sienne ; l'API Dashboard ne lit que consumption. Les politiques sont dans `data/minio/policies/`, et `minio-init` crée les comptes à chaque démarrage. Un compte par job aurait fait seize comptes pour des droits identiques deux à deux.

68. **Les droits attendus sont écrits à part des politiques** (04/12). La preuve compare chaque accès à un tableau écrit dans `validate.py`, pas aux fichiers JSON. Une politique trop large ou trop étroite la fait échouer : la contre-épreuve qui donne l'écriture à `lake-api` trouve 5 écarts.

69. **Les checkpoints sont accessibles en entier aux jobs** (04/12). Les preuves utilisent des chemins de checkpoint dédiés, qu'une restriction par sous-dossier bloquerait. Les checkpoints ne contiennent pas de données métier.

70. **Les tables de preuve des flux vont dans `consumption/preuve-*`** (04/12). C'est là que le compte des flux peut écrire, en plus de ses deux tables. `t09` est gardé tel quel pour ne pas casser le catalogue. Le contrôle de la preuve A1 à A3 passe par le compte du staging, le seul qui lit à la fois raw et staging.

71. **La conservation est une règle du catalogue** (04/12). Chaque entrée de `data/catalog.json` dit son exposition et sa durée de conservation, et le catalogue échoue si l'une manque. Événements bruts et quarantaine : 30 jours, parce qu'ils contiennent les messages en clair et que Kafka garde déjà 7 jours. Staging des événements : 1 an. Olist et les agrégats : sans limite. `purge-lake` lit les règles et supprime les lignes trop anciennes, sans commit vide quand il n'y a rien à supprimer.

72. **La purge ne touche pas une table qui vient d'être écrite** (04/12). Le LogStore S3 ne protège qu'un écrivain : `purge-lake` refuse une table dont le dernier commit date de moins de 2 minutes, et renvoie une erreur. La procédure arrête les flux, purge, puis les relance ; le checkpoint évite toute perte.

73. **Une suppression n'est complète qu'après `VACUUM`** (04/12). Après le `DELETE`, l'ancienne version reste lisible par time travel. Je garde la rétention de 7 jours de Delta, pour pouvoir revenir sur une erreur, et je l'assume : une donnée disparaît physiquement 7 jours après sa purge.

74. **Des objectifs chiffrés, comparés aux dernières mesures** (04/12). Les cibles de l'énoncé pour la latence et la reprise, et trois cibles d'équipe : tenir 50 événements/s, rattraper un retard à au moins 10 fois ce débit, et garder la conservation prévue sous la moitié du disque libre à 5 événements/s en moyenne. `data/validation/objectifs/validate.py` relit le dernier run réussi de chaque preuve et mesure la capacité.

75. **Les rejets du KPI sont comparés lot par lot** (04/12). La preuve A1 à A3 lit dans le checkpoint du job les offsets de chaque lot validé, et compte les rejets de référence dans chaque intervalle. Chaque lot journalisé doit avoir exactement ce compte. Un lot validé mais jamais journalisé, parce que le job a été tué entre les deux, est signalé à part au lieu de fausser le total. C'est arrivé au quatrième run : le lot 5 manquait au journal, avec ses 6 rejets.

76. **Le levier du lag est l'intervalle entre deux lots, pas le nombre de partitions** (04/12). Mesuré à 150 commandes/s sur deux runs : un lot toutes les 2 s au lieu de 10 fait passer le lag maximal d'environ 2 000 à moins de 1 000 messages. 12 partitions au lieu de 3 allongent les lots de 20 à 30 % sans réduire le lag, car le coût d'un lot est presque fixe. Les topics gardent 3 partitions. Le job des KPI et le producteur acceptent un autre topic (`ORDERS_TOPIC`, `--topic`) pour les preuves.

77. **Le lot 5 se prouve sur Olist et se sert sur AquaSave** (08/12). La recommandation est une initiative de l'équipe, pas une exigence de l'énoncé : je garde un périmètre réduit. Olist est le seul historique de ventes réel, c'est donc là que je mesure si un modèle fait mieux que la popularité. Le service, lui, portera sur le catalogue AquaSave. Je ne mets aucun produit Olist en correspondance avec un produit AquaSave : ce serait une donnée inventée. Je ne fais pas non plus de recommandation par client : sur les périodes de test, seuls 431 clients sur 18 577 avaient déjà acheté.

78. **Le feature store, ce sont des tables Delta par instantané mensuel, sans outil dédié** (08/12). Deux tables dans `consumption/features` : les variables par produit et les co-achats. Un outil comme Feast ajouterait un registre et une base en ligne pour deux tables. Les tables Delta ont déjà le catalogue, les droits par compte et le time travel, et l'API les lit en 31,6 ms au p95 pour un produit. Un instantané le 1er de chaque mois suffit : le modèle s'évalue à des coupures mensuelles.

79. **Un instantané ne voit que le passé** (08/12). Il ne compte que les ventes strictement antérieures à sa date, à 0 h UTC, et un produit n'y apparaît qu'après sa première vente. Sans cette règle, l'évaluation utiliserait des ventes que le modèle ne pouvait pas connaître, et serait trop optimiste.

80. **Les variables retenues** (08/12). La catégorie, le prix moyen par article (arrondi au centavo, en BRL), le nombre de commandes sur 30, 90 et 365 jours et au total, la date de première vente, et les paires de co-achat rangées dans les deux sens. La popularité compte des commandes distinctes : un client qui prend deux exemplaires compte une fois. Seules les ventes comptent, au sens de la décision 33. Pas de note d'avis : AquaSave n'en a pas, et les avis ne sont pas en curated.

81. **Un neuvième compte MinIO, `lake-features`** (08/12). Il lit curated et n'écrit que `consumption/features` et `consumption/reco`. Le job `features-olist` est le seul à écrire dans ses tables, pour la même raison que la décision 50 : le LogStore S3 ne protège qu'un écrivain.

82. **La preuve du feature store recalcule tout et porte sa contre-épreuve** (08/12). `data/validation/features/validate.py` recalcule les deux tables depuis les CSV en Python pur, avec sa propre copie des règles, et les compare ligne à ligne. À chaque run, elle relance aussi les fonctions du job avec des instantanés qui voient un jour de trop, et vérifie que la comparaison les détecte. Une fuite sur le futur est l'erreur la plus grave d'un feature store, et la plus facile à rater.

83. **Le protocole d'évaluation est fixé avant d'écrire le modèle** (08/12). Recommandations sur une fiche produit, 4 produits (10 dans le rapport). Deux coupures, au 1er mars et au 1er juin 2018, avec trois mois de test chacune. La fenêtre de popularité se choisit sur la première coupure seulement. Un modèle n'est retenu que s'il bat la popularité aux deux coupures. Les candidats sont la cascade co-achat, puis catégorie, puis popularité, et la variante catégorie puis popularité, évaluée à part. Pas de factorisation de matrice (ALS) : les clients qui reviennent sont trop rares. Les mesures exploratoires du journal ont servi à choisir ce périmètre ; l'étape E2 les refait avec le code du lot.

84. **La cascade est retenue, et la catégorie seule bat aussi la popularité** (08/12). À 4 produits, la cascade co-achat, puis catégorie, puis popularité réussit 10,2 % et 7,4 % des cas aux deux coupures, contre 1,8 % et 0,5 % pour la popularité. La catégorie puis la popularité fait 5,3 % et 1,8 %. Les deux battent la popularité aux deux coupures, la cascade est servie. Pour AquaSave, où Orders ne prend qu'un produit par commande, c'est la catégorie puis la popularité qui restera : elle est donc mesurée elle aussi.

85. **Battre la popularité, c'est la battre sans recouvrement des intervalles** (08/12). Chaque taux a son intervalle de confiance à 95 % (Wilson, juste pour des taux de quelques pour cent). Un candidat n'est retenu que si la borne basse de son intervalle dépasse la borne haute de la popularité, aux deux coupures. C'est plus strict qu'un test de différence, et ça évite de retenir un écart dû au hasard. Si aucun candidat ne passe, c'est la popularité qui est servie.

86. **Fenêtre de popularité de 365 jours, choisie par la règle** (08/12). À la première coupure, la popularité trouve 27 cas sur 1 478 avec 365 jours, 18 avec 30 jours et 15 avec 90 jours. L'écart est faible, mais je suis la règle fixée d'avance, sans la changer après avoir vu la seconde coupure. L'exploration avait suggéré 90 jours sur une autre mesure, sans produit consulté.

87. **Les règles d'une liste de recommandations** (08/12). Le produit consulté n'est jamais proposé, ni un produit deux fois. Les égalités se départagent par les commandes dans la fenêtre, puis le total, puis l'identifiant, pour que le résultat soit reproductible. Seuls les produits vendus dans la fenêtre sont proposés par catégorie ou par popularité, ce qui écarte les produits qui ne se vendent plus ; un co-achat reste proposé. « unknown » n'est pas une catégorie. La catégorie du produit consulté vient du catalogue : on la connaît même pour un produit jamais vendu.

88. **Ce qui est servi** (08/12). `consumption/reco/olist_recommendations` donne les 10 produits de chaque produit du catalogue au dernier instantané, avec leur raison (`co_achat`, `categorie`, `populaire`), plus une liste sans produit consulté (`product_id` vide) pour un produit inconnu ou un nouveau visiteur. Le job garde la version du feature store qu'il a lue. L'évaluation est dans `consumption/reco/olist_evaluation`.

89. **La preuve du modèle recalcule tout et montre l'effet d'une fuite** (08/12). `data/validation/reco/validate.py` recalcule depuis les CSV la fenêtre, l'évaluation, la décision et les 329 520 recommandations. Sa contre-épreuve évalue le modèle avec l'instantané du mois suivant : la cascade passerait de 10,2 % à 37,3 %. C'est l'argument pour la règle point-in-time de la décision 79.

90. **Le contrat de `GET /v1/recommendations` est écrit avant le code** (08/12). Il est dans `data/api/openapi.yaml` : `product_id` entier facultatif, `limit` de 1 à 10 (4 par défaut). Un produit absent, neuf ou inconnu reçoit 200 avec les produits populaires et `fallback` à vrai, pas un 404. Seuls des produits actifs sont renvoyés. Chaque produit porte sa raison et ses variables du feature store ; la réponse donne le modèle, la fenêtre, l'instantané et la table lue. Rôles de `/summary`, `service_account` refusé. `test_contract.py` vérifie que les modèles Pydantic ont les champs du contrat.

91. **La route lit trois tables de consumption, et écarte les produits inactifs au moment de servir** (08/12). Les listes, les variables du feature store au même instantané et le statut du catalogue ; c'est la seule zone que lit `lake-api`. Un produit absent du catalogue n'est pas servi : en cas de doute, on refuse. Les chemins des tables AquaSave sont provisoires et réglables par variable d'environnement ; tant que ces tables manquent, la route répond 503. Un test de contrat compare aussi les bornes des paramètres du contrat avec celles que FastAPI sert.

92. **Le KPI temps réel ne compte que les commandes payées et confirmées** (12/12). Demande d'Ikram, qui tranche le point « Définition du chiffre d'affaires ». Le nombre de commandes, le chiffre d'affaires et le panier moyen sont calculés sur les `order_confirmed`, à l'heure de la confirmation. Une commande refusée au paiement, ou créée sans suite, n'y entre pas. L'alerte « pic de commandes » reste sur les `order_created` : elle mesure la charge, pas les ventes.

93. **Le KPI dédoublonne par commande, et plus seulement par `event_id`** (12/12). Un service qui republie sa confirmation sans l'avoir gardée lui donne un nouvel `event_id` : la commande serait comptée deux fois. La clé est maintenant `order_id`, dans le watermark de 10 minutes. Les checkpoints de `spark-orders` et `spark-alerts` n'étaient plus compatibles avec l'ancien état : ils sont repartis de zéro le 12/12, avec la table `consumption/orders_per_minute`, dont les anciennes minutes étaient comptées à la création. La table des alertes est gardée.

94. **Le producteur de test joue la fin de la Saga** (12/12). Chaque commande est suivie de sa confirmation, ou d'un refus au-dessus de 200 € comme le service Payments d'Ameni. Le débit compte désormais les commandes par seconde, chacune envoyant deux messages : les preuves de lag et de métriques gardent la même charge en messages en divisant leurs commandes par deux. Les identifiants de commande partent de l'instant du lancement, pour ne pas se répéter d'un lancement à l'autre. Avec les prix provisoires du producteur, environ la moitié des commandes dépasse 200 € et est refusée.

95. **Les métriques passent à `aquasave_*`** (12/12). Décision d'équipe, qui remplace le préfixe `market_` de la décision 59 : le découpage demande les mêmes noms partout, et Ikram utilisait déjà `aquasave_`. Le reste du nom, les unités et le libellé `stream` ne changent pas. L'API Dashboard reprend aussi les conventions HTTP d'Ikram, parce que son onglet Observabilité interroge `aquasave_http_requests_total` par `status_class` et `aquasave_service_ready` : le libellé `status` devient `status_class` (`2xx`, `4xx`, `5xx`), l'histogramme des durées prend ses paliers, et la jauge `aquasave_service_ready` vaut 1 si l'API lit la table des KPI, 0 si la table manque ou si MinIO ne répond pas. Pour que ce soit vrai, les lectures du lake par l'API sont bornées (connexion 1 s, requête 2 s, une seule nouvelle tentative) : sans borne, delta-rs réessayait environ 45 s quand MinIO était arrêté, et Prometheus, qui abandonne une collecte au bout de 4 s, aurait vu l'API en panne. Mesuré sur la pile : `/metrics` répond en 2,1 s avec la jauge à 0, puis repasse à 1 au redémarrage de MinIO.

96. **Le KPI temps réel ne compte que les événements en euros** (13/12). Constat F15 de l'audit d'Ameni : l'API affichait « EUR » par une constante, sans que le job regarde la devise. Le job lit maintenant `currency` et ne garde que `EUR`. Une autre devise, ou une devise absente, est écartée et comptée à part (`autre_devise` dans les logs, `aquasave_stream_other_currency_events_total`), pour qu'une erreur se voie au lieu de fausser le chiffre en silence. Ce n'est pas un rejet : l'événement est valide, il n'entre simplement pas dans un KPI en euros. L'alerte de pic suit la même règle, puisqu'elle réutilise le même contrôle. Le filtre agit avant la déduplication : l'état du job ne change pas, et `spark-orders` est reparti sur son checkpoint sans rien effacer. Les événements publiés par l'Outbox d'Ameni portent tous `currency`.

97. **Le taux de rupture est lu dans le service Stock, produit par produit** (13/12). L'énoncé le demande (« le stock restant est lu via le service Stock ») : l'API Dashboard appelle `GET /v1/inventory` d'Ameni sur le réseau interne, sans passer par la gateway, et sans lire sa base. Un produit est en rupture quand, sur tous ses entrepôts, la quantité disponible (physique moins réservée) est nulle : un client peut encore le commander tant qu'un entrepôt en a. Taux = produits en rupture ÷ produits connus de Stock, en %, à une décimale. Le stock n'existe qu'au présent : pour un autre jour que celui en cours, le taux vaut `null` avec la source `autre_jour`, plutôt qu'un chiffre d'aujourd'hui collé sur une date passée. L'appel est borné à 2 s, comme les lectures du lake : si Stock est arrêté, lent ou répond hors contrat, le résumé reste servi, avec un taux `null` et la source `indisponible`. La source donne aussi l'heure de lecture, le nombre de produits et le nombre en rupture, pour qu'on puisse vérifier le chiffre.

## À trancher avec l'équipe

- **Format de `product_id`.** Il est en `BIGINT` sur `main` et en `integer` chez Ameni, et Olist utilise des identifiants hexadécimaux. Ma proposition : un entier attribué par le catalogue, et l'identifiant Olist gardé à part en staging avec une table de correspondance. En attendant, mon producteur utilise les identifiants 1001 à 1010. Ameni a confirmé un `integer`, avec les produits 1001 à 1024 dans son catalogue.
- **Producteur de test et catalogue d'Ameni.** Mon producteur envoie les produits 1001 à 1010 avec ses propres prix (4 990 centimes pour 1001) et des paniers de 1 à 3 produits. Le catalogue d'Ameni va de 1001 à 1024 (790 centimes pour 1001), et son service Orders ne prend qu'un produit par commande. Le chiffre d'affaires et le panier moyen de la démo ne correspondent donc pas au catalogue. Je les aligne après la fusion et le choix du format des événements.
- **`data/seed/aquasave_catalog.json`.** Ameni l'a placé dans `data/` sur sa branche `feature/olist-etl`, avec `scripts/seed/seed_catalog.py`. C'est la source du catalogue de démonstration : il faut décider qui en est responsable, et s'il reste dans `data/`.
- **Catégories AquaSave.** Le catalogue d'Ameni en a 6, en codes français (`robinetterie`, `douche`, `mesure`, `jardin`, `recuperation_eau`, `suivi_fuites`), alors que l'architecture en prévoit 5 en anglais. Le KPI par catégorie et la recommandation reprendront la liste retenue.
- **Recommandation sur AquaSave (lot 5).** Orders ne prend qu'un produit par commande : sans panier, il n'y aura pas de co-achat, et la recommandation se réduira à la catégorie puis la popularité. Sur Olist, ce modèle bat la popularité, mais moitié moins bien que la cascade (décision 84). Il faut aussi que `orders.events` porte le produit, la quantité et le prix de chaque ligne, et que je connaisse les produits actifs, par le GraphQL d'Ikram ou par `catalog.events` : la route lit leur statut dans `consumption/reco/aquasave_catalog` (`product_id`, `status`). Je propose de servir `GET /v1/recommendations` dans l'API Dashboard, en lecture seule, plutôt que dans un service d'Ameni, comme le prévoyait la répartition : à valider avec Ameni et Ikram. Le contrat est dans `data/api/openapi.yaml` (décision 90) ; Ikram devra ajouter la route à la gateway.
- **Routes du service Stock.** `{id}` désigne maintenant le produit, avec l'entrepôt dans le corps, et `GET /v1/inventory` sans `product_id` renvoie tout le stock (code d'Ameni du 12/12). Son contrat garde pourtant `product_id` obligatoire : il faut l'aligner. La gateway d'Ikram transmet `GET /v1/inventory/{id}`, qui n'existe pas, et bloque `GET /v1/inventory`. Le rôle `service_account` n'a toujours pas accès à `GET /v1/warehouses`.
- **Format des événements Kafka.** Il faut fixer les champs, les clés, qui publie quoi, et qui calcule l'alerte de stock bas. Je propose de repartir de mon format provisoire, codé dans `data/events.py`, et de laisser Spark calculer `stock_low`.
- **Définition du chiffre d'affaires.** Tranchée pour le temps réel (décision 92) : commandes payées et confirmées. Reste à aligner la définition Olist (décision 33) et à confirmer le contenu de `order_confirmed` avec Ameni.
- **Cas temps réel pour la démo** : rupture de stock, pic de fraude ou panier abandonné.
- **Pattern Outbox** : est-ce qu'on le fait ou pas ?
- **Fusion des branches d'Ameni**, et résolution du conflit sur `.gitignore` et `docker-compose.yml`.
- **Règles de qualité Olist, à valider par Ameni** : ce qui part en quarantaine et ce qui est seulement signalé (décision 25). En particulier, les 203 commandes aux dates incohérentes et les 3 paiements `not_defined` sont gardés et signalés. Il faut aussi décider ce qu'on fait des 303 commandes dont le paiement ne correspond pas aux articles, et des 775 commandes sans articles. Le rapport de qualité donne tous ces chiffres.
- **Contrat et JWT de l'API Dashboard** : valider `data/api/openapi.yaml` avant de le passer dans `contracts/`, et fixer avec Ikram l'algorithme, la clé et les champs du JWT. Il faut aussi choisir les droits de `/v1/dashboard/alerts`, que la matrice ne couvre pas (je propose les mêmes que `/summary`), et un format d'erreur commun. La devise est réglée : le KPI ne compte que l'euro (décision 96).
- **Lecture du stock pour le dashboard** : tranché (décision 97), l'API lit `GET /v1/inventory` et calcule le taux. Reste à le tester sur le vrai service, et à ajouter Inventory au compose racine à la fusion.
- **Droits du lake, avec Ikram** : valider le tableau des neuf comptes de l'ADR-003, et dire qui reçoit le compte `analyst`. Il faut aussi choisir un planificateur pour `purge-lake` et `compact-lake`, ou les laisser manuels pour la démo.
- **Noms des métriques** : tranché, `aquasave_*` partout (décision 95). Il reste à les écrire dans `contracts/`, et à vérifier avec Ikram que la gateway n'expose pas `/metrics`.
- **`.env.example`** : il contient la valeur `renova` comme mot de passe. Il faut vérifier que ce n'est pas un vrai mot de passe, et choisir entre `market` et `aquasave` pour le nom de la base. Ameni utilise déjà `aquasave` : base PostgreSQL, base MongoDB `aquasave.products` et noms des conteneurs.

## À expliquer dans les ADR et le dossier

Ce sont des simplifications que j'assume, mais qu'il faudra justifier :

- un seul broker Kafka avec une réplication à 1 : si le broker tombe, on perd le service ;
- Spark en mode local, sans cluster ;
- les jobs écrivent dans tout le bucket `checkpoints`, et un compte peut lister les noms d'objets des buckets où il écrit ;
- le compte `analyst` sert à la démonstration : les personnes passent normalement par l'API ;
- pas de TLS entre les conteneurs ni de chiffrement au repos, et MinIO tourne sur un seul disque ;
- la purge des tables de flux se fait flux arrêtés, et `purge-lake` comme `compact-lake` se lancent à la main : pas de planificateur ;
- une donnée purgée reste lisible par time travel jusqu'au `VACUUM` suivant, soit 7 jours de plus ;
- deux objectifs manqués : 6,4 s de latence pour 5 s, et 40,7 s de reprise après une minute de panne à 50/s pour 30 s ;
- la capacité est estimée sur nos petits volumes, à 5 événements/s en moyenne, sans compter Olist ni les anciennes versions gardées 7 jours : d'où la marge de la moitié du disque ;
- le JWT est signé avec une clé partagée (HS256) : une clé publique (RS256) éviterait de donner la clé de signature aux services ;
- la table gardée en mémoire l'est par processus : avec plusieurs copies de l'API, chacune garde la sienne ;
- le seuil du pic de commandes est fixe : il ne s'adapte ni à l'heure de la journée ni aux saisons ;
- une alerte n'est jamais close : elle décrit une minute passée, sans statut « en cours » ou « résolue » ;
- l'API Dashboard appelle le service Stock, alors que le découpage dit que seul Commandes appelle les autres services : l'énoncé demande de lire le stock restant via le service Stock, et il prime. L'appel est en lecture seule, sans jeton tant qu'Inventory n'en vérifie pas (en attendant le compte technique de la spécification des rôles) ;
- le taux de rupture n'a pas d'historique : seul le jour en cours a un taux. Un historique demanderait de garder des photos du stock, par exemple depuis `inventory.events` ;
- une seule application écrit dans chaque table Delta, parce que la configuration par défaut sur S3 (`S3SingleDriverLogStore`) ne protège pas deux écritures en même temps. C'est vrai aussi pour la maintenance : les flux compactent eux-mêmes leurs tables. Pour plusieurs écrivains, il faudrait un LogStore avec verrou externe (DynamoDB sur AWS) ;
- la compaction automatique se déclenche dès 2 à 4 petits fichiers et réécrit à chaque fois la partition du jour. Sur notre débit, les lots passent d'environ 2,5 à 6 s en raw, ce qui reste loin des 30 s entre deux lots. À plus gros volume, il faudrait espacer les compactions (`spark.databricks.delta.autoCompact.minNumFiles`) ;
- les mesures de lecture avant et après compaction sont faites sur nos petits volumes : le gain est réel, mais il compterait surtout à grande échelle, où chaque fichier coûte une requête S3 ;
- sur du stockage objet, une écriture Delta coûte cher : un `MERGE` d'une ligne prenait 2 à 3 s, surtout côté driver (relecture du journal, réécriture du fichier, commit sur MinIO). D'où l'ajout simple ;
- avec l'ajout, la table du KPI garde une ligne par mise à jour d'une minute, jusqu'à 30 par minute avec un lot toutes les 2 s. Les lecteurs doivent prendre le maximum. À grande échelle, un job batch pourrait la réécrire avec une ligne par minute ;
- toutes les 10 écritures, Delta écrit un checkpoint de son journal : ce lot-là prend environ 3 s au lieu de 1 ;
- le délai p95 entre l'envoi dans Kafka et l'API est de 6,4 s : la cible de 5 s n'est pas atteinte. Les mesures sont faites sur une machine partagée avec d'autres conteneurs ;
- pas de métriques internes du broker Kafka (JMX) : seulement ce que l'exporteur lit en client, c'est-à-dire les offsets, le lag et l'état du broker ;
- le délai entre l'événement et le KPI n'est pas une métrique continue : il est mesuré par la preuve de l'étape D3. En continu, on suit l'âge du KPI ;
- `DataServiceDown` se déclenche sur une seule collecte ratée, ce qui expose à de fausses alertes ;
- `/metrics` ne demande pas de jeton : la gateway ne doit pas l'exposer ;
- à 50 commandes par seconde, un lot prend 3 à 4 s : avec un lot toutes les 2 s, le job enchaîne ses lots sans pause ;
- l'exemple de l'énoncé, plus de partitions pour moins de lag, ne se vérifie pas chez nous : un seul job Spark lit chaque topic, et un lot coûte presque autant pour 300 messages que pour 60 000. La preuve du lag le montre, avec le levier qui marche ;
- à 150 commandes par seconde, le lag dépasse parfois un peu 1 000 messages (1 024 au plus, 1 % du temps sur un des deux runs), quand Delta écrit le checkpoint de son journal ;
- la preuve A1 à A3 applique les mêmes règles que le staging : elle ne prouve pas que ces règles sont justes ;
- si le job des KPI est tué entre la validation d'un lot et sa ligne de progression, ce lot n'a pas de compte du job. La preuve A1 à A3 le signale et compare tous les autres lots un par un. C'est arrivé une fois sur cinq runs ;
- le format des événements et `product_id` sont provisoires ;
- le chiffre d'affaires est compté dès la création de la commande, et sa définition Olist est provisoire ;
- les KPI sont comptés par date UTC et non par date locale ;
- pas de table curated pour les événements Kafka tant que leur format n'est pas fixé ;
- le décalage d'un lot sur le filtre des retards, à expliquer à l'oral ;
- les tests tournent dans l'image Docker, sans testcontainers, et il n'y a pas encore de CI ;
- l'image Spark est lourde (2,5 Go) ;
- Olist n'a pas d'e-mail : c'est `customer_unique_id` qui est pseudonymisé. Le code postal et la ville restent en clair, car ils servent aux analyses ;
- les commentaires d'avis sont gardés alors qu'ils peuvent contenir un nom ou un numéro de téléphone ;
- 39 horodatages Olist tombent dans l'heure qui se répète au retour à l'heure normale : leur conversion en UTC peut être fausse d'une heure ;
- changer `PSEUDO_KEY` change tous les `customer_key`, il faut alors relancer tout le staging Olist ;
- le feature store est fait de tables Delta, pas d'une base en ligne : à grande échelle, il faudrait une base clé-valeur pour servir les variables ;
- un instantané par mois : une variable peut avoir jusqu'à un mois de retard ;
- le job recalcule tous les instantanés à chaque lancement, en 24 s sur Olist : à plus gros volume, il n'ajouterait que le dernier ;
- les instantanés commencent à 0 h UTC, comme les dates des KPI, et non à minuit à São Paulo ;
- un co-achat est une paire de produits dans une même commande, pas chez un même client sur plusieurs commandes, et une seule commande commune suffit pour garder la paire ;
- la recommandation est prouvée sur Olist, puis servie sur AquaSave sans historique réel : ses chiffres ne valent que pour Olist ;
- l'évaluation mesure un indice, un autre produit de la même commande, et non un clic ou une vente provoquée. Il n'y a ni test A/B ni mesure en ligne ;
- 42 à 45 % des cas sont inatteignables, car les autres produits de la commande n'avaient jamais été vendus. Aucun modèle fondé sur les ventes passées ne peut les trouver ;
- la fenêtre de 365 jours ne gagne que de quelques cas (27 contre 18 et 15) : elle est choisie par la règle, pas parce qu'elle est nettement meilleure ;
- la couverture reste faible : la cascade ne propose que 2,3 à 2,6 % des produits connus à 4 produits, surtout des produits déjà bien vendus ;
- la popularité ne dépend pas du produit consulté, elle ne s'adapte ni à la saison ni à la région du client ;
- les recommandations sont recalculées en entier à chaque lancement (42 s sur Olist, évaluation comprise) ;
- un produit désactivé est écarté au moment de servir, mais sa place n'est pas remplacée : la liste peut compter moins de `limit` produits ;
- le statut des produits est à jour à la dernière copie du catalogue dans le lake, pas à la seconde ;
- la route n'a pas encore de preuve sur données réelles : ses tables AquaSave n'existent qu'à l'étape E6.

## Preuves disponibles

- **T09, arrêt brutal et reprise** (C2.2) : 3 000 commandes sur 3 000, aucune perte, aucun doublon, reprise en 19,6 s, lag maximal de 1 057 messages. Rejouée le 03/12 après le passage à l'ajout : même résultat, reprise en 23,8 s, lag maximal de 1 423 messages. Rejouée le 12/12 avec le KPI sur les commandes confirmées : 3 000 commandes créées, 1 517 refusées au paiement, 1 483 confirmées comptées une fois chacune malgré 649 doublons et 75 confirmations republiées avec un nouvel `event_id` ; chiffre d'affaires identique à Kafka (15 562 710 centimes), reprise en 16,8 s, lag maximal de 2 210 messages (deux messages par commande). Pour la rejouer : `python data/validation/T09/validate.py` depuis la racine du dépôt.
- **Débit d'envoi** (C2.4) : environ 189 000 messages par seconde en local sur un broker.
- **Durée des lots Spark** (C2.4) : environ 2 s en médiane, avec le détail étape par étape dans les logs du service `spark-orders` (`detail=`).
- **Délai entre l'événement et le KPI, avant et après** (C2.2, C2.4) : à 20 commandes par seconde, le p95 depuis l'heure d'événement passe de 28,8 à 17,3 s (lot toutes les 10 s) et de 13,0 à 10,1 s (toutes les 2 s) en remplaçant le `MERGE` par un ajout. Depuis l'envoi dans Kafka, avec l'ajout : p95 de 11,8 s à 10 s, et de 6,4 s à 2 s. Lag maximal de 290 et 234 messages, toutes les commandes vues par l'API. Pour la rejouer : `python data/validation/streaming/validate.py` depuis la racine du dépôt.
- **Événements en retard écartés** (C2.2) : 72 sur 72 lors du test de bout en bout du 30/11.
- **Accès anonyme refusé sur MinIO** (C1.3) : réponse 403 sur le bucket `raw`.
- **Ingestion brute complète** (C1.3, C2.2) : 8 321 messages dans Kafka et dans `raw/kafka_events`, aucun manquant, en trop ou en double, malgré un arrêt brutal du job.

- **Qualité et quarantaine des événements** (C2.3) : sur 9 466 messages en raw, 8 500 en staging, 46 en quarantaine avec leurs motifs et 920 doublons écartés, avec un bilan exact.
- **Rejets cohérents entre KPI et quarantaine** (C2.3) : 72 rejets comptés par le job des KPI, et 72 messages de `orders.events` en quarantaine.
- **Zone raw, staging et rejets du KPI, rejouables** (C1.3, C2.2, C2.3, T13) : les trois contrôles ci-dessus en une commande, malgré l'arrêt brutal de chacun des trois jobs. Sur 90 221 messages, la zone raw est identique à Kafka octet pour octet. Le staging contient exactement les 85 150 `event_id` valides, et la quarantaine les 654 messages invalides avec les mêmes motifs. 4 417 doublons sont écartés, dont 300 renvoyés après coup, et le job des KPI compte 644 rejets, autant que la quarantaine de `orders.events`. Les deux contre-épreuves (déduplication coupée, checkpoint perdu) font échouer la preuve. Rejouée le 04/12 avec les comptes restreints et la comparaison lot par lot : 111 705 messages, 11 lots du KPI identiques à la référence, 1 252 rejets. Pour la rejouer : `python data/validation/raw-staging/validate.py` depuis la racine du dépôt.
- **Provenance et intégrité d'Olist en zone raw** (C1.3, C2.3) : 9 fichiers déposés avec leur manifeste, et 9 empreintes sur 9 identiques entre MinIO, le manifeste et les originaux. Pour le rejouer : `docker compose run --rm load-olist`.
- **Olist en staging** (C2.3, T13) : 1 550 922 enregistrements lus, 1 289 064 chargés, 27 en quarantaine, 261 831 copies exactes écartées et 842 lignes signalées, avec un bilan exact pour chaque table. Les totaux en centavos sont identiques au centavo près aux CSV, et aucun identifiant client en clair ne reste en staging. Le job tourne en une minute environ. Pour le rejouer : `docker compose run --rm stage-olist`.
- **Rapport de qualité Olist** (C2.3, C2.4) : 63 contrôles OK sur 9 tables, aucune alerte, en 40 secondes. Les contrôles entre tables retrouvent exactement les chiffres des scripts d'Ameni. Pour le rejouer : `docker compose run --rm stage-olist`, puis `docker compose run --rm quality-olist`. Le rapport se trouve dans `data/validation/olist-qualite/run-<horodatage>/rapport.md`.
- **Analyse multisource Olist** (C2.3) : le KPI par date et catégorie (18 928 lignes, 13 494 400,74 BRL de chiffre d'affaires) est recalculé indépendamment depuis les CSV en Python pur. Résultat : 0 ligne absente, 0 en trop, 0 différente, 0 doublon. Trois commandes connues (une livrée, une annulée, une achetée après 21 h à São Paulo) sont retrouvées à l'identique. Le script échoue bien si on change une règle : 51 lignes absentes et 392 différentes. Pour le rejouer : `docker compose run --rm curate-olist`, puis la commande indiquée en tête de `data/validation/olist-multisource/validate.py`.
- **Catalogue de données** (C1.3, recette du lake) : 23 jeux de données décrits, 23 tables Delta trouvées, 3 contrôles de recette OK. La contre-épreuve avec une table non décrite fait bien échouer le job. Rejoué le 08/12 : 35 entrées, 82 tables Delta, toutes décrites. Pour le rejouer : `docker compose run --rm build-catalog`. Le catalogue se trouve dans `data/validation/catalogue/run-<horodatage>/catalogue.md`.
- **Time travel** (C1.3, recette du lake) : un incident simulé sur `consumption/olist_sales_daily` change 447 lignes du KPI et fait passer le chiffre d'affaires de 1 349 440 074 à 1 359 164 370 centavos. Il se retrouve en relisant la version précédente, par numéro et par date. `RESTORE` remet la table à l'identique en 8,6 s, et l'historique garde l'incident. Pour le rejouer : la commande indiquée en tête de `data/validation/time-travel/validate.py`.
- **Compaction** (C1.3, C2.4) : à charge égale (12 000 commandes en 20 min), `raw/kafka_events` passe de 148 à 4 fichiers et sa lecture complète de 3 063 à 1 497 ms. `staging/events` passe de 46 à 1 fichier, et sa lecture de 1 433 à 601 ms. Le contenu est identique, vérifié par empreinte. Les écritures batch passent de 24 fichiers à 1. Avec la compaction automatique dans les flux, il reste 7 et 1 fichiers après la même charge, sans perte ni doublon (37 309 messages dans Kafka et en raw). Pour le rejouer : `docker compose run --rm compact-lake`. Le rapport se trouve dans `data/validation/compaction/run-<horodatage>/rapport.md`.
- **Alerte « pic de commandes »** (C2.2, C2.4) : trafic normal de 202 à 300 commandes par minute sans alerte, une minute à 879 juste sous le seuil sans alerte, puis une seule alerte à 1 469 commandes, la valeur exacte d'après Kafka, malgré un arrêt brutal du job pendant le pic. Détection par Spark 5,1 s après le franchissement du seuil, alerte visible dans l'API 9 s après. Pour la rejouer : `python data/validation/alerts/validate.py` depuis la racine du dépôt.
- **API Dashboard** (C2.1, C2.4) : trois fois 401, un 403 et deux 200 comme attendu ; chiffres égaux à un recalcul direct depuis la table pour les trois jours présents (6 000, 2 800 et 27 000 commandes) ; latence p50 de 12,6 ms et p95 de 14,4 ms sur 300 appels, pour un objectif de 500 ms. La preuve échoue bien face à une API au calcul faussé. Pour la rejouer : `docker compose up -d dashboard-api`, puis la commande indiquée en tête de `data/validation/dashboard-api/validate.py`. Rejouée le 12/12 avec le KPI sur les commandes confirmées : mêmes vérifications OK, p95 de 45,5 ms. Sur la vraie pile, 600 commandes envoyées font monter le résumé de 285 commandes et 2 878 560 centimes, exactement les confirmées du producteur (315 refus, 115 doublons et 12 confirmations republiées non comptés).
- **Métriques Prometheus et alertes** (C1.4, C2.4) : 12 métriques collectées. L'exporteur compte 76 235 messages, comme Kafka. Le débit mesuré est de 50,1 messages par seconde pour 50 envoyés, et les 5 appels sans jeton sont comptés en 401. Quand le job des KPI est tué, l'alerte `DataServiceDown` part en 8,9 s, le lag monte jusqu'à 3 035 messages et `KafkaLagHigh` part en 34 s. Après la relance, le lag revient à 0 et les alertes sont levées en 40,7 s, et le KPI a 12 s d'âge. Rejouée le 12/12 avec les noms `aquasave_*` et la jauge `aquasave_service_ready` (13 métriques) : le premier passage est OK, panne détectée en 7,5 s ; le second, sur le code final, détecte la panne en 10,8 s, au-dessus de la cible de 10 s. Avec une collecte et une évaluation toutes les 5 s, le pire cas dépasse 10 s (journal du 12/12). Pour la rejouer : `python data/validation/metriques/validate.py` depuis la racine du dépôt.
- **Coût du contrôle qualité** (C2.4) : environ 19 000 messages par seconde en staging, écritures Delta comprises.
- **Droits par zone du lake** (C1.3) : 8 comptes, 11 tables, 304 tentatives de lecture, d'écriture, de suppression et de liste, toutes conformes au tableau des droits. Rejouée le 08/12 avec `lake-features` : 9 comptes, 13 tables, 396 tentatives conformes, et la contre-épreuve (le compte peut écrire dans tout consumption) trouve 5 écarts. Sans compte : 403 partout. L'API Dashboard lit son KPI (117 lignes) et se voit refuser `raw/kafka_events`. Un job de flux écrit une table Delta en consumption et se voit refuser curated. Aucun service, à part `minio` et `minio-init`, ne reçoit le compte root. La contre-épreuve (écriture donnée à `lake-api`) trouve 5 écarts. Toute la chaîne Olist, la preuve A1 à A3, celle des alertes et celle de l'API repassent avec les comptes restreints. Pour la rejouer : `python data/validation/lake-acces/validate.py` depuis la racine du dépôt.
- **Durée de conservation** (C1.3) : sur 61 jours d'événements bruts avec une adresse e-mail fictive, la purge à 30 jours supprime exactement les 600 lignes trop anciennes et garde les 620 autres. Avant `VACUUM`, les 600 e-mails restent lisibles par time travel ; après, les fichiers des 30 jours purgés sont effacés, et seulement eux, et l'ancienne version n'est plus lisible. Une table écrite il y a moins de 20 s est refusée. Pour la rejouer : la commande indiquée en tête de `data/validation/conservation/validate.py`.
- **Effet d'un réglage sur le lag** (C2.4) : à 150 commandes/s, un lot toutes les 2 s au lieu de 10 fait passer le lag maximal de 1 974 à 1 024 messages, puis de 2 056 à 860 au deuxième run. Le lag médian passe d'environ 1 000 à 440, et le temps au-dessus de 1 000 de la moitié à 0 ou 1 %. 12 partitions au lieu de 3 ne réduisent pas le lag (médian de 433 à 460, puis de 439 à 546) et allongent les lots de 20 à 30 %. Les 72 300 commandes sont comptées exactement dans chaque configuration. Rejouée le 12/12 avec deux messages par commande, à la même charge en messages (75 commandes/s, soit 150 messages/s ; `run-20261212T211452Z`) : un lot toutes les 2 s au lieu de 10 fait passer le lag maximal de 1 849 à 538 messages, le médian de 904 à 299, et le temps au-dessus de 1 000 de 41 % à 0 %. 12 partitions ne font toujours pas mieux (maximal 585, médian 351) et allongent les lots de 890 à 1 203 ms. Les 17 340 commandes confirmées sont comptées une fois chacune dans chaque configuration. Pour la rejouer : `python data/validation/lag/validate.py` depuis la racine du dépôt.
- **Objectifs de latence, de débit et de capacité** (C1.3, C2.4) : 7 objectifs atteints sur 9. Manqués : 6,4 s de latence pour 5 s, et 40,7 s de reprise après une minute de panne à 50/s pour 30 s. Rattrapage à 1 057 messages/s pour 500 visés (1 516 au run précédent, sur un historique plus court). 140 octets par événement en raw et 129 en staging : la conservation prévue demande 21 Go à 5 événements/s, et le disque de la démo tiendrait environ 114 événements/s en moyenne. Pour le rejouer : `python data/validation/objectifs/validate.py` depuis la racine du dépôt.
- **Feature store Olist** (C2.3, C2.4) : 25 instantanés mensuels, du 1er octobre 2016 au 1er octobre 2018. Les 339 143 lignes de variables et les 76 502 paires de co-achat sont identiques à un recalcul indépendant depuis les CSV : 0 absente, 0 en trop, 0 différente. La contre-épreuve, des instantanés qui voient un jour de trop, trouve 991 lignes en trop et 8 297 différentes, ainsi que 226 paires en trop et 14 différentes. Le job tourne en 24 s et passe ses 6 contrôles. Le compte de l'API lit les variables et les co-achats d'un produit en 27,3 ms en médiane et 31,6 ms au p95. Pour la rejouer : `docker compose run --rm curate-olist`, puis `python data/validation/features/validate.py` depuis la racine du dépôt.
- **Modèle de recommandation Olist** (C2.3, C2.4) : sur une fiche produit, à 4 produits, la cascade co-achat, catégorie, popularité réussit 10,2 % des cas (intervalle de 8,8 à 11,9 %) à la coupure du 1er mars 2018 et 7,4 % (6,1 à 8,9 %) au 1er juin, contre 1,8 % et 0,5 % pour la popularité, sur 1 478 et 1 360 cas. La fenêtre de popularité, l'évaluation (12 lignes), le modèle servi et les 329 520 recommandations sont identiques à un recalcul indépendant depuis les CSV. La contre-épreuve, un modèle qui lit l'instantané du mois suivant, fait passer la cascade à 37,3 % et 38,2 % : la preuve la détecte. Le job tourne en 42 s et passe ses 7 contrôles. Pour la rejouer : `docker compose run --rm curate-olist`, puis `python data/validation/reco/validate.py` depuis la racine du dépôt.

Les 138 tests automatiques se lancent avec `docker build -t market-data data && docker run --rm market-data pytest -q`. Les 63 tests de l'API Dashboard se lancent avec `docker build -t market-dashboard-api data/api && docker run --rm market-dashboard-api pytest -q`.

## La suite

1. Ouvrir la PR de la structure du dépôt et prévenir Ikram et Ameni.
2. Passer les questions ci-dessus en réunion d'équipe.
3. Envoyer les règles de qualité Olist et le rapport à Ameni pour validation.
4. Plus tard, pour descendre sous 5 s : essayer un lot par seconde, réduire le coût fixe d'un lot (surtout l'écriture Delta sur MinIO), et refaire la mesure sur une machine moins chargée. Éviter le double calcul du test « lot vide » ne fait gagner que 0,1 à 0,2 s par lot.
5. Respecter la cible de 10 s pour détecter une panne (énoncé, rôle admin) : la preuve du 12/12 l'a manquée une fois (10,8 s). Une collecte et une évaluation des règles toutes les 5 s ne la garantissent pas ; piste : 2 ou 3 s pour les cibles data, puis rejouer la preuve plusieurs fois.
6. Tester le taux de rupture sur le vrai service Inventory d'Ameni (décision 97), puis ajouter Inventory au compose racine à la fusion. Après, les produits bientôt en rupture et l'alerte de rupture proche, avec un seuil de stock bas et les événements de stock.
7. Donner à Ikram `data/prometheus/` pour le Prometheus et le Grafana d'`observability/`, avec au moins deux indicateurs par rôle.
8. Faire relire les ADR-003, ADR-005 et ADR-006 par l'équipe, et valider avec Ikram le tableau des droits du lake.
9. Lot 5 : le passage sur AquaSave, quand les vraies commandes et le catalogue seront là (E6).
