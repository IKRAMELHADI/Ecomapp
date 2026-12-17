#!/usr/bin/env bash
# Contrôles de configuration : copies partagées, compose, Kong, règles Prometheus.
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
here=$(pwd -W 2>/dev/null || pwd)

# Commandes et Paiement embarquent chacun leur copie du contrôle du jeton et du format d'erreur.
for file in aquasave_runtime.py api_contract.py; do
  cmp services/orders-service/$file services/payment-service/$file
done
echo "copies partagées identiques"

[ -f .env ] || python scripts/init_env.py
docker compose config -q
echo "compose valide"

docker run --rm -v "$here/gateway:/g:ro" -e KONG_DATABASE=off kong:3.9.1 kong config parse /g/kong.yml

docker run --rm --entrypoint promtool -v "$here/observability/prometheus/prometheus.yml:/etc/prometheus/prometheus.yml:ro" \
  -v "$here/observability/prometheus/alerts.yml:/etc/prometheus/alerts.yml:ro" -v "$here/data/prometheus:/etc/prometheus/data:ro" prom/prometheus:v3.5.0 check config /etc/prometheus/prometheus.yml
docker run --rm --entrypoint promtool -v "$here/observability/prometheus:/p:ro" -w /p \
  prom/prometheus:v3.5.0 test rules alerts.test.yml
