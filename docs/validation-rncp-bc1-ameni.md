# AquaSave — recette RNCP40875 BC1 EC1 du 16 décembre 2026

**Résultat fonctionnel.** Deux ventes de 3 750 centimes EUR, un refus compensé, une reprise après panne et aucun double comptage. Le Dashboard a obtenu le stock courant depuis Inventory, avec une référence en rupture sur deux. Les neuf fichiers Olist réels ont alimenté le staging. La projection historique dans PostgreSQL contient **451 464 lignes**, sans ajout au deuxième passage. L'accès des clients à leurs propres commandes reste fermé en attendant le contrat d'identité.

## Versions et périmètre

Travail local sur `feature/olist-etl`, base `dbd3a3ac8707ac204de8a7f9f5c3d090d9b4510e`. Lecture de la [recette précédente](validation-integration-finale-ameni.md), récupération des références Git et extraction par `git archive`. La recette utilise les services métier du répertoire de travail. Elle n'intègre aucune fusion.

- Ikram, `origin/ikram-feature` à `b738d33f4f7abde0ee1e2840dafe01cf46b2c016`. Sources de référence dans `services/security.py`, `services/gateway/app.py` et `observability/prometheus`.
- Idriss, `origin/feat/data-platform` à `2b7beb9cabe6d20deac1aa681c96650eccfd74c3` pour le premier essai. Nouvelle référence observée et vérifiée contre GitHub pendant la recette, `555a536261a76aa747fcf56e220987512bc1efad`. Elle retire une option Kafka facultative de Spark et change la gestion mémoire. Aucun changement dans le contrat Olist de `docs/data/integration/ameni.md` ni dans les transformations Olist.

### Index des preuves

Correspondance proposée pour retrouver les éléments du dossier. L'évaluation appartient au jury.

| Compétence | Réalisation et vérification |
|---|---|
| C1.1 | Initialisation PostgreSQL isolée, migrations 11 à 14, [rôles](../database/postgres/13_bc1_roles.sql), [clés et contraintes](../database/postgres/14_olist.sql). |
| C1.4 | [Disponibilité, compteurs et latences collectés](preuves-bc1/reprise-run.txt), comparaison avant, pendant et après panne. |
| C2.1 | [Contrats OpenAPI](../contracts/openapi), [authentification, filtres et permissions](../scripts/bc1/check.py), appels directs et Gateway. |
| C2.2 | [Déploiement](../scripts/bc1/complete.py), [19 conteneurs en service](preuves-bc1/reprise-state.txt), [identifiants Outbox](preuves-bc1/reprise-published.json), [messages, offsets et tables Delta](preuves-bc1/reprise-proof.json). |
| C2.3 | [Contrôles des neuf sources](preuves-bc1/qualite.json), [chargement](../scripts/bc1/load.py), [premier passage](preuves-bc1/olist1.json) et [rejeu](preuves-bc1/olist2.json). |
| C2.4 | [Contrôles indépendants des KPI, des alertes et de Prometheus](../scripts/bc1/evidence.py), [résultats des suites](preuves-bc1/tests.json). |

## Supervision et sécurité

Les trois API exposent GET /health pour la vie du processus, GET /ready pour une requête PostgreSQL et la présence de la clé JWT, GET /metrics pour Prometheus. La disponibilité ne teste pas toutes les dépendances HTTP. L'accès à la supervision est interne au réseau de recette, sans authentification. Ne pas publier ces routes sur Internet.

Prometheus v3.5.0 utilise la configuration d'Ikram avec découverte par fichier, intervalle 5 s et délai 4 s. Les trois cibles sont interrogées via /api/v1/query. Les appels métier alimentent `aquasave_http_requests_total` par classe de statut et `aquasave_http_request_duration_seconds` en secondes. Les sondes ne gonflent pas ces mesures.

| Mesure dans bc1612b | Avant | PostgreSQL arrêté | Après reprise |
|---|---|---|---|
| /health des trois API | 200 | 200 | 200 |
| /ready des trois API | 200 | 503 | 200 |
| up par cible | 1 | 1 | 1 |
| aquasave_service_ready par cible | 1 | 0 | 1 |
| Requêtes et observations de durée, Orders / Payments / Inventory | 12 / 9 / 9 | 12 / 9 / 9 | 12 / 9 / 9 |

La jauge `aquasave_outbox_events` relit les tables au moment de la collecte. Après rattrapage, 12 publications Inventory dont 4 Logistics, 6 Orders, 3 Payments, zéro en attente, zéro erreur active et zéro rejet Inventory. Le champ retries additionne attempts conservé en base, sans historique indépendant des lignes. Valeurs indisponibles indiquées par NaN en cas de panne. Ces agrégations parcourent les Outbox, à mesurer avant montée en charge.

