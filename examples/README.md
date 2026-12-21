# Deployment examples

Run `alembic upgrade heads`, deploy the app, verify the rollout, then run `alembic-pd post_deploy`. For example, add `invoices.paid_at` before the first worker writes to it and build the reporting index afterward.

| Release path | What must succeed before post-deploy |
| --- | --- |
| GitHub Actions + ECS using [CDK](aws-ecs/README.md#aws-cdk), [Terraform](aws-ecs/README.md#terraform) or [Pulumi](aws-ecs/README.md#pulumi) | Both services stabilize on task definitions with the expected image digest. |
| [GitLab CI + Kubernetes](kubernetes/) | Both Deployments finish rolling out the release image. |
| [Cloud Run](cloud-run/) | The ready revision receives 100% of untagged traffic. |
| [Docker Compose](compose/) | The replacement web container passes its readiness check. |

## Assumptions

- These templates deploy an existing app. [Configure Alembic](https://melbourneandrew.github.io/alembic-post-deploy/setup/) first, including completion history for an existing database. Package the driver, CLI tools, configuration and revisions with the release.
- Serialize the **whole release** per database, including recovery. The extension locks only its own commands. Use the same release throughout and reject stale builds.
- Every pending step must be safe while old requests finish. Readiness alone cannot tell you when to drop a column. Wait until all readers have stopped and the rollback window has closed, even if that takes another release.

## Recovery

If the upgrade fails, stop. If rollout fails, leave the compatible schema in place and check which version is serving traffic. A rollback can leave the old version healthy.

If post-deploy fails, inspect [partial changes](https://melbourneandrew.github.io/alembic-post-deploy/recovery/) before retrying. Use the same release environment and replace `abc123` with its applied Alembic revision ID.

```sh
alembic-pd -x through=abc123 post_deploy_status
```

Once safe, retry only the pending steps for that revision and its ancestors. For multiple independent heads, review each target separately.

```sh
alembic-pd -x through=abc123 post_deploy
```
