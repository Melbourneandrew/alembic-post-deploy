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

Create a `notes` table before rollout. If the app can run without the title index, build it afterward. Keep the generated revision identifiers and use these functions in the same file.

```python
import sqlalchemy as sa
from alembic import op


def upgrade() -> None:
    op.create_table(
        "notes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("title", sa.String(160)),
    )


def post_deploy() -> None:
    op.create_index("ix_notes_title", "notes", ["title"])


def downgrade() -> None:
    op.drop_table("notes")
```

Dropping the table removes its index if it exists. This downgrade also deletes all notes, so use a disposable database for the example.

## Deploy

See [deployment examples](https://github.com/Melbourneandrew/alembic-post-deploy/tree/main/examples) for GitHub Actions with AWS CDK, Terraform or Pulumi, plus Kubernetes, Cloud Run and Docker Compose.

```sh
uv run alembic upgrade heads
```

Deploy the app and wait for old workers to exit. Check what’s pending, then run the post-deploy steps.

```sh
uv run alembic-pd post_deploy_status
uv run alembic-pd post_deploy
```

Alembic tracks schema revisions. A separate table records completed steps so reruns skip them. If a step fails, [check for partial changes](https://melbourneandrew.github.io/alembic-post-deploy/recovery/) before retrying.

Run schema changes and post-deploy steps separately. If releases can overlap, [limit each run to its release](https://melbourneandrew.github.io/alembic-post-deploy/deployment/#overlapping-releases).