Les trois API vérifient la signature HS256, une clé d'au moins 32 octets, iss aquasave-gateway, aud aquasave-api, sub, role, iat et exp avec une durée maximale de 900 s. Les permissions viennent de la matrice du rôle. Un scope fourni séparément ne confère aucun droit. Absence de jeton, mauvaise signature, émetteur ou audience incorrects, expiration, durée excessive et rôle customer inconnu donnent 401. Un viewer authentifié reçoit 403. Les opérateurs autorisés ont obtenu 200 sur la liste Orders et les entrepôts via Gateway. Le compte orders_service peut lire et écrire le stock et demander un paiement.

**Décision à prendre avec Ikram.** La matrice ne contient aucun rôle customer. Il faut définir qui associe le sujet signé à la clé client, la source fiable de cette association et les droits sur liste, détail et création. Les accès clients restent refusés, y compris à leurs propres commandes. Le filtre customer_id est réservé aux opérateurs Orders, qui peuvent consulter plusieurs clients. Aucun test de lecture autorisée par le propriétaire n'est possible avec cette matrice. Autre divergence, la Gateway attend un UUID pour le détail Payments alors que l'API attend un entier. Le succès de la Saga passe par les appels internes. Il ne valide pas cette route de détail via Gateway.

Le Dashboard utilise encore roles au pluriel et un jeton analyst séparé. Pour le stock, un [adaptateur privé](../scripts/bc1/inventory_reader.py) accepte uniquement GET /v1/inventory et obtient un jeton Gateway logistics_operator. Ce rôle peut aussi écrire dans Inventory. Un scope de lecture seule pour Data reste à convenir. Le compte MongoDB de recette est celui d'initialisation. La signature symétrique partagée et les variables temporaires du Compose sont adaptées à cette recette locale. Le moindre privilège intégral et une authentification unique de bout en bout restent à établir.

Les relays SQL utilisent trois comptes séparés avec lecture et mise à jour des colonnes de livraison. Inventory conserve aussi les droits de publication pour son mode intégré, désactivé ici. Le chargeur lit six préfixes Delta avec le compte MinIO olist-read et dispose de SELECT et INSERT sur le schéma historique. Contrôles PostgreSQL négatifs pour USAGE de payments par olist_loader, DELETE de orders.orders par orders_service et SELECT de inventory.stock par inventory_relay.

## Parcours conteneurisé

La configuration privée est dérivée du Compose racine Data. Un seul Kafka KRaft sur kafka:9092, trois partitions par topic, un seul broker. PostgreSQL, MongoDB, MinIO, Gateway, Catalog, API métier, relays autonomes, Prometheus, adaptateur, Dashboard, ingest-raw, stage-events, spark-orders et spark-alerts tournent dans Docker. Les pilotes de test exécutés depuis Windows appellent les services dans leurs conteneurs. Les fixtures suivantes concernent uniquement la Saga.

| Scénario | Observation |
|---|---|
| Commande 1, 5 unités à 750 | 201 confirmed, rejeu 200 identique |
| Stock porté à 30 puis commande 2, 27 unités | 201 released après refus du paiement, rejeu 200 identique |
| Commande 3, 5 unités avec Payments arrêté | 503 reserved, puis 200 confirmed après redémarrage de Payments et Orders. Même corrélation avant et après. |
| Kafka arrêté, stock de 25 à 4 | Deux UUID en attente, puis les mêmes publiés après reprise. |
| Réconciliation | Trois commandes, trois réservations, trois paiements. 21 UUID publiés retrouvés dans Kafka, 21 triplets topic, partition, offset dans chaque table raw et staging. Quarantaine vide. |

Chaque enveloppe est contrôlée par le validateur Data, avec vérification de la clé, du topic, de la corrélation, des types par commande et de warehouse_id dans les articles. Séquence de disponibilité 15, 15, 30, 3, 30, 25, 25, 4. Totaux physiques 15, 30, 25, 4. L'API indique 2 commandes, 7 500 centimes EUR, stock disponible à la lecture, 50 % de rupture et alerte rupture_proche. Les jobs dédiés aux pics et échecs de paiement n'ont pas été lancés. Leurs sources sont indiquées indisponibles. Pas de mesure de performance sous charge ni de preuve de livraison exactement une fois.

**Incidents observés.** Premier projet bc1612, montage PostgreSQL initial corrigé, puis lancement manuel du script 99, premier timeout Gateway 504 lors de la panne Payments. Après limitation des délais DNS d'Orders, le rejeu a donné 503 puis 200. [Capture initiale](preuves-bc1/initial-proof.json) et [UUID](preuves-bc1/initial-published.json). Deuxième projet bc1612b, configuration Compose au nouveau SHA Data, mêmes images que le premier projet. Les scripts 98 et 99 ont fonctionné au démarrage à froid et la panne a donné directement 503. Première lecture Delta à 21 lignes brutes et 15 en staging, puis 21 et 21 après traitement du lot suivant.

## Réconciliation Olist

