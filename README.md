# AquaSave — Smart Water Conservation Marketplace


## Démarrer depuis un clone vierge

Installer Python 3 et Docker avec Compose v2, puis exécuter depuis la
racine du clone :

```bash
bash scripts/start-aquasave.sh --web
```

Ouvrir http://127.0.0.1:5190. Ce mode prépare les secrets locaux et
démarre MongoDB, Catalog, la Gateway et React. Il charge les 24 produits
canoniques et laisse Kafka et Spark arrêtés si le projet est neuf.

Le mode `--commerce` ajoute PostgreSQL, Inventory, Payments, Orders,
Kafka KRaft et les relais. Le mode `--full` ajoute le Lakehouse, les flux
Data, le Dashboard et la supervision. Ces deux modes sont des étapes
supplémentaires à lancer lorsque le Mac a de la marge. Pour reprendre
le volume de la soutenance existante, utiliser le lanceur du jury et
ses secrets privés. [Guide de lancement et état des vérifications](docs/integration/publication.md)

## Lancer Catalog depuis le terminal VS Code

Ouvrir le dossier Ecomapp. Le service utilise Python, FastAPI, Strawberry et PyMongo.
Réutiliser le MongoDB 8 du projet sur le port local 27022. Pour une première installation,
`docker compose up -d mongodb` démarre uniquement le service MongoDB de ce dépôt.

```bash
source .venv/bin/activate
# Charger la configuration locale du projet dans le terminal.
set -a
source .env
set +a
python -m services.catalog.seed
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Si les dépendances manquent, lancer `python -m pip install -r services/catalog/requirements.txt`
dans le virtualenv. Le catalogue utilise `catalog.products` par défaut. Pour utiliser un compte MongoDB
dédié avec des droits sur cette base, fournir `CATALOG_MONGO_URI` via l'environnement. Pour sélectionner
une autre base, définir `CATALOG_MONGO_DB`. En l'absence d'URI, le service reprend les variables
`MONGO_ROOT_USER` et `MONGO_ROOT_PASSWORD` du Compose pour la démo locale. Le script de seed insère
seulement les identifiants absents. Les mutations exigent maintenant un jeton JWT avec le rôle `catalog_manager`, y compris en accès direct.

Ouvrir [GraphiQL](http://127.0.0.1:8000/graphql) ou vérifier l'accès MongoDB avec
`curl -fsS http://127.0.0.1:8000/health`. La vérification renvoie HTTP 503 si MongoDB devient indisponible
après le démarrage.

```graphql
query {
  products(active: true, search: "fuite") {
    product_id
    name
    price_cents
    description
    attributes
  }
  mousseur: product(product_id: "2") {
    name
    attributes
  }
}
```

Le détecteur expose sa connectivité et son autonomie. Le mousseur expose son débit et son filetage.
MongoDB conserve ces attributs hétérogènes sous forme de documents imbriqués. GraphQL permet de choisir
les champs de la fiche en une seule requête. Les réservations, commandes et paiements gardent leurs routes
REST pour exposer les opérations métier et leurs statuts HTTP.

## Contrat et intégration

Le schéma exécuté correspond à `contracts/graphql/catalog.graphql`. Le lot ajoute `description`,
le filtre `search` et la mutation `archiveProduct`. Le filtre `category` compare le libellé exact.
Le filtre `active` accepte les deux valeurs et son omission retourne tous les statuts. La recherche
utilise l'index texte français de MongoDB sur le nom et la description, avec recherche par termes.
Les résultats sont triés par identifiant.

GraphQL sérialise `product_id` comme chaîne décimale, MongoDB le stocke comme entier positif et
un index unique protège les créations concurrentes. Inventory attend un entier et Orders utilise un
`BIGINT` pour les lignes de commande. Pour les clients JavaScript, conserver la chaîne GraphQL
jusqu'à une conversion qui préserve les entiers 64 bits. Valider avec Ameni la plage des identifiants
de démonstration avant le chargement du stock et convenir du déclenchement de sa création lors de
l'ajout d'un produit.

`createProduct` et `updateProduct` reçoivent `ProductInput`. Le prix utilise des centimes
entiers. `updateProduct` remplace les champs éditables et conserve l'identifiant. Omettre
`description` ou `attributes` les remet à null. `archiveProduct` met `active` à false et
peut être rejouée. La suppression physique reste désactivée tant qu'Orders et Inventory ne
fournissent pas de contrôle fiable sur les références.

Un identifiant de lecture absent renvoie `null`. Les erreurs métier GraphQL utilisent
`errors[].extensions.code` avec `BAD_USER_INPUT`, `CONFLICT`, `NOT_FOUND` ou `STORAGE_ERROR`.

## Tests

