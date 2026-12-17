# AquaSave — validation obligatoire du 16 décembre 2026

**Décision de publication.** Les services métier peuvent être évalués directement. L’accès depuis la Gateway publiée reste bloqué. Sur GET et POST /v1/orders, elle répond 401 au JWT admin commun. L’espace client reste fermé. Aucun test de cette recette ne démontre la haute disponibilité.

## Base contrôlée et isolation

| Source | SHA de l’archive testée |
|---|---|
| Ameni, feature/olist-etl | e2c8e7147da89cece22d32e4f8c04cd802c03b86 avec le correctif obligatoire |
| Ikram, ikram-feature | b738d33f4f7abde0ee1e2840dafe01cf46b2c016 |
| Idriss, feat/data-platform | 3d4ba96a76991e089a908b98d8fa6983b8179044 |

Le fetch et la comparaison ls-remote ont confirmé la publication du commit d’harmonisation e2c8e71 après 026de43, 9a932f5 et 8898bbf. L’index était vide. Le workspace réintroduisait des rôles obsolètes dans les trois services et leurs tests. InventoryPermissionsIntegrationTest.java était supprimé localement. Les différences et fichiers locaux ont été sauvegardés hors dépôt avant intervention. Le test et les appels techniques ont été rétablis depuis HEAD. Les deux lots SmartStock restent dans le workspace, sans benchmark.

La recette bc5323a954a907f3ab utilise des archives Git sans SmartStock, un réseau dédié sans ports publiés, des identifiants générés et le seul broker du Compose Data. Les scripts de validation pilotent les appels par docker compose exec. Le client de test s’exécute dans le conteneur Gateway et contacte directement chaque API métier avec un JWT signé pour la recette. Une requête vers le processus Gateway est identifiée séparément dans [checks.txt](preuves-finales/checks.txt). Voir [les services démarrés](preuves-finales/state.txt). Les anciens rapports docs/preuves-bc1 et validation-integration-finale-ameni restent des preuves historiques.

## JWT et autorisations

Les trois services exigent HS256, AQUASAVE_JWT_SECRET d’au moins 32 octets, iss aquasave-gateway, aud aquasave-api, sub non vide, iat et exp entiers, durée maximale 900 s et roles en liste non vide. Liste invalide, rôle inconnu, claim singulier, expiration, signature, audience ou émetteur incorrects donnent 401. Refus de permission en 403. Les refus sont journalisés sans jeton. L’union des permissions humaines s’applique aux rôles ordinaires. Un compte technique doit porter uniquement service_account, avec son sub réservé. Le rôle customer associé à d’autres droits est refusé.

| Identité | Orders | Payments | Inventory |
|---|---|---|---|
| admin | lecture, création | lecture, création | toutes les routes métier |
| analyst | lecture | refus | lecture stock et entrepôts |
| logistics | lecture | refus | lecture et gestion du stock, entrepôts et réservations |
| catalog_manager, customer | refus | refus | refus |
| service_account avec sub orders | refus | POST uniquement | réservation, confirmation, libération |
| service_account avec sub dashboard | refus | refus | GET /v1/inventory uniquement |
| sujet technique inconnu, technique combiné à admin, sub réservé sans rôle technique | refus | refus | refus |

Le cahier des charges AquaSave p. 6 et Projet_final_Market.docx indiquent GET Orders pour analyst et logistics. Ces lectures donnent 200 et le POST analyst donne 403. Le périmètre technique est restreint aux appels réellement requis par sujet selon l’accord du 16 décembre. Le script seed_catalog.py exige désormais un jeton brut AQUASAVE_INVENTORY_TOKEN avec les droits logistics ou admin pour son mode écriture. Aucun chargement de démonstration dans les bases existantes.

**Ikram.** services/security.py renvoie Principal(username, role) depuis AQUASAVE_ACCOUNTS. Aucune liaison de confiance vers orders.customers.id ni rôle customer publié. Aucun identifiant ne peut être déduit du login. La liste avec customer_id 1 puis 2, le détail 1 et la pagination filtrée sont refusés à customer après création d’une commande. La lecture autorisée de ses propres commandes reste impossible. La Gateway doit provisionner une association unique et vérifiée entre sujet stable et client, réserver orders et dashboard, émettre roles et convenir du transport signé de la clé client ou d’une résolution serveur. Orders pourra alors imposer la propriété en SQL avant pagination, contrôler détail et création et tester deux propriétaires réels.

La Gateway conserve /auth/token, des permissions historiques et un GET Payments au format UUID face à un identifiant entier. Il manque notamment GET /v1/inventory, PUT Inventory et la confirmation de réservation dans ses routes publiées. Le frontend lit data.role dans session.jsx et session.role dans catalog.jsx. Vérification statique, sans recette navigateur. Aucun compte de compatibilité ni conversion implicite en admin. Les composants des collaborateurs restent inchangés.

