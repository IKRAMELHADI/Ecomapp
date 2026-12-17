# Publication AquaSave

La branche de publication copie l’état validé de `42957af` sur
`origin/main` et garde le travail des trois membres. La boutique, ses
24 WebP, les deux thèmes, le récit, Qwen et son repli, les comptes
clients et les règles de propriété des commandes sont conservés.
Le métier, le flux de ventes Spark, le Lakehouse, l’ETL Olist et le
Feature Store restent ceux de la référence.

## Lancement par phases

Le script cible un projet local portant le préfixe
`aquasave-publication`. Il crée `.env` et quatre fichiers PostgreSQL
ignorés par Git. Une relance conserve leurs valeurs. Le mot de passe
des comptes de démonstration est lu localement dans `.env`. Ces
comptes sont destinés à la démonstration locale.

| Commande | Services ajoutés |
| --- | --- |
| `bash scripts/start-aquasave.sh --web` | MongoDB, Catalog, Gateway et frontend sur http://127.0.0.1:5190. Le seed ajoute les produits canoniques absents. |
| `bash scripts/start-aquasave.sh --commerce` | PostgreSQL, Inventory, Orders, Payments, Kafka KRaft et relais Outbox. Le seed ajoute les lignes de stock absentes. Le formulaire d’inscription utilise Orders. |
| `bash scripts/start-aquasave.sh --full` | MinIO, Dashboard, flux Kafka et Spark et supervision. Prometheus est sur 9096, Grafana sur 3090 et Jaeger sur 16696. |

Le modèle est facultatif. Pour utiliser Qwen, démarrer llama.cpp et
renseigner `SHOPPING_MODEL_BASE_URL` et `SHOPPING_MODEL_NAME` dans
l’environnement local. En conteneur Docker Desktop, la Gateway joint
le Mac par `host.docker.internal`. Lorsque le modèle est indisponible,
l’interface signale le passage en Recherche classique.

Les recommandations calculées dépendent des sorties Delta du pipeline
AquaSave. Sur un Lakehouse vierge, leur disponibilité suit l’exécution
du batch catalogue, événements puis recommandations. Le repli de
la boutique utilise les produits actifs. Le jeu Olist est chargé
séparément. [Recette de soutenance et procédure Olist](preparation-soutenance.md)

## Validation de la branche de publication

Un clone local neuf de `728b66b` a été démarré avec le mode `--web`
et un volume MongoDB dédié. Le test a confirmé les 24 produits actifs
via GraphQL, les 24 WebP distincts sur le frontend, la connexion et le
profil de démonstration, les refus HTTP 401 et la Recherche classique.
Le premier seed a inséré 24 produits. Le second en a inséré zéro.

| Contrôle rejoué | Résultat |
| --- | --- |
| Python, dont bootstrap, Catalog, Gateway et autorisations | 49 réussis, 12 ignorés dans cet environnement |
| React et Vite | 11 tests réussis, build réussi |
| OpenAPI métier | 13 tests et 5 sous-tests réussis |
| Contrats AsyncAPI Kafka et OpenAPI Dashboard | 31 tests réussis |
| Consommateur des paiements | 21 tests réussis en conteneur isolé, sans Kafka ni JVM |
| Prometheus | Tests des règles réussis |
| Compose et lanceur | Configurations vérifiées, huit cibles de supervision, syntaxe Bash valide |

Avec environ 7 Gio disponibles sur le Mac, la validation de cette branche
a démarré uniquement le mode web. Il reste à rejouer la recette
`--commerce` puis `--full`, la montée des huit cibles et les flux
Kafka, Spark et Delta, en environnement isolé disposant de ressources
adaptées. Les preuves existantes de Saga, d’observabilité, de Qwen et
des 312 tests Data concernent la référence avant les ajouts ciblés
de publication. L’ETL Olist aval sur l’archive complète reste à exécuter.

## Revue des 19 commits propres à fusion

| Commit | Décision |
| --- | --- |
| `0f25584` | Reporté. La purge après 365 jours nécessite une décision de rétention dédiée. |
| `e27cf1a` | Repris. Contrat AsyncAPI et validations sur les événements d’exemple et les producteurs. Le JSONL capturé est écarté de la publication. |
| `03ef3d1` | Repris. Copie versionnée du contrat Dashboard effectivement servi et assertion de synchronisation. |
| `2e8f6fa` | Déjà présent. Périmètre Ikram repris depuis la référence technique. |
| `cfa1793` | Déjà présent. Code métier d’Ameni repris depuis la référence technique. |
| `7c86e84` | Base Data déjà présente. Son commit de rétention est reporté. |
| `c6a207a` | Services métier déjà intégrés dans le Compose de recette KRaft. Le Compose racine parallèle est écarté. |
| `140cacc` | Merge écarté. Les apports de contrats sont repris par fichier. |
| `d5c07b0` | Dockerfiles déjà présents, y compris Nginx et les images de la boutique finale. |
| `178dd61` | Routes et jetons communs déjà présents. Les contrôles Gateway et la propriété côté Orders sont conservés. |
| `966b327` | Repris avec adaptation. Génération locale de secrets, jeu de démonstration canonique et seed idempotent. Les comptes publics passent par l’inscription existante. |
| `eb60289` | Déjà présent. Consultation publique des recommandations. |
| `9e53de2` | Reporté. L’ajout de `customer_id` à chaque élément d’une liste Orders modifie le contrat et demande validation du périmètre d’exposition. |
| `9095581` | Déjà présent. Les trois onglets métier et les recommandations sont branchés. Le storefront final est conservé. |
| `227489a` | Repris avec ses tests. Le consommateur attend le coordinateur Kafka lors du premier démarrage. |
| `6c8c8f5` | Repris dans le profil publication. Scrapes des services métier, pipeline et alertes de disponibilité. Les configurations de la recette existante restent utilisables. |
| `fa5cbcb` | Reporté. Le changement de format d’erreur transversal demande une validation de compatibilité des clients. |
| `b68cb2f` | Guide commun repris sous forme de lancement par phases. La CI inactive n’est pas introduite dans cette PR. |
| `e1a9e6d` | Documentation utile reprise dans ce guide. Les résultats de la branche parallèle restent propres à sa recette. |

Les identifiants PostgreSQL et MongoDB retrouvés dans l’ancien historique
correspondent au paramétrage de deux conteneurs locaux historiques arrêtés.
Leurs valeurs sont absentes des nouveaux commits et leur invalidation
reste à confirmer sur les anciennes instances avant remise en service ou
publication. Le PostgreSQL de recette avait déjà bénéficié d’une rotation.
