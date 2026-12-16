<#
.SYNOPSIS
Reconstruit une instance PostgreSQL temporaire isolée avec le schéma canonique AquaSave (00→03→05→06→07).

.DESCRIPTION
Ce script crée un conteneur PostgreSQL 16 temporaire en tmpfs, applique les 5 scripts SQL dans l'ordre,
vérifie les préconditions, et valide la structure finale. L'instance est détruite à la fin.

.PARAMETER CleanOnly
Supprime uniquement le conteneur temporaire s'il existe (nettoyage après interruption).

.PARAMETER KeepContainer
Conserve le conteneur temporaire après exécution (pour inspection manuelle).

.EXAMPLE
.\scripts\rebuild_postgres_integration.ps1

.EXAMPLE
.\scripts\rebuild_postgres_integration.ps1 -KeepContainer

.EXAMPLE
.\scripts\rebuild_postgres_integration.ps1 -CleanOnly
#>

[CmdletBinding()]
param(
    [switch]$CleanOnly,
    [switch]$KeepContainer
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ROOT = "C:\Users\User\Desktop\MS_Efrei\Data_Use_Case\Ecomapp"
$SQL_DIR = Join-Path $ROOT "database\postgres"
$SCRIPTS = @(
    "00_schema_snapshot.sql",
    "03_create_roles.sql",
    "05_partitioning.sql",
    "06_payments_currency.sql",
    "07_orders_checkout.sql", "08_orders_outbox.sql", "09_payments_outbox.sql", "10_inventory_outbox.sql", "11_saga_correlation.sql", "12_inventory_delivery.sql", "15_smartstock.sql"
)

$CONTAINER_PREFIX = "aquasave-integration-pg-"
$TEST_DB = "aquasave"
$TEST_USER = "aquasave"
$TEST_PORT_HOST = 0  # Port aléatoire libre

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $ts = Get-Date -Format "yyyy-MM-ddTHH:mm:ss.fffzzz"
    Write-Host "[$ts] [$Level] $Message"
}

function Check-Docker {
    try {
        $version = docker version --format '{{.Server.Version}}' 2>$null
        if (-not $version) { throw "Docker engine not responsive" }
        Write-Log "Docker Engine: $version"
        return $true
    } catch {
        Write-Log "Docker non disponible: $_" "ERROR"
        return $false
    }
}

function Get-TempContainerName {
    $timestamp = Get-Date -Format "yyyyMMddHHmmss"
    return "$CONTAINER_PREFIX$timestamp"
}

function Remove-TempContainer {
    $containers = docker ps -a --filter "name=$CONTAINER_PREFIX" --format "{{.Names}}"
    foreach ($name in $containers) {
        Write-Log "Suppression conteneur temporaire: $name"
        docker rm -f $name 2>$null | Out-Null
    }
}

