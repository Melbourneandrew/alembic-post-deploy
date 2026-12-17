"""Execute deferred work in an online Alembic environment."""

import inspect
from enum import StrEnum
from time import monotonic

from alembic.migration import MigrationContext
from alembic.script import Script, ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import Connection

from . import ledger
from .lifecycle import Hooks, StepEvent, notify
from .locking import exclusive
from .planner import POST_DEPLOY, plan


class Action(StrEnum):
    INIT = "init"
    RUN = "run"
    STATUS = "status"
    BASELINE = "baseline"
    PREVIEW = "preview"
    IMPORT = "import"
    PREVIEW_IMPORT = "preview_import"


def run(
    context: MigrationContext,
    scripts: ScriptDirectory,
    action: Action,
    through: str | None,
    source: ledger.Source | None = None,
) -> tuple[str, ...]:
    connection = context.connection
    if context.as_sql or connection is None:
        raise CommandError("Post-deploy requires an online connection")
    if action in (Action.BASELINE, Action.PREVIEW) and not through:
        raise CommandError("Baseline requires an explicit target revision")
    if connection.in_transaction():
        raise CommandError("Provide an idle connection without an external transaction")
    # Engine-wide isolation defaults are absent from connection options.
    isolation = connection.get_execution_options().get(
        "isolation_level", getattr(connection.dialect, "_on_connect_isolation_level", None)
    )
    if str(isolation).upper() == "AUTOCOMMIT":
        raise CommandError("Use transactional connections and explicit autocommit_block()")
    schema = context.version_table_schema
    name: str = context.opts["post_deploy_table"]
    if name == context.version_table:
        raise CommandError("The completion table must differ from Alembic's version table")
    try:
        with exclusive(connection, schema):
            session = connection.connection
            if action == Action.INIT:
                ledger.initialize(connection, schema, table_name=name)
                connection.commit()
                return ()
            heads = context.get_current_heads()
            completed = ledger.recorded(
                connection, schema, allow_missing=not heads, table_name=name
            )
            steps = plan(scripts, heads, completed, through)
            if source is not None:
                if source.table == name and source.schema in (None, schema):
                    raise CommandError("Use a different source and destination table")
                ids = ledger.read_source(connection, source) - completed
                selected = tuple(step.revision for step in steps if step.revision in ids)
                if missing := ids.difference(selected):
                    raise CommandError(
                        f"Unknown, unapplied or non-deferred revisions: {sorted(missing)}"
                    )
                if action == Action.IMPORT:
                    ledger.import_completed(connection, schema, name, selected)
                    connection.commit()
                return selected
            connection.rollback()
            if action == Action.BASELINE:
                with connection.begin():
                    for step in steps:
                        ledger.record(
                            connection, schema, step.revision, baseline=True, table_name=name
                        )
            elif action == Action.RUN:
                for step in steps:
                    _execute_step(
                        context, connection, step, name, context.opts["post_deploy_hooks"], session
                    )
            return tuple(step.revision for step in steps)
    finally:
        if not connection.closed:
            connection.rollback()


def _execute_step(
    ctx: MigrationContext,
    connection: Connection,
    script: Script,
    name: str,
    hooks: Hooks,
    session: object,
) -> None:
    revision = script.revision
    _require_idle(connection, session)
    notify(hooks.start, StepEvent(revision))
    _require_idle(connection, session)
    started = monotonic()
    committing = False
    try:
        with ctx.begin_transaction(_per_migration=True):
            fn = getattr(script.module, POST_DEPLOY.function_name)
            result = fn()
            if inspect.iscoroutine(result):
                result.close()
            if result is not None:
                raise CommandError("post_deploy must be synchronous and return None")
            if connection.closed or connection.invalidated or connection.connection is not session:
                raise CommandError("Lost the post-deploy session")
            # autocommit_block replaces the managed transaction. A manual
            # commit/rollback can silently orphan the subsequent ledger insert.
            transaction = connection.get_transaction()
            if (
                not transaction
                or transaction is not getattr(ctx, "_transaction", None)
                or connection.in_nested_transaction()
            ):
                raise CommandError("Step ended or replaced the managed transaction")
            ledger.record(
                connection, ctx.version_table_schema, revision, baseline=False, table_name=name
            )
            committing = True
    except BaseException as exc:
        if committing and not connection.closed:
            connection.invalidate()
        if not isinstance(exc, Exception):
            raise
        notify(hooks.error, StepEvent(revision, monotonic() - started, exc))
        raise CommandError(f"Post-deploy failed at {revision}: {exc}") from exc
    notify(hooks.complete, StepEvent(revision, monotonic() - started))
    _require_idle(connection, session)


def _require_idle(connection: Connection, session: object) -> None:
    if connection.closed or connection.invalidated or connection.connection is not session:
        raise CommandError("Lost the post-deploy session")
    if connection.in_transaction():
        raise CommandError("Observer left an active transaction on the migration connection")
