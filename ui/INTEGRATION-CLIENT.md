# Vérifier le frontend AquaSave

Dans la recette existante, Nginx publie la Gateway sur 5188. Le frontend
Vite utilise cette adresse pour GraphQL, l’authentification, les routes
métier et l’assistant.

```sh
GATEWAY_API_TARGET=http://127.0.0.1:5188 npm run dev -- --port 5189 --strictPort
```

Vérifier que GraphQL renvoie bien les produits actifs et que le corps est
exempt d’erreurs. La boutique doit afficher les 24 illustrations. Les
recommandations publiques sont indépendantes de la connexion. Les fiches
utilisent `/v1/recommendations?product_id=…`, puis contrôlent les produits
et leurs prix dans Catalog.

Consulter le [parcours client](../docs/integration/parcours-client.md)
pour l’inscription, l’authentification, la migration additive et la portée
des commandes. Une recette isolée vérifie la création du compte et le
checkout avant le déploiement sur le volume existant.
