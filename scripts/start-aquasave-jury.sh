#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
if [[ $# != 1 || ! -r $1 ]]; then
  printf '%s\n' 'Usage : bash scripts/start-aquasave-jury.sh /chemin/prive/aquasave.env' >&2
  exit 2
fi
env_file=$(cd -- "$(dirname -- "$1")" && pwd)/$(basename -- "$1")
project=aquasave-verify-final
cd "$root"

docker info --format '{{.ServerVersion}}' >/dev/null
export AQUASAVE_RECETTE_NETWORK="${project}_aquasave-integration"
export OTEL_EXPORTER_OTLP_ENDPOINT=http://aquasave-otel:4318
export PROMETHEUS_URL=http://prometheus:9090

recipe=(docker compose --env-file "$env_file" -p "$project" -f compose.recette-kafka.yml --profile metier)
supervision=(docker compose -p aquasave-observability -f observability/compose.yml -f observability/compose.recette.yml)

"${recipe[@]}" config --format json |
  AQUASAVE_SECRET_PROJECT="$project" python3 -c '
import json, os, stat, subprocess, sys
from pathlib import Path
config = json.load(sys.stdin)
required = ("pg_admin_password", "inventory_db_password", "payments_db_password", "orders_db_password")
paths = {}
for name in required:
    path = Path(config["secrets"][name]["file"])
    if not path.is_file() or not os.access(path, os.R_OK) or path.stat().st_size == 0:
        print(f"Secret requis indisponible : {name}", file=sys.stderr)
        sys.exit(2)
    paths[name] = path

container = os.environ["AQUASAVE_SECRET_PROJECT"] + "-postgres"
mounts = json.loads(subprocess.check_output(["docker", "inspect", "-f", "{{json .Mounts}}", container]))
for mount in mounts:
    name = Path(mount["Destination"]).name
    if mount["Type"] != "bind" or name not in paths:
        continue
    target = Path(mount["Source"])
    if target.resolve() == paths[name].resolve():
        continue
    content = paths[name].read_bytes()
    if target.exists():
        if target.is_symlink() or not target.is_file() or target.read_bytes() != content:
            sys.exit(f"Montage de recette incompatible : {name}")
        continue
    if target.parent.parent != Path("/tmp") or not target.parent.name.startswith("aquasave-final-live."):
        sys.exit(f"Montage manquant à rétablir : {name}")
    target.parent.mkdir(mode=0o700, exist_ok=True)
    metadata = target.parent.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
        sys.exit(f"Dossier de montage insuffisamment protégé : {name}")
    with os.fdopen(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),"wb") as stream:
        stream.write(content)
'
docker volume inspect "${project}_integration_postgres_data" >/dev/null
"${recipe[@]}" up -d --no-build --no-recreate --wait --wait-timeout 60 postgres kafka minio mongodb
"${recipe[@]}" exec -T postgres psql -U aquasave -d aquasave -At   -c "SELECT to_regclass('orders.customer_accounts') IS NOT NULL" | grep -qx t || {
    printf '%s\n' 'Migration des comptes clients requise avant le démarrage.' >&2
    exit 2
}
"${supervision[@]}" up -d --no-build
"${recipe[@]}" up -d --no-build --no-recreate --wait --wait-timeout 60 inventory payments
"${recipe[@]}" up -d --build --no-deps catalog gateway orders frontend
"${recipe[@]}" up -d --no-build --no-recreate inventory payments dashboard-api spark-orders ingest-raw   orders-relay inventory-relay payments-relay
"${recipe[@]}" port frontend 80
