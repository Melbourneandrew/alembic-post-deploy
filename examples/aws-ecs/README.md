# GitHub Actions and Amazon ECS

Use this for a Python API and a queue worker that share a database and an image. A build job has already pushed the commit SHA as an immutable ECR tag. The [workflow](deploy.yml) resolves its digest, upgrades from the same checkout, deploys both services and checks [which image actually won](check-rollout.sh). An [ECS stability check](https://docs.aws.amazon.com/cli/latest/reference/ecs/wait/services-stable.html) can also succeed after an automatic rollback.

## Wire it into your repo

1. Copy `deploy.yml` to `.github/workflows/` and retain `examples/aws-ecs/check-rollout.sh`. Use an isolated, ephemeral Linux runner in the `production-vpc` group with database access, Bash, uv, jq, AWS CLI v2 and your chosen deployment tool. Restrict this runner and the protected `production` environment to trusted releases from main.
2. Configure GitHub OIDC for the deployment role. Restrict its trust to this repository’s production environment. Set `DEPLOY_ROLE_ARN` and `AWS_REGION` as environment variables in GitHub and `DATABASE_URL` as an environment secret. Your Alembic `env.py` must read it. Grant the role the required ECR, ECS and infrastructure permissions.
3. Edit the cluster, repository and service names. Both services use the ECS rolling controller with a load balancer or container health checks, positive desired counts and a container named `app`. Grant the task execution role ECR pull access. Give workers a real readiness check. The AWS waiter times out after about ten minutes.
4. Choose **one** tool below. Put the existing infrastructure app under `infra/` and scope its deployment to the application release. Require review before production changes. The workflow assumes the database, networking and registry already exist.

## Deploy after a successful build

Add this job to the workflow that builds and pushes the image on main. Replace `build` with the ID of your image job. The called workflow reads the production environment’s secrets. You can also dispatch it manually for an already published commit on main.

```yaml
jobs:
  # Keep your existing build job here.
  release:
    needs: build
    if: github.ref == 'refs/heads/main'
    permissions:
      contents: read
      id-token: write
    uses: ./.github/workflows/deploy.yml
```

GitHub [concurrency groups](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency) serialize releases within one repository. They do not guarantee commit order. Reject superseded builds in your release process and coordinate separately if other repositories write to the same database.

## AWS CDK

Set `DEPLOY_TOOL: cdk`. Install the locked CDK CLI and Python dependencies on the runner before the upgrade. The workflow deploys the `Orders` stack. Read its [CLI context](https://docs.aws.amazon.com/cdk/v2/guide/context.html) when defining both containers.

```python
from aws_cdk import aws_ecs as ecs

image = ecs.ContainerImage.from_registry(self.node.get_context("image"))
web_task.add_container("app", image=image, command=["python", "-m", "orders.web"])
worker_task.add_container("app", image=image, command=["python", "-m", "orders.worker"])
```

## Terraform

Set `DEPLOY_TOOL: terraform`. Use a locked remote backend for production. The workflow [applies a saved plan](https://developer.hashicorp.com/terraform/tutorials/automation/automate-terraform) on the same ephemeral runner. Keep plan files out of source control and logs.

```hcl
variable "image" {
  type = string
}

# Merge these fields into each existing task definition's container object.
locals {
  app = { name = "app", image = var.image, essential = true }
  web = merge(local.app, { command = ["python", "-m", "orders.web"] })
  worker = merge(local.app, { command = ["python", "-m", "orders.worker"] })
}
```

Use `jsonencode([local.web])` and `jsonencode([local.worker])` with the appropriate task settings. Point each ECS service at its new task definition ARN. Retain your existing port mappings, secrets and logging.

## Pulumi

Set `DEPLOY_TOOL: pulumi`, change the fully qualified stack name and supply `PULUMI_ACCESS_TOKEN` for Pulumi Cloud. Install the stack dependencies first. [pulumi up](https://www.pulumi.com/docs/iac/cli/commands/pulumi_up/) supplies the image through stack config.

```python
import pulumi

image = pulumi.Config().require("image")
web_container = {"name": "app", "image": image, "command": ["python", "-m", "orders.web"]}
worker_container = {"name": "app", "image": image, "command": ["python", "-m", "orders.worker"]}
```

Merge these fields into your existing container definitions, serialize each list with `pulumi.Output.json_dumps` and pass each task definition’s ARN to its ECS service.
