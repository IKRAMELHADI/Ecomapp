# ADR-004 : Gateway Kong, API REST et GraphQL, jetons JWT émis par Auth

- Statut : proposée, à valider en équipe (périmètre d'Ikram, routes data comprises)
- Date : 17 décembre 2026
- Volet : 3, Plateforme et API (compétence C2.1)

## Contexte

L'interface ne doit appeler qu'un seul point d'entrée. Derrière, six services (Auth, Catalogue, Commandes, Stock, Paiement, API Dashboard) et le collecteur de clics. L'énoncé demande au moins une API REST et une API GraphQL écrites avant le code et versionnées en `/v1`, un jeton JWT avec cinq rôles (plus `customer`, ajouté par l'enseignant), une durée de 15 minutes avec renouvellement, des quotas, et la réponse 401 sans jeton valide, 403 avec un rôle insuffisant.

## Options

| Sujet | Options | Choix et raison |
|---|---|---|
| Gateway | **Kong** ; Traefik ; NGINX | Kong vérifie le JWT (signature, expiration) et applique les quotas par simple configuration, avec métriques Prometheus et traces OpenTelemetry intégrées. Traefik demande un service externe pour le JWT ; NGINX libre ne vérifie pas de JWT sans module ou script. |
| Style d'API | **REST** pour les services métier ; **GraphQL** pour le catalogue | REST suit les ressources et les codes HTTP (idempotence des commandes, 409, 422) ; GraphQL laisse l'interface choisir les champs d'un produit, dont des `attributes` différents d'une famille à l'autre, et filtrer en une requête. |
| Jeton | **HS256, clé commune** ; RS256 avec JWKS ; Keycloak | HS256 : une seule clé dans `.env`, vérifiable par Kong et par chaque service sans appel réseau. RS256 éviterait de partager la clé de signature ; Keycloak apporterait un fournisseur complet mais un composant lourd de plus. |

## Décision

- **Kong 3.9 sans base** (`gateway/kong.yml`) : une route par chemin exposé, plugin `jwt` sur les routes protégées (401), quotas `rate-limiting` (120/min par adresse, 10/min sur connexion, renouvellement et inscription, 12/min sur l'assistant, 60/min sur les clics ; 429 avec `Retry-After` au-delà), métriques sur le port 8100, traces vers le collecteur OpenTelemetry. La clé est injectée au démarrage depuis `.env`.
- **Chaque service vérifie le rôle** et répond 403 ; il revérifie aussi le jeton (défense en profondeur si un appel contourne Kong sur le réseau interne).
- **Service Auth** (schéma `auth`) : mots de passe en bcrypt, jeton d'accès de 15 minutes émis par `aquasave-auth`, jeton de renouvellement stocké haché, à usage unique, avec rotation ; un jeton rejoué révoque toute la famille. Les comptes et rôles se gèrent par `/v1/admin/*`, réservé à `admin`.
- **Contrats d'abord** : `contracts/openapi/*.yaml`, `contracts/graphql/catalog.graphql`, `contracts/events/asyncapi.yaml` ; les tests comparent chaque service à son contrat.

Au sens CAP, la vérification sans état privilégie la **disponibilité** : si Auth tombe, les jetons déjà émis restent valides jusqu'à 15 minutes, seules les connexions échouent. Une révocation n'est donc effective qu'à l'expiration du jeton d'accès (cohérence à terme).

## Conséquences

- Apports : une seule porte d'entrée, testée par la CI (`ci/parcours.py` : 401, 403, commande payée et refusée) ; quotas et supervision sans code ; rôles contrôlés au plus près des données.
- Coûts et risques : la clé HS256 est partagée par tous les services, et sa fuite permettrait de signer des jetons ; Kong est un point de passage unique (un seul conteneur en démo).
- Limites : quotas comptés par conteneur Kong (`policy: local`) ; les mutations GraphQL passent sans contrôle de jeton par Kong, c'est le Catalogue qui les refuse.
- Plan B : RS256 avec clé publique publiée par Auth (JWKS) pour ne plus partager le secret ; plusieurs nœuds Kong avec quotas partagés dans Redis ; liste de révocation si une déconnexion immédiate est exigée.
