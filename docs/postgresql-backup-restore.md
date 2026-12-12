# Procédures de Sauvegarde et Restauration PostgreSQL — AquaSave

Version: Lot 2, basé sur `feature/olist-etl@44b9f97`
Date: 12 décembre 2026

## 1. Principes

- **Sauvegarde** : Données uniquement (`--data-only`), le schéma est recréé à partir des scripts canoniques
- **Restauration** : Toujours sur instance **vide et isolée** (jamais sur dev/prod direct)
- **Scripts canoniques** : `00→03→05→06→07` sont la source de vérité du schéma
- **Secrets** : Mots de passe gérés via fichiers `secrets/` (non versionnés)

## 2. Scripts fournis

| Script | Usage |
|--------|-------|
| `scripts/backup_postgres_integration.ps1` | Sauvegarde données-only de l'instance d'intégration |
| `scripts/restore_postgres_integration.ps1` | Restauration sur instance temporaire vide |
| `scripts/rebuild_postgres_integration.ps1` | Reconstruction complète + validation (tests) |

## 3. Sauvegarde

### 3.1 Instance d'intégration (recommandée)
```powershell
# Sauvegarde standard
.\scripts\backup_postgres_integration.ps1

# Sauvegarde vers répertoire personnalisé
.\scripts\backup_postgres_integration.ps1 -OutputDir "C:\backups\aquasave"
```

**Sortie** : Fichier `aquasave-integration-backup-<timestamp>.dump` (format custom pg_dump, données seulement, ~10-50 KB)

### 3.2 Instance de développement (si nécessaire)
```powershell
# ATTENTION: Ne pas faire sur base de production sans coordination
$pgAdminPwd = Get-Content secrets\pg_admin_password.txt -Raw
$env:PGPASSWORD = $pgAdminPwd
docker exec -e PGPASSWORD=$pgAdminPwd aquasave-postgres pg_dump -U aquasave -d aquasave -Fc --data-only -f /tmp/dev-backup.dump
docker cp aquasave-postgres:/tmp/dev-backup.dump .\artifacts\integration\backups\dev-backup-$(Get-Date -Format "yyyyMMddHHmmss").dump
```

## 4. Restauration

### 4.1 Restauration de validation (instance temporaire isolée)
```powershell
# Restaure sur conteneur temporaire, valide, puis supprime
.\scripts\restore_postgres_integration.ps1 -BackupFile ".\artifacts\integration\backups\aquasave-integration-backup-20261212200820.dump"

# Conserve le conteneur pour inspection manuelle
.\scripts\restore_postgres_integration.ps1 -BackupFile ".\backup.dump" -KeepContainer
```

**Processus interne** :
1. Crée conteneur PostgreSQL vide (tmpfs, port aléatoire)
2. Applique scripts canoniques `00→03→05→06→07`
3. Restaure données avec `pg_restore --data-only`
4. Vérifie 11 tables métier + partitions + FK composées
5. Supprime le conteneur (sauf `-KeepContainer`)

### 4.2 Restauration sur instance d'intégration existante (remise à zéro)
```powershell
# 1. Arrêter les services
docker compose -f docker-compose.integration.yml down

# 2. Supprimer le volume (remise à zéro complète)
docker volume rm aquasave-integration-postgres-data

# 3. Redémarrer (recrée schéma via scripts init)
docker compose -f docker-compose.integration.yml up -d

# 4. Restaurer les données
.\scripts\restore_postgres_integration.ps1 -BackupFile ".\backup.dump" -TargetContainerName "aquasave-integration-postgres"
# Note: nécessite d'adapter le script pour cibler un conteneur existant
```

## 5. Validation post-restauration

La procédure de restauration inclut automatiquement :
- ✅ 11 tables métier (auth, inventory, orders, payments)
- ✅ 24+ partitions mensuelles `orders.orders_YYYY_MM` + `orders_default`
- ✅ FK composée `orders.order_items(order_id, order_created_at)` → `orders.orders(id, created_at)`
- ✅ Index unique `uq_payments_success_eur_order`
- ✅ 4 rôles techniques créés avec privilèges isolés

**Validation manuelle supplémentaire** :
```powershell
# Connexion au conteneur restauré
$port = <port affiché par le script>
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -h 127.0.0.1 -p $port -U inventory_service -d aquasave -c "SELECT count(*) FROM inventory.stock;"

# Test isolation
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -h 127.0.0.1 -p $port -U inventory_service -d aquasave -c "SELECT * FROM payments.payments;"  # Doit échouer 42501
```

## 6. Tests de cohérence métier

Après restauration, exécuter les suites de tests :
```powershell
# Inventory (105 tests)
cd services/inventory; .\mvnw.cmd -B -ntp verify

# Payments (64 tests)
cd services/payments; .\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider

# Orders (47 tests)
cd services/orders; .\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short

# Tests locaux (17 tests)
cd Ecomapp; python -B -m unittest discover -s tests -v

# Contrats OpenAPI (10 tests)
cd Ecomapp; contracts\.venv\Scripts\python.exe -B -m unittest discover -s contracts -p test_openapi.py -v
```

**Total attendu** : 243 tests réussis, 0 échec.

## 7. Scénarios d'usage

| Scénario | Procédure |
|----------|-----------|
| Validation quotidienne CI/CD | `backup` → `restore` (temp) → `tests` |
| Migration de schéma | `backup` → modifier scripts → `rebuild` → `restore data` → `tests` |
| Incident production (simulation) | `backup prod` → `restore` (int) → analyser |
| Nouveau développeur | `docker compose up -d` (schéma auto) → `backup` → `restore` → `tests` |

## 8. Bonnes pratiques

1. **Jamais** de `pg_restore` sur base non vide sans `--data-only` + schéma pré-créé
2. **Jamais** de `05_partitioning.sql` sur base avec données (erreur explicite)
3. **Toujours** tester la restauration après une sauvegarde
4. **Toujours** utiliser des conteneurs temporaires isolés pour la validation
5. **Ne jamais** versionner les fichiers `.dump` (données + secrets potentiels)
6. **Ne jamais** restaurer sur `aquasave-postgres` (port 5433) sans coordination équipe

## 9. Nettoyage

```powershell
# Supprimer les sauvegardes anciennes (> 30 jours)
Get-ChildItem artifacts\integration\backups\*.dump | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-30) } | Remove-Item

# Supprimer les conteneurs de restauration orphelins
docker ps -a --filter "name=aquasave-integration-postgres-restore-" --format "{{.Names}}" | ForEach-Object { docker rm -f $_ }
```

## 10. Dépannage

| Erreur | Cause | Solution |
|--------|-------|----------|
| `role "X" does not exist` pg_restore | Schéma non initialisé | Lancer scripts 00-07 avant restore |
| `permission denied for schema` | Rôles/passwords non sync | Vérifier `99-init-service-passwords.sh` exécuté |
| `could not connect to server` | Conteneur pas healthy | Attendre healthcheck, vérifier `docker logs` |
| `no space left on device` | tmpfs plein | Augmenter mémoire Docker ou utiliser volume disque |
| `backup file not found` | Chemin incorrect | Vérifier chemin absolu, extension `.dump` |