Les scripts historiques scripts/seed/analyze_olist.py et validate_olist.py analysent les CSV. Aucun chargeur relationnel complet trouvé sur la branche de départ. Le contrôle local des quatre relations commandes-clients, lignes-commandes, lignes-produits et paiements-commandes a trouvé zéro référence absente. Faute d'export relationnel prêt à importer dans la branche Data, lecture du staging Delta contrôlé produit par load-olist, stage-olist et quality-olist. Les neuf CSV locaux sont montés en lecture seule. 63 contrôles réussis, aucune alerte. Géolocalisation, 1 000 163 lignes lues, 261 831 copies écartées, 27 en quarantaine et 738 305 chargées en staging.

| Table PostgreSQL | Source et cible | Insérées au rejeu | Différences |
|---|---:|---:|---:|
| customers | 99 441 | 0 | 0 |
| orders | 99 441 | 0 | 0 |
| order_items | 112 650 | 0 | 0 |
| payments | 103 886 | 0 | 0 |
| products | 32 951 | 0 | 0 |
| sellers | 3 095 | 0 | 0 |

La paire de preuves olist1 et olist2 vient de la base vide bc1_replay sur PostgreSQL isolé. Chaque passage contrôle la date du staging et la volumétrie, prend un verrou transactionnel, charge par COPY dans des tables temporaires puis compare toutes les colonnes projetées dans les deux sens par EXCEPT ALL. Une différence annule la transaction. Aucun rejet supplémentaire dans PostgreSQL. Pas d'écrasement d'un historique divergent.

Le schéma olist préserve les identifiants texte de 32 caractères, la clé client pseudonymisée par Data, les huit statuts, les dates de staging métier en UTC, les valeurs manquantes autorisées et les montants BRL en centavos. Les achats vont du 5 septembre 2016 au 17 octobre 2018. Les produits et vendeurs servent de références. Les avis, traductions et coordonnées restent dans le lake. Aucun mélange avec les identifiants entiers, les règles de paiement et les KPI EUR de la Saga.

Totaux en centavos, 1 359 164 370 pour les articles, 225 190 954 de port et 1 600 887 212 payés. 98 089 égalités strictes, 98 362 avec la tolérance Data de ±1 centavo. Les 264 paiements supérieurs, 39 inférieurs, 775 commandes sans articles et une sans paiement correspondent exactement au rapport Data. Les anomalies de dates et paiements signalées en amont sont conservées. Les montants ne sont pas corrigés et les écarts ne sont pas interprétés comme des ventes.

## Reproduction depuis la racine

Prérequis pour la recette commune, Python 3, Git, tar, Docker Compose v2 en mode Linux et les neuf CSV dans data/raw/olist. Accès aux dépendances de construction requis. Utiliser les références indiquées pour comparer les versions. Un nouveau fetch peut ramener d'autres versions.

```powershell
git fetch --all
git ls-remote --heads origin
python scripts/seed/validate_olist.py
python scripts/bc1/run.py
```

Le [pilote](../scripts/bc1/run.py) crée un projet aléatoire dans le répertoire temporaire, construit les images et exécute les jobs, les deux charges, les pannes et les contrôles. Les sorties utiles sont quality, load1.json, load2.json, checks.txt, state.txt, published.json et proof.json. Le pilote attend la convergence Delta, puis retire les ressources du seul projet et ses fichiers de secrets. Garder le dossier privé. Ne pas publier les journaux bruts ou la configuration générée. Les images et caches de compilation peuvent rester sur la machine.

Le Compose historique docker-compose.integration.yml est autonome. Il requiert désormais AQUASAVE_JWT_SECRET fourni au processus et conserve les rôles antérieurs via les migrations jusqu'à 12. Il a fait l'objet d'un contrôle de configuration uniquement. Ne pas le superposer à Data ni exécuter les migrations sur une base existante pour cette recette.

### Suites locales

Environnements virtuels existants avec les dépendances des trois services, du Catalog local et des contrats, JDK et Docker disponibles. Depuis PowerShell, exécuter la suite Maven avant Orders, qui utilise son JAR.

```powershell
$env:OUTBOX_ENABLED = "false"
Push-Location services/inventory
.\mvnw.cmd -B -ntp package
Pop-Location
foreach ($service in 'orders','payments') {
    Push-Location "services/$service"
    .\.venv\Scripts\python -m pytest -q --tb=short
    Pop-Location
}
python -m unittest discover -s tests
.\contracts\.venv\Scripts\python scripts/export_openapi.py --check
.\contracts\.venv\Scripts\python -m unittest discover -s contracts
```

Inventory 110 tests, Orders 48, Payments 64, tests locaux 17, contrats 10. Les tests de services emploient leurs propres bases jetables. La preuve du fonctionnement des rôles de la migration 13 vient du projet Docker commun. Les contrôles PG-T06 du rapport antérieur ne sont pas recomptés ici.
