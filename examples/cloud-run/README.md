# Cloud Run with migration Jobs

Use this for a single HTTP service. Run [deploy.sh](deploy.sh) from a serialized release job with Bash, jq and an authenticated gcloud CLI. Set `PROJECT`, `REGION` and `IMAGE` (a full Artifact Registry URL including its digest). Keep the production project explicit.

Provision the `orders` service and two [Cloud Run Jobs](https://docs.cloud.google.com/run/docs/execute/jobs) named `orders-upgrade` and `orders-post-deploy` first. Give the Jobs database connectivity, a migration identity, a suitable timeout and a Secret Manager reference for `DATABASE_URL`. Leave them unscheduled. The same single-container image needs the app, the revision files, `alembic` and `alembic-pd`.

The script [updates each Job](https://docs.cloud.google.com/sdk/gcloud/reference/run/jobs/update) to use the release image and waits for its execution. Between them, it deploys without traffic, [routes requests to the ready revision](https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration) and checks the allocation. Use a startup probe that tests real readiness.

A traffic switch only controls new requests. Earlier requests, tagged revision URLs and other consumers may still use the old schema. Keep these steps compatible or add a separate drain and rollback-window check. If the switch fails, check the active traffic split before retrying.
