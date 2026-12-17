# alembic-post-deploy

[![PyPI version](https://img.shields.io/pypi/v/alembic-post-deploy?label=PyPI&logo=pypi&logoColor=white)](https://pypi.org/project/alembic-post-deploy/)
[![License](https://img.shields.io/github/license/Melbourneandrew/alembic-post-deploy)](https://github.com/Melbourneandrew/alembic-post-deploy/blob/main/LICENSE)

Run part of an Alembic migration after your deployment finishes. Build an optional index without delaying the rollout, or drop an obsolete column once old workers have exited and the rollback window has closed. Inspired by [GitLab’s post-deployment migrations](https://docs.gitlab.com/development/database/post_deployment_migrations/).

## Install

```sh
uv add alembic-post-deploy
```

The package installs `alembic-pd`, which runs Alembic’s built-in commands and adds post-deploy commands.

For a new project, run `uv run alembic-pd init_post_deploy migrations` and set your database URL in `alembic.ini`.

Already using Alembic? Add `**configure()` to the online `context.configure()` call in `env.py`.

```python
from alembic import context
from alembic_post_deploy import configure

context.configure(
    connection=connection,
    target_metadata=target_metadata,
    **configure(),
)
```

If you already pass `include_name`, `on_version_apply` or `transaction_per_migration`, follow the [custom setup instructions](https://melbourneandrew.github.io/alembic-post-deploy/setup/#custom-alembic-options) to avoid duplicate arguments.

Run `uv run alembic-pd init_ledger` once on each existing database. Already track completed work? [Import those revisions](https://melbourneandrew.github.io/alembic-post-deploy/setup/#bring-over-completed-steps) before your first run.

## Write one revision

For example, add a column before deploying, then build its index after rollout.

```python
import sqlalchemy as sa
from alembic import op


def upgrade() -> None:
    op.add_column("users", sa.Column("last_seen_at", sa.DateTime()))


def post_deploy() -> None:
    op.create_index("ix_users_last_seen_at", "users", ["last_seen_at"])


def downgrade() -> None:
    op.drop_column("users", "last_seen_at")
```

Choose the appropriate online index strategy for your database. Deferring an operation does not prevent it from taking locks.

## Deploy

```sh
uv run alembic upgrade heads
# Roll out your application and wait for it to be ready.
uv run alembic-pd post_deploy_status
uv run alembic-pd post_deploy
```

Alembic tracks applied revisions. A separate table tracks completed post-deploy functions. The runner walks applied revisions in dependency order and stops at the first failure. Fix the cause and run the same command again. Make work that commits independently safe to repeat.

Serialize schema changes with post-deploy runs. If releases overlap, limit the run to the deployed revision with `uv run alembic-pd -x through=abc123 post_deploy`.

Downgrading clears that revision’s completion record. Write `downgrade()` to handle both cases, whether the deferred step ran or is still pending.
