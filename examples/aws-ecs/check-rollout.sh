#!/usr/bin/env bash
set -euo pipefail
: "${ECS_CLUSTER:?}" "${IMAGE:?}" "${1:?Pass the ECS service names}"

aws ecs wait services-stable --cluster "$ECS_CLUSTER" --services "$@"
for service in "$@"; do
  # A rollback can also leave a service stable. Check the active task definition.
  if ! task=$(aws ecs describe-services --cluster "$ECS_CLUSTER" --services "$service" |
    jq -er '.services[0] | select(.status == "ACTIVE" and .desiredCount > 0 and .runningCount == .desiredCount
      and (.deployments | length) == 1 and .deployments[0].rolloutState == "COMPLETED")
      | .taskDefinition // empty'); then
    echo "$service has no completed, active deployment at its desired count" >&2
    exit 1
  fi
  if ! aws ecs describe-task-definition --task-definition "$task" |
    jq -e --arg image "$IMAGE" \
      'any(.taskDefinition.containerDefinitions[]; .name == "app" and .image == $image)' >/dev/null
  then
    echo "$service does not run the requested image" >&2
    exit 1
  fi
done
