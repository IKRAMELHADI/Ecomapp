# AquaSave — Conventions d’intégration à valider

## Contrats métier confirmés par Ameni

| Service | Convention côté Gateway |
| --- | --- |
| Payments | `GET /v1/payments/{id}` accepte un identifiant décimal strictement positif qui tient dans un int32 PostgreSQL. La Gateway refuse les valeurs hors plage avec 422. Le modèle Payments reste sous la responsabilité d’Ameni. |
| Inventory | `GET /v1/inventory?product_id=…` est le contrat de lecture. `PUT /v1/inventory/{product_id}` est la route d’ajustement, avec permission de gestion de stock. La Gateway peut traduire l’ancien chemin de lecture vers le nouveau contrat. |
| Réservations | `POST /v1/reservations/{id}/confirm` passe par la permission technique de réservation. Elle ne donne pas les droits de modification du stock. |
| Ports par défaut | Inventory 8081, Payments 8082, Orders 8083. Le profil de recette isolé utilise 18081, 18082 et 18083 via `INVENTORY_API_URL`, `PAYMENTS_API_URL` et `ORDERS_API_URL`. |

Ameni reste propriétaire du contrat partagé et des nouvelles lectures Orders, du contrôle
du produit et du prix côté Orders, de l’authentification directe et de l’instrumentation
des services métier. Les adaptations expérimentales déjà présentes dans le worktree
sont des preuves de recette. Avant leur intégration finale, les comparer à son
implémentation et convenir de la version à retenir.

## MongoDB et identifiants produit

**Proposition.** Une seule collection de référence pour une instance intégrée, sélectionnée
par `CATALOG_MONGO_DB`, et un seul index unique sur `product_id`. La recette isolée
a utilisé `aquasave.products`, comme le seed d’Ameni. Le lot Catalog autonome utilise
`catalog.products`. Conserver les volumes et les namespaces historiques. Sur un volume
de recette neuf, charger un jeu convenu. Pour reprendre des données existantes, commencer
par une comparaison en lecture seule des identifiants, fiches, états et index.

- **Ikram et Ameni** valident le namespace retenu, le nom de l’index et la plage commune.
  Proposition pour le parcours vendable. Un int32 positif compatible avec Inventory
  et Orders, conservé en chaîne dans GraphQL. Les références Catalog hors plage restent
  consultables et le checkout les exclut.
- **Ameni** valide le contrat de création du stock et ses contrôles. Sans décision sur
  l’entrepôt et la quantité par défaut, provisionner le stock avec une action explicite.
- **Idriss** confirme la provenance des références de recommandation et la séparation
  des flux Olist BRL et AquaSave EUR. Une référence absente de MongoDB laisse la liste
  de recommandations vide. Le repli vers les produits actifs reste séparé.

## JWT du Dashboard data

**Proposition.** Utiliser les jetons signés de la Gateway pour le Dashboard, avec
`iss=aquasave-gateway` et `aud=aquasave-api` vérifiés par le consommateur. Conserver
`role` comme rôle principal Gateway et exposer pendant la transition `roles`, liste des
rôles data autorisés. La recette a déjà essayé la compatibilité `catalog_manager`
et `logistics_operator` vers `logistics`. Refuser les rôles inconnus, les jetons expirés
et les audiences étrangères. Les comptes data dédiés et les droits des analystes
attendent une matrice approuvée.

- **Idriss et Ikram** valident le contrat des claims, les rôles attribués, la validation
  côté Dashboard et les cas 401/403. Choisir entre un secret HS256 dédié à la recette
  et une signature asymétrique avec clé publique côté services pour le déploiement.
- **Ameni** valide de son côté les jetons et les traces au niveau d’Orders, d’Inventory
  et de Payments. Les protections Gateway ne remplacent pas cette vérification.

## Conventions Compose et supervision

**Proposition.** Conserver les fichiers Compose déjà apportés par les branches et
utiliser un profil explicite `aquasave-integration` avec une surcharge de ports,
un réseau et des volumes dédiés. Rendre le profil minimal reproductible avec PostgreSQL,
MongoDB, Kafka, MinIO, Spark Orders, Dashboard et les composants de supervision.
Conserver les autres jobs Spark dans un profil étendu. Leur démarrage simultané a
provoqué des délais d’attente locaux lors de la recette précédente.

- **Ameni et Idriss** valident les services, les ports, les sondes et les ressources
  attendues sur le Mac de démonstration. Distinguer le débit HTTP mesuré du simple
  état de disponibilité et décider des métriques par service.
- **Équipe** valide le partage des secrets hors Git et la rotation des anciens
  identifiants suivant la [procédure](../rotation-identifiants.md). La recette
  utilise ses propres valeurs locales. Aucun secret des services en fonctionnement
  ne doit être changé pendant l’arbitrage.

Ces trois propositions documentent le travail déjà essayé. Elles ne déclenchent
ni changement de base, ni modification du format de jeton, ni changement de Compose.
