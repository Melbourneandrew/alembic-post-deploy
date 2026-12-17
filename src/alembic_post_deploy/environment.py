"""Public Alembic environment hooks."""

from collections.abc import Collection, Mapping, Sequence
from contextvars import ContextVar
from typing import Any, Protocol, TypedDict

from alembic import context
from alembic.runtime.environment import (
    IncludeNameFn,
    NameFilterParentNames,
    NameFilterType,
    OnVersionApplyFn,
)
from alembic.runtime.migration import MigrationContext, MigrationInfo
from alembic.util import CommandError

from . import ledger
from .lifecycle import Hooks, Observer

# A deferred command controls its own transactions, unlike a normal upgrade.
deferred_command: ContextVar[bool] = ContextVar("deferred", default=False)


class VersionCallback(Protocol):
    def __call__(
        self,
        *,
        ctx: MigrationContext,
        step: MigrationInfo,
        heads: Collection[str],
        run_args: Mapping[str, Any],
    ) -> None: ...


class EnvironmentOptions(TypedDict):
    post_deploy_table: str
    post_deploy_hooks: Hooks
    include_name: IncludeNameFn
    on_version_apply: OnVersionApplyFn
    transaction_per_migration: bool


def configure(
    *,
    table_name: str = ledger.TABLE_NAME,
    on_step_start: Observer | None = None,
    on_step_complete: Observer | None = None,
    on_step_error: Observer | None = None,
    include_name: IncludeNameFn | None = None,
    on_version_apply: VersionCallback | Sequence[VersionCallback] | None = None,
    transaction_per_migration: bool = False,
) -> EnvironmentOptions:
    """Pass these options to context.configure() in your online environment."""
    if not table_name.strip() or "." in table_name or "\x00" in table_name:
        raise CommandError("Use an unqualified ledger table name")
    callbacks = (on_version_apply,) if callable(on_version_apply) else tuple(on_version_apply or ())

    def include(name: str | None, type_: NameFilterType, parents: NameFilterParentNames) -> bool:
        if type_ == "table" and name == table_name:
            return False
        return include_name is None or include_name(name, type_, parents)

    def applied(
        ctx: MigrationContext,
        step: MigrationInfo,
        heads: Collection[str],
        run_args: Mapping[str, Any],
    ) -> None:
        if not ctx.as_sql and not step.is_stamp and ctx.connection is not None:
            if not step.is_upgrade:
                ledger.invalidate(
                    ctx.connection,
                    ctx.version_table_schema,
                    step.up_revision_ids,
                    table_name=table_name,
                )
            elif not step.down_revision_ids and set(heads) == set(step.up_revision_ids):
                # The first root of an empty database. Adding an independent root
                # later must never silently replace missing completion history.
                ledger.initialize(ctx.connection, ctx.version_table_schema, table_name=table_name)
        for callback in callbacks:
            callback(ctx=ctx, step=step, heads=heads, run_args=run_args)

    return EnvironmentOptions(
        post_deploy_table=table_name,
        post_deploy_hooks=Hooks(on_step_start, on_step_complete, on_step_error),
        include_name=include,
        on_version_apply=applied,
        transaction_per_migration=transaction_per_migration or deferred_command.get(),
    )


def configure_context(
    *,
    table_name: str = ledger.TABLE_NAME,
    on_step_start: Observer | None = None,
    on_step_complete: Observer | None = None,
    on_step_error: Observer | None = None,
    **options: Any,
) -> None:
    """Replace context.configure in an existing env.py, retaining Alembic options."""
    if table_name == options.get("version_table", "alembic_version"):
        raise CommandError("The completion table must differ from Alembic's version table")
    hooks = configure(
        table_name=table_name,
        on_step_start=on_step_start,
        on_step_complete=on_step_complete,
        on_step_error=on_step_error,
        include_name=options.pop("include_name", None),
        on_version_apply=options.pop("on_version_apply", None),
        transaction_per_migration=options.pop("transaction_per_migration", False),
    )
    context.configure(**options, **hooks)