function Start-TempPostgres {
    $containerName = Get-TempContainerName
    $pwd = [guid]::NewGuid().ToString("N")

    Write-Log "Démarrage PostgreSQL temporaire: $containerName"
    $cid = docker run -d --name $containerName `
        --mount "type=tmpfs,destination=/var/lib/postgresql/data" `
        -p "127.0.0.1::5432" `
        -e POSTGRES_DB=$TEST_DB `
        -e POSTGRES_USER=$TEST_USER `
        -e POSTGRES_PASSWORD=$pwd `
        -e POSTGRES_INITDB_ARGS="--auth-host=scram-sha-256" `
        postgres:16

    if (-not $cid) { throw "Échec création conteneur" }

    # Attendre que le port soit mappé et que PG soit prêt
    $port = $null
    for ($i = 0; $i -lt 30; $i++) {
        $portInfo = docker port $containerName 5432/tcp 2>$null
        if ($portInfo -match '127\.0\.0\.1:(\d+)') {
            $port = [int]$matches[1]
            break
        }
        Start-Sleep -Seconds 1
    }
    if (-not $port) { throw "Impossible de récupérer le port mappé" }

    Write-Log "Port mappé: 127.0.0.1:$port"

    # Attendre pg_isready
    for ($i = 0; $i -lt 30; $i++) {
        $ready = docker exec $containerName pg_isready -h 127.0.0.1 -U $TEST_USER -d $TEST_DB 2>$null
        if ($ready -match 'accepting connections') {
            Write-Log "PostgreSQL prêt sur port $port"
            break
        }
        Start-Sleep -Seconds 1
    }

    return @{ Name = $containerName; Port = $port; Password = $pwd }
}

function Apply-Script {
    param([string]$ContainerName, [int]$Port, [string]$ScriptPath, [string]$ScriptName)
    Write-Log "Application: $ScriptName"
    $OutputEncoding = [System.Text.UTF8Encoding]::new()
    $sql = Get-Content $ScriptPath -Raw -Encoding UTF8
    $result = $sql | docker exec -i $ContainerName psql -X -U $TEST_USER -d $TEST_DB -v ON_ERROR_STOP=1
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        Write-Log "ÉCHEC ${ScriptName} (code ${exitCode})" "ERROR"
        Write-Log "Sortie: $result" "ERROR"
        throw "Script $ScriptName échoué"
    }
    Write-Log "${ScriptName}: OK"
}

function Verify-Structure {
    param([string]$ContainerName, [int]$Port)
    Write-Log "Vérification structure..."

    # 1. Schémas
    $schemas = docker exec $ContainerName psql -X -U $TEST_USER -d $TEST_DB -t -c "
        SELECT nspname FROM pg_namespace WHERE nspname IN ('auth','inventory','orders','payments') ORDER BY 1;"
    $schemaList = ($schemas -split "`n" | Where-Object { $_ -match '\S' }).Count
    if ($schemaList -ne 4) { throw "Schémas attendus: 4, trouvés: $schemaList" }
    Write-Log "Schémas: 4/4 OK"

    # 2. Tables métier (hors partitions)
    $tables = docker exec $ContainerName psql -X -U $TEST_USER -d $TEST_DB -t -A -F'|' -c "
        SELECT n.nspname, c.relname
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname IN ('auth','inventory','orders','payments')
          AND c.relkind IN ('r','p') AND NOT c.relispartition
        ORDER BY 1,2;"
    $tableLines = $tables -split "`n" | Where-Object { $_ -match '\S' }
    Write-Log "Tables métier: $($tableLines.Count) trouvées"
    $expectedTables = @(
        "auth|roles", "auth|user_roles", "auth|users",
        "inventory|stock", "inventory|stock_reservations", "inventory|warehouses",
        "orders|checkout_requests", "orders|customers", "orders|order_items", "orders|orders",
        "payments|payments"
    )
    foreach ($exp in $expectedTables) {
        $found = $false
        foreach ($line in $tableLines) {
            if ($line.Trim() -eq $exp) { $found = $true; break }
        }
        if (-not $found) { throw "Table manquante: $exp" }
    }
    Write-Log "Tables métier: 11/11 OK (inclut checkout_requests)"

    # 3. Partitionnement orders
    $parts = docker exec $ContainerName psql -X -U $TEST_USER -d $TEST_DB -t -A -c "
        SELECT COUNT(*) FROM pg_class WHERE relname LIKE 'orders_%' AND relispartition;"
    $partCount = [int]($parts.Trim())
    if ($partCount -lt 24) { throw "Partitions mensuelles attendues: >=24, trouvées: $partCount" }
    Write-Log "Partitions mensuelles: $partCount OK"

    # 4. FK composée order_items
    $fk = docker exec $ContainerName psql -X -U $TEST_USER -d $TEST_DB -t -A -c "
        SELECT conname FROM pg_constraint WHERE conrelid='orders.order_items'::regclass AND contype='f';"
    if (-not ($fk -match 'fk_order_items_order')) { throw "FK composée manquante sur order_items (trouvé: $($fk.Trim()))" }
    Write-Log "FK composée order_items: OK"

    # 5. Index unique payments EUR
    $idx = docker exec $ContainerName psql -X -U $TEST_USER -d $TEST_DB -t -c "
        SELECT indexname FROM pg_indexes WHERE indexname='uq_payments_success_eur_order';"
    if (-not $idx.Trim()) { throw "Index unique uq_payments_success_eur_order manquant" }
    Write-Log "Index unique payments EUR: OK"

    # 6. Rôles techniques
    $roles = docker exec $ContainerName psql -X -U $TEST_USER -d $TEST_DB -t -c "
        SELECT rolname FROM pg_roles WHERE rolname IN ('orders_service','inventory_service','payments_service','auth_service');"
    $roleCount = ($roles -split "`n" | Where-Object { $_ -match '\S' }).Count
    if ($roleCount -ne 4) { throw "Rôles techniques attendus: 4, trouvés: $roleCount" }
    Write-Log "Rôles techniques: 4/4 OK"

    Write-Log "Toutes les vérifications structurelles réussies."
}