**Idriss.** Le Dashboard signe son propre JWT de 60 s pour Inventory. Le proxy inventory-reader est retiré de la pile. L’API Data vérifie iss, aud et roles, mais sa liste require ne rend pas iat obligatoire pour les jetons entrants. Le secret HS256 partagé donne un pouvoir de signature à chaque détenteur. Les rôles techniques et la gestion des clés doivent rester contrôlés hors de ce réseau de test.

## Résultats des tests

[Extraits mesurés et empreinte du patch](preuves-finales/tests.json). Les deux colonnes portent sur des périmètres différents et ne se cumulent pas.

| Suite | Base obligatoire isolée | Workspace avec les lots locaux |
|---|---:|---:|
| Inventory Maven | 115 | 147 |
| Orders pytest | 48 | 48 |
| Payments pytest | 64 | 64 |
| Contrats unittest | 11 | 12 |
| Tests hors ligne | 18 | 18 |

Les contrats des trois services ont passé le contrôle de dérive. Les tests de permissions couvrent les combinaisons de rôles, les anciens rôles, les comptes réservés et l’absence de privilèges implicites. Les tests d’erreur PG-T06 ont d’abord échoué deux fois sur une extraction sans fichier privé. La simulation remplace maintenant seulement la lecture de ce fichier dans ces deux tests. Le validateur réel reste inchangé. Le patch final a été appliqué à une nouvelle archive, comparé aux sources exécutées puis les 18 tests hors ligne ont été rejoués. La dernière modification concernait uniquement leur isolation.

## Preuves par critère

La [matrice du dépôt](rncp-bc1-evaluation-matrix.md), le cahier AquaSave p. 6–8 et le sujet Market ont été relus. La grille autonome RNCP40875 BC1 EC1 n’a pas été retrouvée dans les documents accessibles. Les associations suivantes reprennent les six critères de la matrice locale. Elles ne constituent pas une certification.

| Critère | Preuve vérifiée | Portée et limites |
|---|---|---|
| C1.1 | Initialisation SQL 00, 03, 05 à 14, rôles séparés, restauration et [contrôles](preuves-finales/checks.txt) | 25 partitions, 3 index nommés, 19 contraintes FK ou CHECK dans olist. SELECT sur inventory.stock sous orders_service refusé. |
| C1.4 | Sondes et Prometheus avant, pendant et après arrêt de PostgreSQL | Les trois /health restent 200, /ready passe de 200 à 503 puis 200. up reste à 1 et aquasave_service_ready suit 1, 0, 1. Pas de bascule entre nœuds. |
| C2.1 | OpenAPI, code JWT, tests de permissions et appels Catalog | Refus analyst en écriture. Gateway et propriété client encore bloquées. |
| C2.2 | Saga, Outbox, pannes Payments et Kafka, lecture des partitions et Delta | Une seule instance Kafka. Livraison au moins une fois. Le test de panne ne simule pas tous les points de crash. |
| C2.3 | [Qualité](preuves-finales/quality.json), [charge](preuves-finales/load1.json), [rejeu](preuves-finales/load2.json) | Neuf CSV réels, six tables historiques, aucun ajout au rejeu. Les démonstrations de Saga utilisent un jeu distinct. |
| C2.4 | Réconciliation, seuil de stock, KPI, tests et [benchmarks documentés](benchmark-performance.md) | Les mesures de performance publiées sont relues. Aucune nouvelle promesse de débit, de p95 ou de temps de reprise. |

### PostgreSQL, Olist et performances

Le [schéma](postgresql-canonical-schema.md), la [stratégie](postgresql-migration-strategy.md) et le [guide de sauvegarde](postgresql-backup-restore.md) décrivent des lots historiques. Pour cette recette, les migrations 08–10 créent les Outbox, 11 persiste la corrélation, 12 ajoute les contrôles de livraison Inventory, 13 réduit les privilèges, 14 crée olist. Utiliser uniquement une base neuve. La migration 05 reconstruit les tables. Le Compose autonome antérieur ne provisionne pas les rôles de la recette commune.

La vérification pg_dump -Fc et pg_restore --exit-on-error vers verification_bc1 a reproduit la ligne dump_restore de checks.txt. Les champs sont, dans l’ordre, commandes et paiements métier, commandes, lignes et paiements Olist, partitions, index ciblés, publications Inventory, Orders et Payments. Les deux résultats valent 4, 3, 99 441, 112 650, 103 886, 25, 3, 12, 8 et 3. Les scripts PowerShell d’exploitation n’ont pas été exécutés sur les bases existantes.

