<#
.SYNOPSIS
Restaure une instance PostgreSQL d'intégration depuis un fichier dump.

.DESCRIPTION
Recrée une instance PostgreSQL temporaire vide et y restaure un dump pg_dump.
Utile pour tester la restauration sans affecter l'environnement d'intégration en cours.

.PARAMETER BackupFile
Chemin vers le fichier .dump à restaurer (obligatoire)

.PARAMETER TargetContainerName
Nom du conteneur cible pour la restauration (défaut: aquasave-integration-postgres-restore-<timestamp>)

.PARAMETER KeepContainer
Conserve le conteneur après restauration pour inspection

.EXAMPLE
.\scripts\restore_postgres_integration.ps1 -BackupFile ".\artifacts\integration\backups\aquasave-integration-backup-20261212184500.dump"

.EXAMPLE
.\scripts\restore_postgres_integration.ps1 -BackupFile ".\backup.dump" -KeepContainer
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [string]$BackupFile,

    [string]$TargetContainerName = "",

    [switch]$KeepContainer
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not (Test-Path $BackupFile)) {
    throw "Fichier de sauvegarde introuvable: $BackupFile"
}

if (-not $TargetContainerName) {
    $timestamp = Get-Date -Format "yyyyMMddHHmmss"
    $TargetContainerName = "aquasave-integration-postgres-restore-$timestamp"
}

$TEST_DB = "aquasave"
$TEST_USER = "aquasave"

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $ts = Get-Date -Format "yyyy-MM-ddTHH:mm:ss.fffzzz"
    Write-Host "[$ts] [$Level] $Message"
}

# Vérifier Docker
try {
    $version = docker version --format '{{.Server.Version}}' 2>$null
    if (-not $version) { throw "Docker engine not responsive" }
    Write-Log "Docker Engine: $version"
} catch {
    Write-Log "Docker non disponible: $_" "ERROR"
    exit 1
}

# Récupérer le mot de passe admin
$pgAdminPwd = Get-Content "C:\Users\User\Desktop\MS_Efrei\Data_Use_Case\Ecomapp\secrets\pg_admin_password.txt" -Raw

# Créer le conteneur cible
Write-Log "Création du conteneur de restauration: $TargetContainerName"
$cid = docker run -d --name $TargetContainerName `
    --mount "type=tmpfs,destination=/var/lib/postgresql/data" `
    -p "127.0.0.1::5432" `
    -e POSTGRES_DB=$TEST_DB `
    -e POSTGRES_USER=$TEST_USER `
    -e POSTGRES_PASSWORD=$pgAdminPwd `
    -e POSTGRES_INITDB_ARGS="--auth-host=scram-sha-256" `
    postgres:16

if (-not $cid) { throw "Échec création conteneur" }

# Attendre que le port soit mappé et que PG soit prêt
$port = $null
for ($i = 0; $i -lt 30; $i++) {
    $portInfo = docker port $TargetContainerName 5432/tcp 2>$null
    if ($portInfo -match '127\.0\.0\.1:(\d+)') {
        $port = [int]$matches[1]
        break
    }
    Start-Sleep -Seconds 1
}
if (-not $port) { throw "Impossible de récupérer le port mappé" }
Write-Log "Port mappé: 127.0.0.1:$port"

for ($i = 0; $i -lt 30; $i++) {
    $ready = docker exec $TargetContainerName pg_isready -h 127.0.0.1 -U $TEST_USER -d $TEST_DB 2>$null
    if ($ready -match 'accepting connections') {
        Write-Log "PostgreSQL prêt sur port $port"
        break
    }
    Start-Sleep -Seconds 1
}

# Copier le fichier de sauvegarde dans le conteneur
Write-Log "Copie du fichier de sauvegarde..."
docker cp $BackupFile "${TargetContainerName}:/tmp/restore.dump"

# D'abord initialiser le schéma canonique (00→03→05→06→07)
Write-Log "Initialisation du schéma canonique..."
$scripts = @("00_schema_snapshot.sql", "03_create_roles.sql", "05_partitioning.sql", "06_payments_currency.sql", "07_orders_checkout.sql", "08_orders_outbox.sql", "09_payments_outbox.sql", "10_inventory_outbox.sql", "11_saga_correlation.sql", "12_inventory_delivery.sql", "15_smartstock.sql")
foreach ($script in $scripts) {
    $scriptPath = "C:\Users\User\Desktop\MS_Efrei\Data_Use_Case\Ecomapp\database\postgres\$script"
    Write-Log "Application: $script"
    $sql = Get-Content $scriptPath -Raw -Encoding UTF8
    $result = $sql | docker exec -i -e PGPASSWORD=$pgAdminPwd $TargetContainerName psql -X -U $TEST_USER -d $TEST_DB -v ON_ERROR_STOP=1 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "Échec initialisation $script (code $LASTEXITCODE): $result"
    }
}
Write-Log "Schéma canonique initialisé."

# Ensuite restaurer les données
Write-Log "Restauration des données..."
$env:PGPASSWORD = $pgAdminPwd
docker exec -e PGPASSWORD=$pgAdminPwd $TargetContainerName pg_restore -U $TEST_USER -d $TEST_DB --data-only /tmp/restore.dump 2>&1

if ($LASTEXITCODE -ne 0) {
    throw "pg_restore a échoué (code $LASTEXITCODE)"
}

Write-Log "Restauration terminée avec succès."

# Vérifier la restauration
Write-Log "Vérification de la restauration..."
$tableCount = docker exec $TargetContainerName psql -X -U $TEST_USER -d $TEST_DB -t -A -c "
    SELECT COUNT(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname IN ('auth','inventory','orders','payments')
      AND c.relkind IN ('r','p') AND NOT c.relispartition;"
Write-Log "Tables métier restaurées: $tableCount"

if (-not $KeepContainer) {
    Write-Log "Nettoyage du conteneur de restauration..."
    docker rm -f $TargetContainerName | Out-Null
    Write-Log "Conteneur supprimé."
} else {
    Write-Log "Conteneur conservé pour inspection: $TargetContainerName (port $port)"
    Write-Log "Mots de passe: admin=$pgAdminPwd"
}

Write-Log "RÉUSSITE: Restauration validée."