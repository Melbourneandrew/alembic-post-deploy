# Cloud Run with migration Jobs

[deploy.sh](deploy.sh) runs an upgrade Job, deploys a single HTTP service without traffic, verifies the ready revision’s image, then [moves traffic](https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration). The second Job runs only after the service reports 100% traffic on that revision.

- Preconfigure the `orders` service with a startup probe and two unscheduled [Jobs](https://docs.cloud.google.com/run/docs/execute/jobs), `orders-upgrade` and `orders-post-deploy`. Give each Job database access, a migration identity, a task timeout and a Secret Manager reference for `DATABASE_URL`.
- Use a single container for each service and Job. Include the app and revisions in the same image with `alembic` and `alembic-pd` on `PATH`. The script sets the Job commands and disables task retries.
- Run from one serialized pipeline with Bash, jq and authenticated gcloud. Set `PROJECT`, `REGION` and `IMAGE` (full Artifact Registry URL pinned by digest). Prevent concurrent updates to the service and Jobs.

In-flight requests and tagged URLs can still reach old code. If the pipeline stops during an execution, check the Job and traffic split before retrying.