Olist passe 63 contrôles. Les 451 464 insertions comprennent 99 441 clients, 99 441 commandes, 112 650 lignes, 103 886 paiements, 32 951 produits et 3 095 vendeurs. Les contrôles EXCEPT ALL dans les deux sens portent sur toutes les colonnes projetées. Conservation des identifiants historiques, des huit statuts, dates et centavos BRL. Décision de chargement pour cette preuve, conserver les lignes signalées par Data, quarantainer les rejets en amont et exclure l’historique des ventes EUR. Écart de paiement au-delà d’un centavo pour 264 montants supérieurs et 39 inférieurs. 775 commandes sans article et une sans paiement. La politique de lecture MinIO est dans scripts/bc1/reader.py.

Les trois JSON sous docs/preuves/validation ont le statut OK et leurs contrôles sont positifs. postgres_performance.json donne 0,571 puis 0,030 ms de médiane avant et après index sur 240 000 commandes. postgres_load.json contient les lectures et écritures pour 1, 10, 25 et 50 clients. etl_benchmark.json donne 7,213029 s, 0,764782 s et 0,219194 s pour INSERT individuel, lots et COPY. Le SHA-256 du CSV réel de 112 650 lignes correspond au rapport. Les quatre SVG régénérés depuis les JSON sont identiques octet pour octet. Les CSV Olist restent locaux. Aucun CSV de résultats distinct n’est requis par le générateur. Les benchmarks ne sont pas relancés pendant le streaming pour éviter de confondre les conditions de mesure.

Le parcours couvre les cas T02 à T07 et T11 dans les limites ci-dessus. La Saga reste mono-produit. La commande multi-lignes T01, les traces distribuées, la CI collective et l’interface complète doivent être distinguées des preuves locales. La [recette Kafka antérieure](validation-kafka.md) décrit les fondations Saga et Outbox.

## Parcours final et reprise

| Appel ou mesure | Résultat dans le projet isolé |
|---|---|
| Produit 101, 5 unités à 750 centimes | 201 confirmed, rejeu 200 identique |
| Après ajustement à 30, demande de 27 | 201 released après refus du paiement, rejeu 200, stock revenu à 30 |
| Payments arrêté, demande de 5 | 503 reserved, puis 200 confirmed après redémarrage de Payments et Orders. Corrélation 0977ecbb-b6c4-41a7-8e08-89d4221b2b12 inchangée. |
| Prix 751 et produit 999 | 409 price_mismatch et 404 product_not_found sans commande supplémentaire |
| Demande de 26 pour 25 disponibles | Deux 409 stock_rejected pour la commande 4, aucun nouveau paiement ni réservation |
| Kafka arrêté, ajustement de 25 à 4 | Deux UUID en attente puis récupérés à l’identique |
| Dashboard | 2 ventes, 7 500 centimes EUR, 1 produit en rupture sur 2 et alerte rupture_proche. Entrepôt 1 à 4 unités sur 1 000, soit 0,4 %. |

Les [23 UUID Outbox](preuves-finales/published.json) correspondent aux [23 messages Kafka](preuves-finales/proof.json). Huit Orders, trois Payments, huit Inventory et quatre Logistics. Le validateur Data contrôle chaque enveloppe. Les clés et corrélations sont contrôlées par commande. Les premiers contrôles raw/staging ont échoué à 21/0, 23/21 et 23/21. Après le lot suivant, chaque triplet topic, partition, offset concordait à 23/23, zéro en quarantaine. Prometheus retrouvait 12 publications Inventory incluant Logistics, 8 Orders, 3 Payments, zéro en attente et zéro erreur active. Avant les redémarrages des API, les compteurs et observations de durée indiquaient chacun 16 appels Orders, 13 Payments et 16 Inventory. Les jobs dédiés aux alertes de paiement ne font pas partie de cette recette.

## Reproduction sans toucher au workspace

PowerShell depuis le dépôt, Docker Compose v2 en mode Linux, Python 3, Git, tar, JDK 21 et neuf CSV locaux. Ces commandes supposent les trois références Git indiquées plus haut. Le patch local est un moyen de transport hors historique. Le dossier temporaire reçoit les sources obligatoires uniquement. Le script run.py reconstruit les images, attend les dépendances, exécute les pannes et ferme son projet dans finally. Conserver les sorties filtrées, jamais le Compose privé.

