$ErrorActionPreference = 'Stop'
Push-Location (Resolve-Path "$PSScriptRoot/../..")
try {
    $out = Join-Path $env:TEMP ("allocation-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory $out | Out-Null
    $sources = (Get-ChildItem services/stock-service/src/main/java/fr/aquasave/inventory/allocation/*.java).FullName
    javac -encoding UTF-8 --release 21 -d $out @sources scripts/smartstock/SmartStockBenchmark.java
    if ($LASTEXITCODE) {throw 'Compilation failed'}
    java -Xms512m -Xmx512m -cp $out SmartStockBenchmark "$out/result.csv"
    if ($LASTEXITCODE) {throw 'Benchmark failed'}
    python scripts/smartstock/report.py "$out/result.csv"
    if ($LASTEXITCODE) {throw 'Report failed'}
} finally {Pop-Location}
