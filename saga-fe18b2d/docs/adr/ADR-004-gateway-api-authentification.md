# ADR-004 : Gateway Kong, API REST et GraphQL, jetons JWT émis par Auth

- Statut : proposée, à valider en équipe (périmètre d'Ikram, routes data comprises)
- Date : 17 décembre 2026 · Volet : 3, Plateforme et API (compétence C2.1)

## Contexte

L'interface n'appelle qu'un point d'entrée ; derrière, Auth, Catalogue, Commandes, Stock, Paiement, API Dashboard et le collecteur de clics. L'énoncé demande une API REST et une API GraphQL écrites avant le code, en `/v1`, un JWT de 15 minutes avec renouvellement et cinq rôles (plus `customer`), des quotas, 401 sans jeton valide et 403 avec un rôle insuffisant.

## Options

| Sujet | Options | Choix et raison |
|---|---|---|
| Gateway | **Kong** ; Traefik ; NGINX | Kong vérifie le JWT et applique les quotas par configuration, avec métriques et traces intégrées ; Traefik demande un service externe, NGINX libre un module ou un script |
| Style d'API | **REST** métier ; **GraphQL** catalogue | REST suit les ressources et les codes HTTP (idempotence, 409, 422) ; GraphQL laisse l'interface choisir les champs, dont des `attributes` variables |
| Jeton | **HS256** ; RS256 + JWKS ; Keycloak | une clé dans `.env`, vérifiée sans appel réseau ; RS256 éviterait de partager la clé ; Keycloak serait un composant lourd de plus |

## Décision

- **Kong 3.9 sans base** (`gateway/kong.yml`) : plugin `jwt` sur les routes protégées (401) ; quotas de 120/min par adresse, 10/min sur connexion, renouvellement et inscription, 60/min sur les clics (429 au-delà) ; métriques Prometheus et traces OpenTelemetry. DNS relu toutes les 5 s et connexion limitée à 2 s : un service arrêté répond 503 tout de suite.
- **Chaque service vérifie le rôle** (403) et revérifie le jeton, au cas où un appel contournerait Kong.
- **Auth** (schéma `auth`) : bcrypt, jeton d'accès de 15 minutes émis par `aquasave-auth`, jeton de renouvellement haché, à usage unique, avec rotation ; comptes et rôles par `/v1/admin/*`, réservé à `admin`.
- **Contrats d'abord** : `contracts/openapi`, `contracts/graphql`, `contracts/events` ; les tests comparent chaque service à son contrat.

**CAP et BASE** : la vérification sans état privilégie la disponibilité : si Auth tombe, les jetons émis restent valides jusqu'à 15 minutes. Une révocation n'agit qu'à l'expiration (cohérence à terme).

## Conséquences

- Apports : une seule porte, testée par la CI (`ci/parcours.py`) ; quotas et supervision sans code ; rôles contrôlés au plus près des données.
- Coûts et risques : la clé HS256 est partagée, sa fuite permettrait de signer des jetons ; Kong est un point de passage unique en démo.
- Limites : quotas comptés par conteneur Kong ; les mutations GraphQL passent Kong sans jeton exigé, le Catalogue les refuse.
- Plan B : RS256 avec JWKS publié par Auth ; plusieurs nœuds Kong avec quotas partagés dans Redis ; liste de révocation si besoin.
