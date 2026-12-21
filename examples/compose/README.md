# Docker Compose on one Linux host

Use this for a single web service behind a reverse proxy, with an external database. The web container is replaced in place, so expect a brief interruption.

Copy [compose.yml](compose.yml) and [deploy.sh](deploy.sh) to a stable directory on the host. Provision `app.env` alongside them from your secret manager with restricted permissions. Supply `DATABASE_URL` for the app and Alembic. Use separate migration credentials if your roles differ. Keep this file out of Git.

The image must support command overrides, run `python -m orders.web` on port 8000 and return success from `/ready` only when the app can serve traffic. Change these to match your service. Run as the same deployment user each time, with Docker Compose v2 and `flock` available.

```bash
export IMAGE="ghcr.io/acme/orders@sha256:${DIGEST_HEX:?}"
./deploy.sh
```

The script runs [one-off migration containers](https://docs.docker.com/reference/cli/docker/compose/run/) and [waits for web health](https://docs.docker.com/reference/cli/docker/compose/up/) between phases. If you have workers, add them to the same update with their own health checks and wait for old jobs to drain. A failing health check stops post-deploy work. Check `docker compose ps` before deciding whether to roll back the app.
