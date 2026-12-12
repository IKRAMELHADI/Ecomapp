# Rotation des identifiants PostgreSQL et MongoDB AquaSave

**Procédure à exécuter après accord d’Ikram et coordination avec Ameni.** Les anciennes
valeurs de `POSTGRES_PASSWORD` et `MONGO_ROOT_PASSWORD` ont figuré dans
`.env.example` suivi par Git. Le fichier de travail contient désormais des valeurs
fictives. La correction de l’exemple protège les prochains commits. La rotation
est nécessaire pour invalider les valeurs déjà publiées. [Gestion des données sensibles dans GitHub](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)

## Préparation

1. Confirmer le projet Compose Ecomapp, les services `postgres` et `mongodb`, les
   volumes attendus et les rôles réellement concernés. Vérifier en particulier
   si l’ancien mot de passe est réutilisé pour un autre rôle ou environnement.
   Au dernier contrôle, `market-postgres` était arrêté et `market-mongodb`
   tournait. Convenir avec Ameni du créneau pour PostgreSQL et des consommateurs.
2. Recenser les secrets à mettre à jour dans les configurations ignorées par Git,
   le stockage de secrets, les clients SQL, les tests, les sauvegardes et Catalog
   (`MONGO_ROOT_PASSWORD` ou `CATALOG_MONGO_URI`, si défini). S’assurer d’avoir
   un accès de secours autorisé et vérifier la disponibilité des sauvegardes avant
   l’intervention. [Procédure de restauration Catalog](catalog-backup.md)
3. Générer deux mots de passe distincts dans le gestionnaire de mots de passe
   approuvé. Utiliser une session locale sans enregistrement de terminal. Réaliser
   la rotation d’une base à la fois. Entrer les secrets dans les invites masquées
   et dans les emplacements de configuration prévus.

Les variables de bootstrap du Compose s’appliquent à l’initialisation. Sur les
volumes déjà initialisés, changer le mot de passe dans le moteur puis synchroniser
les clients et la configuration locale. Conserver les volumes de données.

## PostgreSQL 16

Après validation du créneau, accéder à l’instance AquaSave avec un rôle autorisé.
Cette commande utilise `psql` dans le conteneur AquaSave. Les valeurs en
majuscules dans la commande sont à remplacer par les noms approuvés.

```bash
docker exec -it market-postgres psql -X -h 127.0.0.1 \
  -U NOM_ROLE_ADMIN -d NOM_BASE_AQUASAVE -W
```

Dans `psql`, vérifier d’abord la session puis utiliser la commande à saisie
masquée. Conserver l’accès de secours jusqu’à la fin des vérifications.
[Documentation psql 16](https://www.postgresql.org/docs/16/app-psql.html)

```text
\conninfo
\password NOM_ROLE_CONCERNE
\q
```

Mettre à jour les clients et `POSTGRES_PASSWORD` sur les environnements concernés.
Faire ouvrir de nouvelles connexions aux services d’Ameni, depuis leur réseau
habituel. Vérifier `SELECT 1` et les droits prévus avec le nouveau secret, puis
un refus avec l’ancien depuis une connexion soumise à l’authentification par mot
de passe. Une connexion locale autorisée par une règle `trust` ou un simple
`pg_isready` ne prouve pas que le changement fonctionne.

## MongoDB 8

Utiliser `mongosh` dans le conteneur AquaSave, sur sa boucle locale. Identifier
la base d’authentification du compte. Pour le compte root initial de Compose,
elle est `admin`. Le shell installé dans ce conteneur expose `passwordPrompt()`.
En cas d’intervention hors du conteneur ou à travers un réseau, exiger TLS pour
protéger les échanges de changement de mot de passe.
[Documentation de la rotation MongoDB](https://www.mongodb.com/docs/manual/reference/method/db.changeuserpassword/) · [Invite masquée MongoDB](https://www.mongodb.com/docs/manual/reference/method/passwordprompt/)

```bash
docker exec -it market-mongodb mongosh --norc --host 127.0.0.1 --port 27017 \
  --authenticationDatabase admin --username NOM_ROLE_ADMIN --password
```

Dans `mongosh`, vérifier l’identité authentifiée et utiliser la base où le compte
est défini. Adapter `admin` pour un compte créé ailleurs.

```javascript
use admin
db.runCommand({ connectionStatus: 1 })
db.changeUserPassword("NOM_ROLE_CONCERNE", passwordPrompt())
```

Mettre à jour le secret local utilisé par Catalog et les sauvegardes, puis relancer
seulement les consommateurs concernés. Faire une nouvelle connexion MongoDB et
une lecture réelle via GraphQL. Vérifier le refus avec l’ancien secret depuis une
nouvelle connexion. Contrôler aussi le démarrage de Catalog avec la nouvelle
configuration. Conserver les identifiants applicatifs à droits limités séparés
du compte d’administration.

## Clôture et reprise

- Noter les rôles concernés, les systèmes vérifiés et les résultats des nouvelles
  connexions. Garder les mots de passe et les chaînes de connexion hors du rapport.
- En cas d’échec, utiliser l’accès de secours pour corriger la configuration ou
  appliquer un nouveau secret de secours. Éviter de réactiver une valeur exposée.
- Si l’équipe décide de purger l’historique Git, traiter la réécriture comme une
  intervention séparée après rotation, avec accord des propriétaires et plan
  pour les clones et forks. La procédure courante ne nécessite ni push forcé
  ni changement d’historique.
  [Conséquences et coordination GitHub](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)