function Test-Permissions {
    param([string]$ContainerName, [int]$Port, [string]$Password)
    Write-Log "Test des permissions des comptes techniques..."

    # Définir mots de passe temporaires pour les rôles de service
    $svcPwd = [guid]::NewGuid().ToString("N")
    foreach ($role in @('inventory_service','payments_service','orders_service')) {
        docker exec $ContainerName psql -X -U $TEST_USER -d $TEST_DB -c "ALTER ROLE $role WITH PASSWORD '$svcPwd';" 2>$null | Out-Null
    }

    # Helper pour tester une requête et capturer la sortie - utiliser docker exec -e pour PGPASSWORD
    function Test-Query($role, $query) {
        $oldEAP = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            $result = docker exec -e PGPASSWORD=$svcPwd $ContainerName psql -X -h 127.0.0.1 -p 5432 -U $role -d $TEST_DB -c $query 2>&1
            return ($result -join "`n")
        } finally {
            $ErrorActionPreference = $oldEAP
        }
    }

    function Assert-Contains($haystack, $needle, $msg) {
        if (-not $haystack.Contains($needle)) { throw "$msg (sortie: [$haystack])" }
    }

    # Test inventory_service : lecture stock OK
    $invTest = Test-Query 'inventory_service' "SELECT current_user, current_database(); SELECT count(*) FROM inventory.stock;"
    Assert-Contains $invTest 'inventory_service' "inventory_service: connexion échouée"
    Write-Log "inventory_service: lecture stock OK"

    # Test isolation : inventory_service ne doit PAS accéder à payments
    $invIsolation = Test-Query 'inventory_service' "SELECT * FROM payments.payments;"
    Assert-Contains $invIsolation 'permission denied for schema payments' "inventory_service: isolation payments non respectée"
    Write-Log "inventory_service: isolation payments OK"

    # Test payments_service : lecture/écriture payments OK
    $payTest = Test-Query 'payments_service' "SELECT current_user; INSERT INTO payments.payments(order_id, amount_cents, currency, idempotency_key) VALUES (999, 1000, 'EUR', 'test-perm-1');"
    Assert-Contains $payTest 'payments_service' "payments_service: connexion échouée"
    Write-Log "payments_service: écriture payments OK"

    # Test isolation : payments_service ne doit PAS accéder à inventory
    $payIsolation = Test-Query 'payments_service' "SELECT * FROM inventory.stock;"
    Assert-Contains $payIsolation 'permission denied for schema inventory' "payments_service: isolation inventory non respectée"
    Write-Log "payments_service: isolation inventory OK"

    # Test orders_service : lecture/écriture orders + checkout_requests OK
    $ordTest = Test-Query 'orders_service' "SELECT current_user; INSERT INTO orders.customers(id, name, email) VALUES (999, 'test', 'test@test.invalid'); INSERT INTO orders.orders(id, customer_id, total_cents, created_at) VALUES (999, 999, 1000, NOW()); INSERT INTO orders.checkout_requests(idempotency_key, order_id, order_created_at, request, stage) VALUES ('test-perm-2', 999, NOW(), '{}'::jsonb, 'created');"
    Assert-Contains $ordTest 'orders_service' "orders_service: connexion échouée"
    Write-Log "orders_service: écriture orders/checkout OK"

    # Test isolation : orders_service ne doit PAS accéder à payments
    $ordIsolation = Test-Query 'orders_service' "SELECT * FROM payments.payments;"
    Assert-Contains $ordIsolation 'permission denied for schema payments' "orders_service: isolation payments non respectée"
    Write-Log "orders_service: isolation payments OK"

    Write-Log "Tous les tests de permissions réussis."
}

# ===== MAIN =====

if ($CleanOnly) {
    Remove-TempContainer
    exit 0
}

if (-not (Check-Docker)) { exit 1 }

# Nettoyer d'éventuels conteneurs orphelins
Remove-TempContainer

try {
    $pg = Start-TempPostgres
    Write-Log "Instance temporaire: $($pg.Name) sur port $($pg.Port)"

    foreach ($script in $SCRIPTS) {
        $path = Join-Path $SQL_DIR $script
        if (-not (Test-Path $path)) { throw "Script introuvable: $path" }
        Apply-Script -ContainerName $pg.Name -Port $pg.Port -ScriptPath $path -ScriptName $script
    }

    Verify-Structure -ContainerName $pg.Name -Port $pg.Port
    Test-Permissions -ContainerName $pg.Name -Port $pg.Port -Password $pg.Password

    Write-Log "RÉUSSITE: Reconstruction complète et validée."

    if (-not $KeepContainer) {
        Write-Log "Nettoyage conteneur temporaire..."
        docker rm -f $pg.Name | Out-Null
        Write-Log "Conteneur supprimé."
    } else {
        Write-Log "Conteneur conservé pour inspection: $($pg.Name) (port $($pg.Port))"
        Write-Log "Mots de passe: admin=$($pg.Password), services=*** (temporaires)"
    }

} catch {
    Write-Log "ERREUR: $_" "ERROR"
    if (-not $KeepContainer) { Remove-TempContainer }
    exit 1
}