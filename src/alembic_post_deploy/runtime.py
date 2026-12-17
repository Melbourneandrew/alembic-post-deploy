"""Execute planned work inside the environment's Alembic operations context."""

import inspect
from enum import StrEnum

from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util import CommandError

from . import ledger
from .locking import exclusive
from .planner import POST_DEPLOY, plan


class Action(StrEnum):
    INIT = "init"
    RUN = "run"
    STATUS = "status"
    BASELINE = "baseline"
    PREVIEW = "preview"


def run(
    context: MigrationContext,
    scripts: ScriptDirectory,
    action: Action,
    through: str | None,
) -> tuple[str, ...]:
    connection = context.connection
    if context.as_sql or connection is None:
        raise CommandError("Post-deploy requires an online connection")
    if action in (Action.BASELINE, Action.PREVIEW) and not through:
        raise CommandError("Baseline requires an explicit target revision")
    schema = context.version_table_schema
    # Alembic reads heads before invoking the callback. Discard that snapshot,
    # then read again under the session lock. Only manage our own transactions.
    if getattr(context, "_in_external_transaction", True):
        raise CommandError("Provide an idle connection without an external transaction")
    connection.rollback()
    with exclusive(connection, schema):
        if action == Action.INIT:
            ledger.initialize(connection, schema)
            connection.commit()
            return ()
        heads = context.get_current_heads()
        completed = ledger.recorded(connection, schema) if heads else frozenset[str]()
        steps = plan(scripts, heads, completed, through)
        connection.rollback()
        if action in (Action.RUN, Action.BASELINE):
            for script in steps:
                try:
                    # Same per-revision boundary Alembic uses for upgrade steps.
                    with context.begin_transaction(_per_migration=True):
                        if action == Action.RUN:
                            fn = getattr(script.module, POST_DEPLOY.function_name)
                            if inspect.iscoroutinefunction(fn):
                                raise CommandError("post_deploy must be synchronous")
                            fn()
                        ledger.record(
                            connection, schema, script.revision, baseline=action == Action.BASELINE
                        )
                except Exception as exc:
                    raise CommandError(f"Post-deploy failed at {script.revision}: {exc}") from exc
        return tuple(step.revision for step in steps)
