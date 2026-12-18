# Recommandations dans l'interface

Le bloc apparaît à trois endroits : la page d'accueil de la boutique et l'onglet Catalog (produits populaires, sans produit consulté), et la fiche d'un produit de la boutique (« Produits associés », avec `product_id`). Le calcul, le feature store et l'évaluation face à la popularité sont décrits dans l'[ADR-006](adr/ADR-006-feature-store-recommandation.md).

## Route

`GET /v1/recommendations?product_id=…&limit=…`, servie par l'API Dashboard derrière Kong ([contrat](../contracts/openapi/dashboard.yaml)). Elle est ouverte sans jeton, comme la lecture du catalogue ; un jeton envoyé doit être valide. Les listes sont calculées par le conteneur `batch` (au démarrage, puis toutes les 15 min) et lues dans le lake. Sans `product_id`, ou pour un produit sans liste calculée, la réponse donne les produits populaires avec `fallback: true`.

```bash
curl -s "http://127.0.0.1:5190/v1/recommendations?product_id=1001&limit=4"
```

## Côté interface

`ui/src/recommendations-api.js` garde l'ordre de la réponse, dédoublonne et retient au plus six identifiants. Il charge ensuite les fiches par GraphQL et n'affiche que les produits présents et actifs dans le catalogue : les prix et les libellés viennent du Catalogue, pas de la réponse de recommandation. Le bloc se recharge après une modification du catalogue faite dans l'interface.

| Réponse | Affichage |
|---|---|
| 200 avec des produits actifs | la liste, dans l'ordre reçu |
| 200 sans produit actif | « Aucune recommandation active pour le moment » et un bouton vers les produits actifs |
| 503 (premier passage du batch pas encore terminé) | « Les recommandations sont en cours de calcul », avec Réessayer |
| autre erreur, ou délai de 5 s dépassé | message d'erreur, Réessayer et Parcourir les produits actifs |

`VITE_RECOMMENDATIONS_PATH` permet de viser un autre chemin de même origine pendant le développement ; par défaut, c'est `/v1/recommendations`.
