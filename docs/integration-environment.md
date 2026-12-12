# Environnement d'Intégration — AquaSave

Version: Lot 2, basé sur `feature/olist-etl@44b9f97`
Date: 12 décembre 2026

## 1. Vue d'ensemble

L'environnement d'intégration isole les composants du périmètre Ameni (PostgreSQL, Inventory, Payments, Orders) dans un projet Docker Compose dédié, avec ses propres volumes, réseau et configuration. Il ne touche **pas** aux conteneurs de développement existants (`aquasave-postgres`, `aquasave-mongo`, etc.).

## 2. Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    aquasave-integration-net                      │
│  (réseau bridge dédié, DNS interne)                              │
│                                                                  │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │  Inventory   │  │  Payments    │  │   Orders     │          │
│  │  :8081       │  │  :8082       │  │  :8083       │          │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘          │
│         │                 │                 │                    │
│         └─────────────────┼─────────────────┘                    │
│                           ▼                                      │
│                    ┌──────────────┐                              │
│                    │  PostgreSQL  │                              │
│                    │   :5432      │                              │
│                    │ (interne)    │                              │
│                    └──────────────┘                              │
│                           │                                      │
│                    ┌──────────────┐                              │
│                    │  Volume      │                              │
│                    │ integration_ │                              │
│                    │ postgres_data│                              │
│                    └──────────────┘                              │
└─────────────────────────────────────────────────────────────────┘
```

## 3. Fichiers de configuration

| Fichier | Rôle |
|---------|------|
| `docker-compose.integration.yml` | Définition des services, réseau, volumes, secrets |
| `Dockerfile.postgres` | Image PostgreSQL avec scripts d'init canoniques |
| `services/inventory/Dockerfile` | Image Spring Boot (multi-stage) |
| `services/payments/Dockerfile` | Image FastAPI (multi-stage) |
| `services/orders/Dockerfile` | Image Django (multi-stage) |
| `secrets/*.txt` | Mots de passe (générés, non versionnés) |
| `scripts/init-service-passwords.sh` | Init mots de passe rôles PG |

## 4. Services

### 4.1 PostgreSQL (`postgres`)
- **Image** : `ecomapp-postgres` (build local depuis `Dockerfile.postgres`)
- **Base** : `aquasave` / User: `aquasave`
- **Port** : 5432 (interne uniquement, pas publié sur l'hôte)
- **Volume** : `aquasave-integration-postgres-data` (tmpfs en test, persistant en int)
- **Initialisation** : Scripts `00→03→05→06→07` + `99-init-service-passwords.sh`
- **Healthcheck** : `pg_isready` toutes les 5s

### 4.2 Inventory (`inventory`)
- **Image** : `ecomapp-inventory` (build local, multi-stage Maven → JRE)
- **Port interne** : 8081
- **Port hôte** : 18081 (évite conflit avec 8081 dev)
- **Variables** :
  - `INVENTORY_DB_URL=jdbc:postgresql://postgres:5432/aquasave`
  - `INVENTORY_DB_USER=inventory_service`
  - `INVENTORY_DB_PASSWORD` (via secret)
- **Dépendances** : `postgres` (healthy)
- **Healthcheck** : `GET /v1/warehouses` toutes les 10s

### 4.3 Payments (`payments`)
- **Image** : `ecomapp-payments` (build local, multi-stage pip → runtime)
- **Port interne** : 8082
- **Port hôte** : 18082
- **Variables** :
  - `PAYMENTS_DB_HOST=postgres`, `PAYMENTS_DB_PORT=5432`
  - `PAYMENTS_DB_USER=payments_service`
  - `PAYMENTS_DB_PASSWORD` (via secret)
- **Dépendances** : `postgres` (healthy)
- **Healthcheck** : `GET /docs` toutes les 10s

### 4.4 Orders (`orders`)
- **Image** : `ecomapp-orders` (build local, multi-stage pip → runtime)
- **Port interne** : 8083
- **Port hôte** : 18083
- **Variables** :
  - `ORDERS_DB_HOST=postgres`, `ORDERS_DB_PORT=5432`
  - `ORDERS_DB_USER=orders_service`
  - `ORDERS_DB_PASSWORD` (via secret)
  - `INVENTORY_URL=http://inventory:8081`
  - `PAYMENTS_URL=http://payments:8082`
- **Dépendances** : `postgres`, `inventory`, `payments` (tous healthy)
- **Healthcheck** : `GET /openapi.json` toutes les 10s

## 5. Secrets

Les mots de passe sont stockés dans `secrets/` (non versionné, dans `.gitignore`) :
- `pg_admin_password.txt` : Superuser PostgreSQL
- `inventory_db_password.txt` : Rôle `inventory_service`
- `payments_db_password.txt` : Rôle `payments_service`
- `orders_db_password.txt` : Rôle `orders_service`

À l'exécution, les entrypoints lisent ces fichiers (`/run/secrets/...`) et exportent les variables d'environnement attendues par les applications.

## 6. Commandes d'exploitation

### Démarrage complet
```bash
docker compose -f docker-compose.integration.yml up -d
```

### Vérification de l'état
```bash
docker compose -f docker-compose.integration.yml ps
# Tous les services doivent être "healthy"
```

### Logs
```bash
# Tous les services
docker compose -f docker-compose.integration.yml logs -f

# Service spécifique
docker logs -f aquasave-integration-inventory
```

### Arrêt et nettoyage
```bash
# Arrêt (garde volumes)
docker compose -f docker-compose.integration.yml down

# Arrêt + suppression volumes (remise à zéro complète)
docker compose -f docker-compose.integration.yml down -v
```

### Reconstruction des images
```bash
docker compose -f docker-compose.integration.yml build --no-cache
```

### Tests manuels API
```powershell
# Inventory
Invoke-RestMethod 'http://127.0.0.1:18081/v1/warehouses'

# Payments (Swagger UI)
# http://127.0.0.1:18082/docs

# Orders
Invoke-RestMethod 'http://127.0.0.1:18083/openapi.json'
```

## 7. Points d'intégration futurs (préparés, non actifs)

| Composant | Port prévu | Variables d'env préparées | Statut |
|-----------|------------|---------------------------|--------|
| Gateway (Ikram) | 8080 | `ORDERS_API_URL`, `INVENTORY_API_URL`, `PAYMENTS_API_URL` | Configuration seule |
| Catalog (Ikram) | 8000 | `CATALOG_URL` (à ajouter) | Non commencé |
| MongoDB | 27017 | `MONGO_URI` (à ajouter) | Non commencé |
| Data API (Idriss) | 8010 | `DATA_API_URL` (à ajouter) | Non commencé |
| Supervision | 9090/3000 | `PROMETHEUS_URL`, `GRAFANA_URL` | Non commencé |

Ces services peuvent être ajoutés au `docker-compose.integration.yml` ultérieurement en respectant les conventions : réseau dédié, volumes isolés, secrets, healthchecks.

## 8. Ports hôtes utilisés

| Service | Port conteneur | Port hôte | Conflit évité |
|---------|----------------|-----------|---------------|
| Inventory | 8081 | 18081 | 8081 (dev) |
| Payments | 8082 | 18082 | 8082 (dev) |
| Orders | 8083 | 18083 | 8083 (dev) |
| PostgreSQL | 5432 | (non publié) | 5433 (dev) |

## 9. Volumes

| Volume | Conteneur | Persistance |
|--------|-----------|-------------|
| `aquasave-integration-postgres-data` | postgres:/var/lib/postgresql/data | Oui (survie au `down`) |

## 10. Dépannage

| Problème | Cause probable | Solution |
|----------|----------------|----------|
| Service "unhealthy" | Healthcheck échoue | Vérifier logs (`docker logs <container>`), vérifier dépendances |
| "password authentication failed" | Mots de passe secrets non lus | Vérifier `secrets/` existe, permissions, entrypoint |
| "role X does not exist" pg_restore | Schéma non initialisé avant restore | Lancer scripts 00-07 avant `pg_restore --data-only` |
| Connexion refusée inter-services | Mauvais hostname/port | Utiliser noms DNS Docker (`inventory:8081`, `payments:8082`) |
| Port hôte déjà utilisé | Conflit avec dev | Changer port hôte dans `docker-compose.integration.yml` |

## 11. Sécurité

- Aucun secret dans les images (multi-stage build, secrets au runtime)
- Réseau isolé (`aquasave-integration-net`)
- PostgreSQL non exposé sur l'hôte
- Utilisateurs non-root dans les conteneurs (`appuser` UID 1000)
- Mots de passe générés aléatoirement (32 chars hex)