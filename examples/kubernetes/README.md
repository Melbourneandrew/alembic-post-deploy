# Kubernetes with GitLab CI

[deploy.sh](deploy.sh) runs each migration phase in a [Job](https://kubernetes.io/docs/concepts/workloads/controllers/job/). Between Jobs it updates the API and worker and checks [rollout status](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_rollout/kubectl_rollout_status/) and the image digest on both Deployments.

1. Keep this directory at `examples/kubernetes/` and include [gitlab-ci.yml](gitlab-ci.yml) from your pipeline. Pass `IMAGE_DIGEST=sha256:…` as a dotenv artifact from the build that pushed to `CI_REGISTRY_IMAGE`. Define the `deploy` stage and enable GitLab’s outdated deployment protection.
2. Use a protected runner with Bash, kubectl, jq and the production context selected. Restrict permissions to the `orders` namespace. Give this pipeline exclusive control of the image fields. Use the same [resource group](https://docs.gitlab.com/ci/resource_groups/) for other deploys in this project.
3. Configure registry access, an `orders-migrations` service account and an `orders-db` Secret containing `DATABASE_URL`. Set readiness probes and graceful shutdown for the `app` container in `orders-web` and `orders-worker`. Terminating Pods may still be finishing work.

Jobs have a ten-minute deadline and no configured retries. Kubernetes can still start a program twice. Make independently committed work safe to repeat. Inspect `kubectl -n orders logs job/<name>` before retrying. Jobs expire after a day.
