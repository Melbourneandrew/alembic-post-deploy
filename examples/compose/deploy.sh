#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
: "${IMAGE:?Set IMAGE to the release image}"

# All deployers on this host must use this same lock and Compose project.
exec 9>"${HOME}/.orders-production.lock"
flock -n 9 || { echo "A release is already running" >&2; exit 1; }

docker compose pull web
docker compose run --rm --no-deps migrate alembic upgrade heads
docker compose up -d --wait --wait-timeout 150 web
docker compose run --rm --no-deps migrate alembic-pd post_deploy_status
docker compose run --rm --no-deps migrate alembic-pd post_deploy
