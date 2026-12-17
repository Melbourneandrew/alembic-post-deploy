"""Public Alembic environment hooks."""

from collections.abc import Collection, Mapping, Sequence
from contextvars import ContextVar
from typing import Any, Protocol, TypedDict

from alembic.runtime.environment import (
    IncludeNameFn,
    NameFilterParentNames,
    NameFilterType,
    OnVersionApplyFn,
)
from alembic.runtime.migration import MigrationContext, MigrationInfo

from . import ledger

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
    post_deploy_enabled: bool
    include_name: IncludeNameFn
    on_version_apply: OnVersionApplyFn
    transaction_per_migration: bool


def configure(
    *,
    include_name: IncludeNameFn | None = None,
    on_version_apply: VersionCallback | Sequence[VersionCallback] = (),
    transaction_per_migration: bool = False,
) -> EnvironmentOptions:
    """Pass these options to context.configure() in your online environment."""
    callbacks = (on_version_apply,) if callable(on_version_apply) else tuple(on_version_apply)

    def include(name: str | None, type_: NameFilterType, parents: NameFilterParentNames) -> bool:
        if type_ == "table" and name == ledger.TABLE_NAME:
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
                ledger.invalidate(ctx.connection, ctx.version_table_schema, step.up_revision_ids)
            elif not step.down_revision_ids and set(heads) == set(step.up_revision_ids):
                # The first root of an empty database. Adding an independent root
                # later must never silently replace missing completion history.
                ledger.initialize(ctx.connection, ctx.version_table_schema)
        for callback in callbacks:
            callback(ctx=ctx, step=step, heads=heads, run_args=run_args)

    return EnvironmentOptions(
        post_deploy_enabled=True,
        include_name=include,
        on_version_apply=applied,
        transaction_per_migration=transaction_per_migration or deferred_command.get(),
    )