Depuis la racine du dépôt avec le virtualenv actif et les variables MongoDB chargées comme ci-dessus.

```bash
python -m unittest discover -s tests -v
CATALOG_TEST_MONGO=1 python -m unittest discover -s tests -v
```

Le premier lancement exécute les tests sans MongoDB. Le second lance aussi le service HTTP sur un port local
libre et exécute les scénarios contre une base MongoDB temporaire créée pour les tests. Le compte
MongoDB doit pouvoir créer et supprimer cette base de test. La suite couvre la création, la lecture
réelle depuis MongoDB, les filtres et la recherche, la modification, l'archivage, les erreurs et le
rejeu du jeu de démonstration.

## État du dépôt au début du lot

`main.py` contenait un prototype GraphQL en mémoire. Les dossiers Inventory, Orders et Payments
étaient vides dans cette copie. Le dépôt contenait leurs contrats REST et un script SQL pour le
schéma Orders. Le diagramme Mermaid représente l'architecture cible. Aucun template frontend
n'a été trouvé dans cette copie du dépôt.

## Interface React

L'interface se trouve dans `frontend/` et ouvre Catalog par défaut. Catalog et Platform
Observability consomment les données réelles de la Gateway. Overview, Orders et Logistics
attendent les API métier et les indicateurs. Les prix sont affichés en euros à partir des centimes.

Démarrer Catalog sur le port 8000 et la Gateway sur le port 8080 selon le
[guide Gateway et sécurité](docs/gateway.md), puis ouvrir un autre terminal VS Code à la racine d'Ecomapp.

```bash
cd frontend
npm ci
npm run dev
```

Ouvrir [AquaSave](http://127.0.0.1:5173/). Vite transmet `/graphql`, `/auth`, `/v1`, `/observability` et `/assistant` à la Gateway locale sur le port 8080.
La variable `GATEWAY_API_TARGET` permet de choisir une autre adresse. Le proxy est aussi disponible
avec `npm run preview`. En déploiement, router ces chemins vers la Gateway depuis le serveur
qui distribue `dist/`.

Depuis Catalog, sélectionner un nom ouvre la fiche avec les attributs du produit.
Les filtres sont appliqués par MongoDB. Utiliser **Se connecter** avec un compte
`catalog_manager` pour accéder aux formulaires d'ajout et de modification. L'archivage demande une confirmation et conserve la fiche au statut inactif.

```bash
npm test
npm run build
```

Les tests frontend couvrent la validation du formulaire et les échanges GraphQL.

## Observabilité

Prometheus collecte Catalog et la Gateway. Grafana charge le tableau de bord AquaSave.
OpenTelemetry relie les traces HTTP et GraphQL, consultables dans Jaeger et Grafana Explore.
L’onglet Platform Observability lit un résumé agrégé depuis la Gateway.

Voir le [guide Observabilité](docs/observability.md) pour lancer la stack, vérifier les
métriques et reproduire l’arrêt puis le redémarrage contrôlés de Catalog.

## Sauvegarde MongoDB, recommandations et soutenance

- [Sauvegarde et restauration](docs/catalog-backup.md) décrit le dump du catalogue,
  la restauration isolée et les vérifications. Le [relevé de recette](docs/catalog-restore-evidence.json)
  confirme la conformité des produits, des types BSON et des index.
- [Intégration des recommandations](docs/recommendations.md) décrit l’API proposée et le
  branchement configurable. Sans service connecté, le bouton de repli filtre les produits
  actifs du catalogue.
- [Bilan de soutenance](docs/ikram-soutenance.md) récapitule la démonstration et les
  intégrations à convenir avec Ameni et Idriss. Le
  [diagramme d’architecture](docs/architecture/microservices.mmd) distingue ces flux.

## Préparer l’intégration de l’équipe

Le [dossier d’intégration](docs/integration-equipe.md) liste les contrats à valider,
les responsabilités d’Ameni et d’Idriss, et les tests à rejouer. La [procédure de
rotation](docs/rotation-identifiants.md) décrit les vérifications et les changements
à effectuer après accord, sans exposer de valeur de connexion.

## Assistant d’achat

Le [guide Assistant d’achat](docs/shopping-assistant.md) décrit le parcours de
recherche et de comparaison, la configuration serveur du modèle, le repli en
recherche classique et les commandes de test.

- [Guide des services métier d’Ameni](docs/integration/ameni.md)
- [Contrats OpenAPI et guide d’intégration d’Ameni](docs/integration-contracts-ameni.md)
- [Environnement PostgreSQL et Compose métier](docs/integration-environment.md)
- [Validation des contrats et périmètre de la baseline](docs/validation-contracts-ameni.md)
- [Recette de la branche d’intégration](docs/integration/recette-ameni-3245b19.md)
