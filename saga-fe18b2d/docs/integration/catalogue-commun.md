# Catalogue commun AquaSave

## Sources vérifiées

La référence distante `origin/feat/data-platform` au commit `ee9877a` cite
`data/seed/aquasave_catalog.json` comme source de la démo dans
`docs/data/suivi.md` et `docs/data/integration/ikram.md`. Le fichier produit
est présent sur la branche d’Ameni, intégrée au worktree. La branche Data
contient un inventaire de jeux de données dans `data/catalog.json` et des
prix provisoires pour dix identifiants dans `data/produce_orders.py`.
Par exemple, 1001 vaut 790 centimes dans le fichier de démo et 4 990 centimes
dans le producteur de test. L’historique Olist a ses propres identifiants.

Le jeu de démo `aquasave_demo_v1` décrit 24 produits actifs, de 1001 à
1024, quatre par catégorie. Les codes sont `robinetterie`, `douche`,
`mesure`, `jardin`, `recuperation_eau` et `suivi_fuites`.

Le seed d’Ameni vise `aquasave.products`, avec un index unique sur
`product_id`. Il conserve les champs `sku`, `name`, `description`,
`category`, `price_cents`, `currency`, `status`, `attributes`, `images`,
ainsi que la provenance de démo. Le stock utilise le même entier PostgreSQL.
GraphQL expose cet identifiant en chaîne et restitue aussi `active` et
`status`; un document ancien muni de `active` reste lisible. Les mutations
Catalog synchronisent les deux champs lors d’une écriture sur un produit.
Aucune réécriture globale de documents ou correspondance avec Olist n’est
nécessaire.

## Composants Ikram conteneurisés

```bash
docker build -f services/catalog/Dockerfile -t aquasave-catalog .
docker build -f services/gateway/Dockerfile -t aquasave-gateway .
docker build -t aquasave-frontend frontend
```

Le frontend sert le build React et transmet ses chemins API à
`GATEWAY_URL` (par défaut `http://gateway:8080`). Le Gateway
expose `/v1/graphql` et `/graphql` avec la même politique.
Le branchement des trois images au Compose commun attend la validation du
profil et des paramètres réseau. Les conventions restent décrites dans
[conventions-a-valider.md](conventions-a-valider.md).

## Recette à verrouiller

- Confirmer l’emplacement exact du jeu commun avant tout chargement. Vérifier
  provenance, SKU, statut, catégorie, prix et stock par identifiant. En cas de
  collision avec un produit existant, arrêter l’import et relever l’écart.
- Rejouer sur une base isolée le prix courant et le refus d’un prix modifié,
  le paiement accepté et refusé, les relectures de stock et le rejeu de la
  commande. Vérifier le KPI dans son créneau UTC et le filtrage des
  recommandations par le catalogue actif.
- Revoir le flux avec Idriss avant de remplacer le prototype intégré par son
  flux publié. Celui-ci dédoublonne par `order_id` dans le watermark et
  nécessite un état Spark compatible. Tester avec un nouveau checkpoint et
  une sortie de recette dédiée en conservant les tables existantes.
