#!/bin/sh
set -eu
# La clé commune reste dans .env : elle est injectée au démarrage, jamais écrite dans l'image.
case "${AQUASAVE_JWT_SECRET:-}" in
  "" | *[!A-Za-z0-9_-]*) echo "AQUASAVE_JWT_SECRET absente ou avec des caractères hors [A-Za-z0-9_-]" >&2; exit 1 ;;
esac
sed "s/__JWT_SECRET__/$AQUASAVE_JWT_SECRET/" /etc/kong/kong.yml > /tmp/kong.yml
exec /docker-entrypoint.sh "$@"
