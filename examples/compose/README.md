# Docker Compose on one Linux host

[deploy.sh](deploy.sh) runs [one-off migration containers](https://docs.docker.com/reference/cli/docker/compose/run/) on either side of a [web health check](https://docs.docker.com/reference/cli/docker/compose/up/). Replacing the single web container can briefly interrupt traffic.

- Copy [compose.yml](compose.yml) and the script to a stable directory. Use Docker Compose v2 and the same Linux user with `flock` for every release.
- Provision private `app.env` and `migration.env` files there. Both supply `DATABASE_URL` for the same external database. Give schema privileges only to the migration role.
- The image must accept command overrides, serve `python -m orders.web` on port 8000 and return HTTP 200 from `/ready` only when ready. The host reverse proxy connects on loopback.

```bash
export IMAGE="ghcr.io/acme/orders@sha256:${DIGEST_HEX:?}"
./deploy.sh
```

If health checks fail, inspect `docker compose ps` and `docker compose logs web`. For apps with workers, add them to the same update and verify their readiness before post-deploy.
