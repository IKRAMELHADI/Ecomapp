# Intégrer le service de recommandations à AquaSave

Le bloc se trouve dans l’onglet Catalog. Le contrat proposé attend une requête
`GET` et une réponse JSON `200` de cette forme.

```json
{"product_ids":["2","1"]}
```

Ce sont des exemples de format. Les chaînes décimales représentent des identifiants
positifs 64 bits, classés par ordre de pertinence. Le client conserve cet ordre,
déduplique et traite au plus six identifiants. Il charge leurs fiches via GraphQL
et affiche uniquement les produits présents et actifs dans Catalog. Les prix et
les libellés viennent aussi du catalogue. Le bloc recharge après une mutation
du catalogue faite dans l’interface.

Le service de recommandations attend le travail d’Idriss sur le classement et
l’accord d’Ameni sur l’API. Il reste à valider la route, la politique d’accès et le
contexte de recommandation avant le branchement. Le client actuel attend une liste
générale et envoie uniquement un en-tête `Accept: application/json`.

## Configurer le frontend

En développement ou en prévisualisation Vite, configurer un proxy dédié pour tester
l’intégration sans modifier les routes de la Gateway.

```bash
cd frontend
VITE_RECOMMENDATIONS_PATH=/recommendations-api/v1/recommendations \
RECOMMENDATIONS_API_TARGET=http://127.0.0.1:8090 npm run dev
```

`8090` est un exemple de port à adapter au service réellement disponible.
Le proxy enlève le préfixe `/recommendations-api`. Les fiches produits passent toujours
par la Gateway GraphQL habituelle. En déploiement, construire le frontend avec
`VITE_RECOMMENDATIONS_PATH` et faire router ce chemin de même origine par le serveur
frontend ou par la Gateway une fois la route convenue.

Pendant le chargement, l’interface affiche un état d’attente. En cas d’erreur ou
de délai dépassé, elle propose de réessayer et de parcourir les produits actifs.
Sans configuration ou résultat actif, le bouton de repli applique le filtre
**Actif** à la liste normale du catalogue. Aucun de ces résultats de navigation
n’est présenté comme un classement de recommandations.
