#!/usr/bin/env bash
set -euo pipefail
: "${PROJECT:?}" "${REGION:?}" "${IMAGE:?}"
[[ "$IMAGE" =~ @sha256:[a-f0-9]{64}$ ]] || { echo "Expected a pinned image" >&2; exit 1; }

run() { gcloud run "$@" --project="$PROJECT" --region="$REGION" --quiet; }

migrate() {
  local job=$1 command=$2 args=$3
  run jobs update "$job" --image="$IMAGE" --command="$command" --args="$args" \
    --tasks=1 --parallelism=1 --max-retries=0
  run jobs execute "$job" --wait
}

migrate orders-upgrade alembic upgrade,heads
run deploy orders --image="$IMAGE" --no-traffic
revision=$(run services describe orders --format=json | jq -er --arg image "$IMAGE" '
  select(.spec.template.spec.containers[0].image == $image) |
  .status | select(.latestCreatedRevisionName == .latestReadyRevisionName) |
  .latestReadyRevisionName // empty')
test -n "$revision"
run services update-traffic orders --to-revisions="$revision=100"
run services describe orders --format=json | jq -e --arg rev "$revision" \
  'any(.status.traffic[]; .revisionName == $rev and .percent == 100)' >/dev/null
migrate orders-post-deploy alembic-pd post_deploy
