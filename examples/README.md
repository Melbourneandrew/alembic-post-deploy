# Deployment examples

Suppose a release starts writing `invoices.paid_at`. The column has to exist before the first new worker starts. The reporting index can wait until the rollout finishes. Each example puts the deploy in between those two Alembic commands.

| Your release process | Start here | What the pipeline checks |
| --- | --- | --- |
| GitHub Actions + AWS CDK | [CDK stack](aws-ecs/README.md#aws-cdk) | The API and worker run the expected ECS task image after CloudFormation finishes. |
| GitHub Actions + Terraform | [Saved plan](aws-ecs/README.md#terraform) | Both ECS services reached the image from the applied plan. |
| GitHub Actions + Pulumi | [Stack update](aws-ecs/README.md#pulumi) | Both ECS services reached the image passed to the stack. |
| GitLab CI + Kubernetes | [Jobs and Deployments](kubernetes/) | The upgrade Job completed and both Deployments rolled out. |
| Cloud Run | [Jobs and traffic switch](cloud-run/) | The new revision receives all untagged service traffic. |
| Docker Compose | [Single Linux host](compose/) | The replacement web container passes its readiness check. |

The three AWS examples share [one GitHub Actions workflow](aws-ecs/deploy.yml). Select a tool in the workflow and remove the other two deploy steps. Choose one release path per database. These are templates for an existing application. They do not provision accounts, networks or databases.

## Before copying an example

- [Configure Alembic](https://melbourneandrew.github.io/alembic-post-deploy/setup/) in the app. Include the database driver, `alembic-post-deploy`, `alembic.ini` and revision files in the release. Make sure `env.py` reads the migration database URL. Run `init_ledger` once when adopting on an existing database and reconcile historical steps.
- Build once. Use the same release for the upgrade, application and post-deploy command. The examples assume the release contains every revision you want to apply with `upgrade heads`.
- Serialize the **whole release** per database, including any manual recovery. The extension’s database lock only coordinates its own commands. Prevent stale releases from running out of order.
- Use these automatic post-deploy steps for work that can safely run while old requests finish. Index creation can still lock a table. Choose a database-specific online strategy where needed. For a column drop, wait until every consumer has stopped using it and the rollback window has closed. Put the drop in a later revision if necessary.

## When something fails

If the upgrade fails, stop before deploying. If rollout fails, leave the compatible schema in place and check which version is serving traffic. A successful rollback can leave the old version healthy.

If a post-deploy step fails, the app may already be live. Inspect [partial changes](https://melbourneandrew.github.io/alembic-post-deploy/recovery/) before retrying. From the same release environment, use the **applied Alembic revision ID** for this release, for example `abc123`.

```sh
alembic-pd -x through=abc123 post_deploy_status
```

Once the operation is safe to repeat, run just the outstanding steps for that revision and its ancestors.

```sh
alembic-pd -x through=abc123 post_deploy
```

A single target excludes independent branches. For multiple heads, review each target. Never rerun an entire deployment just to retry a partially committed change.
