# Inscription et commandes client

Le frontend appelle `POST /auth/register` avec `username`, `email` et
`password`. La réponse HTTP 201 contient le nom du compte et le rôle
`customer`. Le serveur refuse les champs supplémentaires, applique le quota
d’authentification existant et renvoie 409 en cas de doublon. Le client
se connecte ensuite via `POST /auth/token` et lit `GET /auth/me`.

La Gateway appelle les deux routes privées d’Orders avec un jeton de 30
secondes dédié à l’identité technique `gateway-customer-auth`. Ce jeton
n’ouvre aucun accès métier. Orders crée le client et le compte dans la
même transaction PostgreSQL et ne stocke que le sel et le vérificateur
scrypt. Le frontend garde le jeton en mémoire et l’efface à la déconnexion.

Le jeton client contient l’identifiant PostgreSQL signé. Orders limite la
liste et le détail à cet identifiant et refuse un identifiant client
différent à la création. Il attribue l’entrepôt automatiquement. La clé
d’idempotence est propre au client. Les permissions internes sont
conservées. Un jeton client ne donne pas d’accès direct au stock ou aux
paiements.

## Déploiement sur le volume de recette

Les quatre fichiers PostgreSQL montés depuis `/tmp` ont disparu. La
sauvegarde physique à froid a été restaurée dans un PostgreSQL 16 sans
accès réseau avant l’intervention. La recette restaurée contenait les deux
commandes historiques et 2 990 centimes de paiements réussis.

Après accord, les quatre mots de passe ont été renouvelés hors réseau et
`database/postgres/16_customer_accounts.sql` appliquée à la recette
existante. Les deux commandes historiques et leur total ont été vérifiés
avant et après. Les nouveaux fichiers sont conservés dans le dossier
privé de la recette. Le script de démarrage vérifie les quatre fichiers et
peut rétablir les montages temporaires attendus par le conteneur PostgreSQL.

```bash
bash scripts/start-aquasave-jury.sh /chemin/prive/aquasave.env
```

Ouvrir [AquaSave](http://127.0.0.1:5188). Le script réutilise la pile
`aquasave-verify-final` et contrôle la présence de la migration avant
de démarrer les services applicatifs. Il attend un Docker Desktop actif
et les volumes de la recette existante.

Chrome a créé un compte sur cette recette, chargé le profil, validé
une commande payée et retrouvé la commande après déconnexion et
reconnexion. Un second compte voit une liste vide et reçoit HTTP 404
sur la commande du premier. La Gateway renvoie HTTP 401 sans jeton et
HTTP 422 à l’inscription avec un champ de rôle injecté.
