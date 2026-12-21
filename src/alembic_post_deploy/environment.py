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
    """Return an `EnvironmentOptions` dictionary for the online `context.configure()` call.

    Unpack it with `**configure()`. It supplies `include_name`, `on_version_apply` and
    `transaction_per_migration` along with the completion table and observer settings.

    - `table_name` names the completion table in the Alembic version table's schema.
      Use an unqualified name distinct from the version table.
    - `include_name` takes an Alembic filter (`IncludeNameFn`). It receives
      `name`, `type_` and `parent_names` and returns a boolean. Autogeneration
      excludes the completion table before calling your filter.
    - `on_version_apply` accepts one `VersionCallback` or a sequence. Each receives
      `ctx`, `step`, `heads` and `run_args` as keyword arguments after the extension's
      migration hook runs. Return `None`.
    - `transaction_per_migration` controls ordinary migrations. Post-deploy commands
      always request a transaction per step.
    - `on_step_start`, `on_step_complete` and `on_step_error` each take a synchronous
      `Observer` that receives a `StepEvent` and returns `None`.
    """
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
    """Replace the online `context.configure()` call and keep its existing arguments.

    Use this wrapper if you already pass `include_name`, `on_version_apply` or
    `transaction_per_migration`. It combines those options with the extension's hooks
    and forwards the remaining Alembic options. Omit `**configure()`. The same
    `table_name` and step callbacks work with either function.
    """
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
