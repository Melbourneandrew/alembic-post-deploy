#!/usr/bin/env bash
set -euo pipefail
: "${NAMESPACE:?}" "${IMAGE:?}"
[[ "$IMAGE" =~ @sha256:[a-f0-9]{64}$ ]] || { echo "Expected a pinned image" >&2; exit 1; }

k() { kubectl --namespace "$NAMESPACE" "$@"; }

migrate() {
  local phase=$1 job condition deadline
  shift
  # Let the API server assign a fresh Job name on every run.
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
  # A wait for Complete alone times out even when the Job has already failed.
  deadline=$((SECONDS + 660))
  while (( SECONDS < deadline )); do
    condition=$(k get "$job" -o json | jq -r '
      .status.conditions[]? | select(.status == "True") |
      select(.type == "Complete" or .type == "Failed") | .type')
    case "$condition" in
      Complete) return 0 ;;
      Failed) break ;;
    esac
    sleep 5
  done
  echo "Migration failed or timed out. Inspect kubectl -n $NAMESPACE logs $job" >&2
  return 1
}

migrate upgrade alembic upgrade heads
for deployment in orders-web orders-worker; do
  k set image "deployment/$deployment" "app=$IMAGE"
done
for deployment in orders-web orders-worker; do
  k rollout status "deployment/$deployment" --timeout=8m
  k get "deployment/$deployment" -o json | jq -e --arg image "$IMAGE" '
    .spec.replicas > 0 and .status.observedGeneration == .metadata.generation and
    .status.updatedReplicas == .spec.replicas and .status.availableReplicas == .spec.replicas and
    any(.spec.template.spec.containers[]; .name == "app" and .image == $image)' >/dev/null
done
migrate post-deploy alembic-pd post_deploy
