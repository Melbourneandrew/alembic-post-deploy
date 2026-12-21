#!/usr/bin/env bash
set -euo pipefail
: "${NAMESPACE:?}" "${IMAGE:?}"
[[ "$IMAGE" =~ @sha256:[a-f0-9]{64}$ ]] || { echo "Expected a pinned image" >&2; exit 1; }

k() { kubectl --namespace "$NAMESPACE" "$@"; }

migrate() {
  local phase=$1 job
  shift
  # Generate a distinct Job per phase. Reuse the app's DB settings, not the CI runner's.
  job=$(k create job "orders-$phase" --image="$IMAGE" --dry-run=client -o json -- "$@" |
    jq --arg phase "$phase" '
      del(.metadata.name) |
      .metadata.generateName = ("orders-" + $phase + "-") |
      .spec.backoffLimit = 0 |
      .spec.activeDeadlineSeconds = 600 |
      .spec.ttlSecondsAfterFinished = 86400 |
      .spec.template.spec.serviceAccountName = "orders-migrations" |
      .spec.template.spec.containers[0].envFrom = [{secretRef:{name:"orders-db"}}]' |
    k create -f - -o name)
  echo "Started $job"
  if ! k wait --for=condition=complete --timeout=11m "$job"; then
    k describe "$job"
    return 1
  fi
}

migrate upgrade alembic upgrade heads
for deployment in orders-web orders-worker; do
  k set image "deployment/$deployment" "app=$IMAGE"
done
for deployment in orders-web orders-worker; do
  k rollout status "deployment/$deployment" --timeout=8m
  k get "deployment/$deployment" -o json | jq -e --arg image "$IMAGE" '
    .status.availableReplicas > 0 and
    any(.spec.template.spec.containers[]; .name == "app" and .image == $image)' >/dev/null
done
migrate post-deploy alembic-pd post_deploy
