# JWT commun AquaSave

La Gateway signe avec `AQUASAVE_JWT_SECRET`, émetteur
`aquasave-gateway` et audience `aquasave-api`. Les jetons portent
`sub`, `roles` sous forme de liste, `iss`, `aud`, `iat` et
`exp`. Les rôles canoniques sont `admin`, `catalog_manager`,
`analyst`, `logistics`, `service_account` et `customer`.

| Identité technique | Droits à la Gateway |
|---|---|
| `roles: ["service_account"], sub: orders` | Lecture Inventory, création, confirmation et libération de réservations, création de paiement |
| `roles: ["service_account"], sub: dashboard` | Exactement `GET /v1/inventory`, durée maximale de 60 secondes |

L’émission technique se fait côté serveur avec `issue_token` et un
`Principal` explicite. Le login interactif refuse les comptes configurés
en `service_account`. Aucun droit technique n’est attribué à un sujet
inconnu. La recette injecte `AQUASAVE_JWT_SECRET` comme valeur de
`JWT_SECRET`, nom encore attendu par le Dashboard d’Idriss.

## Transition

- Les comptes historiques `order_operator` et `payment_operator` ne
  obtiennent pas de nouveau jeton via le login. Leur attribution future doit
  être décidée compte par compte. Les jetons historiques encore valides gardent
  leurs anciens scopes jusqu’à expiration.
- Un compte historique `logistics_operator` reçoit le rôle canonique
  `logistics` dans la liste du JWT tout en conservant ses permissions
  historiques à la Gateway. Le rôle `logistics` attribué explicitement
  bénéficie des droits de la matrice commune. Le champ `role` reste fourni
  pour les services qui le consomment encore.
- Le Catalog et la Gateway reconnaissent temporairement la représentation
  historique `role=orders_service` exclusivement pour `sub=orders`.
  Orders émet encore cette forme sur ses appels directs. L’émetteur
  interservices qui lui succédera, la validation directe Inventory et
  Payments, ainsi que l’approvisionnement et le renouvellement des jetons
  Dashboard doivent être testés avec Ameni et Idriss.
- Les commandes du rôle `customer` restent fermées tant qu’Orders ne
  vérifie pas la propriété de la commande côté serveur.

## Routes Dashboard

`GET /v1/warehouses` reste la route Inventory. La Gateway expose aussi
`GET /v1/dashboard/warehouses` vers Data pour les rôles prévus par son
contrat. Elle transmet le paramètre `date` de la synthèse, le corps
`sources` des alertes et les paramètres des recommandations. Dans React,
le filtre par date porte sur la synthèse UTC. La liste des alertes garde
sa fenêtre indépendante et indique la présence de sources indisponibles.
