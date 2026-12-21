# Kubernetes with GitLab CI

Run Alembic in a short-lived [Job](https://kubernetes.io/docs/concepts/workloads/controllers/job/) inside the cluster. The GitLab runner only needs Kubernetes access. Both Jobs and both Deployments use the exact same image digest.

1. Copy this directory into your repo and include [gitlab-ci.yml](gitlab-ci.yml) from your pipeline. Define a `deploy` stage after the build. Export `IMAGE_DIGEST=sha256:…` from that build as a dotenv artifact. Use a protected runner with Bash, kubectl, jq and the production context selected.
2. Adjust the namespace, deployment names and container name in [deploy.sh](deploy.sh). Configure readiness probes and graceful shutdown for the API and worker. Make sure no separate GitOps controller overwrites the selected image.
3. Create a namespace-local `orders-db` Secret containing `DATABASE_URL` and an `orders-migrations` service account. Configure registry access and network policy. Restrict the runner’s permissions to this namespace. The image needs Alembic, the extension and the revision files on its default working path.

The [resource group](https://docs.gitlab.com/ci/resource_groups/) covers the entire release. Enable GitLab’s outdated deployment protection as well. The script checks [rollout status](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_rollout/kubectl_rollout_status/) for **both** Deployments. Terminating Pods may still be finishing work. Add an application-specific drain check before any incompatible change.

Each migration Job gets one attempt and a ten-minute deadline. A failed Job can take the full wait timeout to report failure. Inspect `kubectl -n orders logs job/<name>` before retrying. Finished Jobs remain available for a day.
