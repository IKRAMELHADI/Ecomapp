#!/usr/bin/env bash
# Tests du service Auth sur une base PostgreSQL jetable, construite avec les migrations du projet.
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
here=$(pwd -W 2>/dev/null || pwd)
[ -f .env ] || python scripts/init_env.py
docker compose build -q postgres auth

net=auth-test-$RANDOM
trap 'docker rm -f $net-db >/dev/null 2>&1; docker network rm $net >/dev/null 2>&1' EXIT
docker network create $net >/dev/null
docker run -d --name $net-db --network $net -e POSTGRES_DB=aquasave -e POSTGRES_USER=aquasave -e POSTGRES_PASSWORD=owner \
  -e INVENTORY_DB_PASSWORD=x -e PAYMENTS_DB_PASSWORD=x -e ORDERS_DB_PASSWORD=x -e AUTH_DB_PASSWORD=auth-test -e OLIST_LOADER_DB_PASSWORD=x \
  ecomapp-postgres >/dev/null
# Le serveur redémarre une fois après les scripts d'initialisation : attendre qu'il réponde deux fois de suite.
ready=0
for _ in $(seq 90); do
  if docker exec $net-db pg_isready -U aquasave -d aquasave -h 127.0.0.1 >/dev/null 2>&1; then
    ready=$((ready + 1)); [ $ready -ge 3 ] && break
  else
    ready=0
  fi
  sleep 1
done
docker run --rm --user root --network $net -v "$here/services/auth-service:/service" -w /service \
  -e AUTH_TEST_DB_HOST=$net-db -e AUTH_TEST_DB_PASSWORD=auth-test market-auth \
  sh -c "pip install -q --root-user-action=ignore -r requirements-dev.txt >/dev/null && python -m pytest -q -p no:cacheprovider"