```powershell
$repo = $PWD.Path
$base = "e2c8e7147da89cece22d32e4f8c04cd802c03b86"
git fetch --all
git ls-remote --heads origin
$work = Join-Path $env:TEMP ("validation-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory "$work/src" -Force | Out-Null
git archive $base -o "$work/base.tar"
tar -xf "$work/base.tar" -C "$work/src"
Push-Location "$work/src"
git apply --check "$repo/bc1-obligatoire.patch"
if ($LASTEXITCODE) { throw "Patch incompatible" }
git apply "$repo/bc1-obligatoire.patch"
New-Item -ItemType Directory data/raw/olist -Force | Out-Null
Copy-Item "$repo/data/raw/olist/*.csv" data/raw/olist
$previous = $env:GIT_DIR
try {
    $env:GIT_DIR = "$repo/.git"
    python scripts/bc1/run.py
    if ($LASTEXITCODE) { throw "Recette en erreur" }
} finally {
    $env:GIT_DIR = $previous
}
Pop-Location
```

Après publication du correctif, une exécution depuis la branche intégrée nécessite seulement les CSV, le fetch et python scripts/bc1/run.py. Vérifier explicitement les lignes Gateway official admin dans checks.txt. Le pilote accepte une réponse d’incompatibilité pour permettre la suite des tests. La réussite du pilote ne certifie pas la Gateway.

Pour les tests hors Docker Compose, les environnements virtuels existants de chaque service ont été réutilisés. Orders lance également le Catalog de l’archive Ikram. Dans son environnement de test, les versions complémentaires observées sont pymongo 4.20.3, strawberry-graphql 0.345.3, opentelemetry-sdk et opentelemetry-exporter-otlp-proto-http 1.46.1. Les dépendances de l’image Catalog sont celles de la branche Ikram. Le test des contrats isolés utilise les interpréteurs du dépôt, les fichiers de l’extraction et une substitution en mémoire de service_python. Les fichiers d’Ikram sont temporaires.

```powershell
git archive origin/ikram-feature services/catalog services/security.py services/telemetry.py -o "$work/ik.tar"
tar -xf "$work/ik.tar" -C "$work/src"
Push-Location "$work/src"
$env:OUTBOX_ENABLED = "false"
Push-Location services/inventory
.\mvnw.cmd -B -ntp package
Pop-Location
foreach ($s in "payments","orders") {
    Push-Location "services/$s"
    & "$repo/services/$s/.venv/Scripts/python" -m pytest -q --tb=short
    Pop-Location
}
python -m unittest discover -s tests
& "$repo/contracts/.venv/Scripts/python" -c "import sys,unittest,pathlib; sys.path.insert(0,'scripts'); import export_openapi as e; e.service_python=lambda s:pathlib.Path(sys.argv[1])/'services'/s/'.venv/Scripts/python.exe'; sys.exit(not unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('contracts')).wasSuccessful())" "$repo"
Pop-Location
.\contracts\.venv\Scripts\python scripts/export_openapi.py --check
```

Pour reproduire les performances hors charge concurrente, suivre [le protocole](benchmark-performance.md) avec les deux scripts locaux complémentaires dans une copie de travail. Utiliser --output avec une nouvelle destination pour préserver les JSON existants. La génération des SVG lit les JSON aux chemins standards. Les commandes pg_dump, pg_restore et la sélection de contrôle sont dans restore() de scripts/bc1/check.py.

## Publication sélective

Publier les versions du patch appliqué à e2c8e71 pour les 12 fichiers suivants. Ne pas prendre les versions complètes du workspace de ServiceFilter.java et contracts/test_openapi.py, qui incluent SmartStock.

```text
contracts/test_openapi.py
scripts/bc1/check.py
scripts/bc1/complete.py
scripts/bc1/evidence.py
scripts/bc1/inventory_reader.py
scripts/bc1/run.py
scripts/seed/seed_catalog.py
services/aquasave_runtime.py
services/inventory/src/main/java/fr/aquasave/inventory/ServiceFilter.java
services/inventory/src/test/java/fr/aquasave/inventory/InventoryPermissionsIntegrationTest.java
tests/test_catalog_seed.py
tests/test_validation.py
```

Ajouter les 15 fichiers suivants depuis le workspace. Les six premiers sont les compléments des benchmarks locaux absents de la référence distante.

```text
scripts/seed/benchmark_etl.py
scripts/seed/render_benchmark_charts.py
docs/assets/etl_load_throughput.svg
docs/assets/etl_load_time.svg
docs/assets/postgres_load_latency.svg
docs/assets/postgres_load_tps.svg
docs/preuves-finales/checks.txt
docs/preuves-finales/load1.json
docs/preuves-finales/load2.json
docs/preuves-finales/proof.json
docs/preuves-finales/published.json
docs/preuves-finales/quality.json
docs/preuves-finales/state.txt
docs/preuves-finales/tests.json
docs/validation-finale-ameni.md
```

Exclure les patchs de transport, les sorties temporaires PG-T06, les fichiers locaux des collaborateurs, les CSV sources, les secrets et les lots SmartStock. Aucun changement de branche ou d’identité, aucune indexation, aucun commit ni envoi. Les cinq conteneurs préexistants étaient toujours actifs après la recette.
