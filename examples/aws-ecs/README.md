# GitHub Actions and Amazon ECS

The [workflow](deploy.yml) upgrades the database, deploys the API and worker, then [checks their task definitions](check-rollout.sh) before running post-deploy steps. [ECS can report a stable service](https://docs.aws.amazon.com/cli/latest/reference/ecs/wait/services-stable.html) after rolling back to the previous image.

## Setup

1. Copy `deploy.yml` to `.github/workflows/` and retain `examples/aws-ecs/check-rollout.sh`. Scope the existing `infra/` project to the app release. Review changes before approving production.
2. Use a trusted, ephemeral Linux runner in the `production-vpc` group with database access, Bash, GitHub CLI, jq, uv, AWS CLI v2 and your deployment tool. Restrict the runner and `production` environment to trusted main builds.
3. Configure AWS OIDC trust for this repository’s production environment. Set GitHub variables `DEPLOY_ROLE_ARN` and `AWS_REGION`, and the environment secret `DATABASE_URL`. Give the role ECR read, ECS describe and required deployment permissions.
4. Push an immutable commit SHA tag to ECR. Both ECS services must use that image by digest, a container named `app`, the ECS rolling controller, positive desired counts and health checks. Grant ECR pull access to their task execution roles.

## Deploy after a successful build

Add this job to the workflow that builds and pushes the image on main. Replace `build` with the ID of your image job. The called workflow reads the production environment’s secrets. You can also dispatch it manually for the current main commit.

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

GitHub [concurrency groups](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency) serialize runs within a repository. The workflow rejects builds behind main when they acquire the release slot. Coordinate other repositories separately.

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
