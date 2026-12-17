#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
mode=${1:---web}
if [[ $# -gt 1 || ! $mode =~ ^--(web|commerce|full)$ ]]; then
  printf '%s\n' 'Usage : bash scripts/start-aquasave.sh [--web|--commerce|--full]' >&2
  exit 2
fi
project=${AQUASAVE_PUBLICATION_PROJECT:-aquasave-publication}
if [[ ! $project =~ ^aquasave-publication(-[a-z0-9]+)*$ ]]; then
  printf '%s\n' 'Choisir un nom de projet commençant par aquasave-publication.' >&2
  exit 2
fi
docker info --format '{{.ServerVersion}}' >/dev/null
python3 scripts/init_env.py

export RECETTE_SECRETS_DIR="$root/secrets"
export AQUASAVE_WEB_PORT=${AQUASAVE_WEB_PORT:-5190}
export AQUASAVE_PROMETHEUS_PORT=${AQUASAVE_PROMETHEUS_PORT:-9096}
export AQUASAVE_GRAFANA_PORT=${AQUASAVE_GRAFANA_PORT:-3090}
export AQUASAVE_JAEGER_PORT=${AQUASAVE_JAEGER_PORT:-16696}
export AQUASAVE_OTLP_PORT=${AQUASAVE_OTLP_PORT:-4328}
export AQUASAVE_RECETTE_NETWORK="${project}_aquasave-integration"
export OTEL_EXPORTER_OTLP_ENDPOINT=http://aquasave-otel:4318
export PROMETHEUS_URL=http://prometheus:9090
export RECETTE_SPARK_MASTER=${RECETTE_SPARK_MASTER:-local[1]}
compose=(docker compose --env-file "$root/.env" -p "$project" -f compose.recette-kafka.yml -f compose.publication.yml --profile metier --profile quarantaine)
supervision=(docker compose -p "${project}-obs" -f observability/compose.yml -f observability/compose.recette.yml -f observability/compose.publication.yml)

"${compose[@]}" build catalog gateway frontend
"${compose[@]}" up -d --wait --wait-timeout 180 mongodb catalog gateway frontend
python3 scripts/seed/seed_catalog.py --apply --catalog-only --mongo-container "$project-mongodb"
printf 'AquaSave http://127.0.0.1:%s\n' "$AQUASAVE_WEB_PORT"
[[ $mode != --web ]] || exit 0

"${compose[@]}" build postgres inventory payments orders orders-relay inventory-relay payments-relay
"${compose[@]}" up -d --wait --wait-timeout 180 postgres kafka inventory payments orders
token=$("${compose[@]}" exec -T catalog python -c \
  'from services.security import Principal, issue_token; print(issue_token(Principal("demo-seed", "admin")))')
AQUASAVE_INVENTORY_TOKEN="$token" python3 scripts/seed/seed_catalog.py --apply \
  --mongo-container "$project-mongodb" --inventory-url "http://127.0.0.1:$AQUASAVE_WEB_PORT"
unset token
"${compose[@]}" up -d orders-relay inventory-relay payments-relay
[[ $mode == --full ]] || exit 0

# Construire le contexte Data une fois. Les jobs partagent la même image.
"${compose[@]}" build spark-orders dashboard-api
"${compose[@]}" up -d --wait --wait-timeout 180 minio dashboard-api
"${supervision[@]}" up -d
"${compose[@]}" up -d data-exporter payment-failures spark-orders ingest-raw stage-events
