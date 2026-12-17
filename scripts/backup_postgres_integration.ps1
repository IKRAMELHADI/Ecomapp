<#
.SYNOPSIS
Sauvegarde l'instance PostgreSQL d'intégration vers un fichier dump.

.DESCRIPTION
Crée une sauvegarde cohérente de la base de données d'intégration en utilisant pg_dump.
Le fichier de sortie est horodaté et stocké dans le répertoire spécifié.

.PARAMETER OutputDir
Répertoire de destination pour le fichier de sauvegarde (défaut: ./docs/preuves/integration/backups)

.PARAMETER ContainerName
Nom du conteneur PostgreSQL (défaut: aquasave-integration-postgres)

.EXAMPLE
.\scripts\backup_postgres_integration.ps1

.EXAMPLE
.\scripts\backup_postgres_integration.ps1 -OutputDir "C:\backups"
#>

[CmdletBinding()]
param(
    [string]$OutputDir = "C:\Users\User\Desktop\MS_Efrei\Data_Use_Case\Ecomapp\artifacts\integration\backups",
    [string]$ContainerName = "aquasave-integration-postgres"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $ts = Get-Date -Format "yyyy-MM-ddTHH:mm:ss.fffzzz"
    Write-Host "[$ts] [$Level] $Message"
}

$timestamp = Get-Date -Format "yyyyMMddHHmmss"
$outputFile = Join-Path $OutputDir "aquasave-integration-backup-$timestamp.dump"

# Créer le répertoire de sortie
if (-not (Test-Path $OutputDir)) {
    New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
}

Write-Log "Début de la sauvegarde vers: $outputFile"

# Récupérer le mot de passe admin depuis le secret
$pgAdminPwd = Get-Content "C:\Users\User\Desktop\MS_Efrei\Data_Use_Case\Ecomapp\secrets\pg_admin_password.txt" -Raw

# Exécuter pg_dump dans le conteneur (données uniquement, le schéma est recréé par les scripts)
$env:PGPASSWORD = $pgAdminPwd
docker exec -e PGPASSWORD=$pgAdminPwd $ContainerName pg_dump -U aquasave -d aquasave -Fc --data-only -f /tmp/backup.dump 2>&1

if ($LASTEXITCODE -ne 0) {
    throw "pg_dump a échoué (code $LASTEXITCODE)"
}

# Copier le fichier depuis le conteneur vers l'hôte
docker cp "${ContainerName}:/tmp/backup.dump" $outputFile

if (-not (Test-Path $outputFile)) {
    throw "Fichier de sauvegarde non créé: $outputFile"
}

$size = (Get-Item $outputFile).Length
Write-Log "Sauvegarde terminée: $outputFile ($size octets)"

# Nettoyer le fichier temporaire dans le conteneur
docker exec $ContainerName rm -f /tmp/backup.dump

return $outputFile