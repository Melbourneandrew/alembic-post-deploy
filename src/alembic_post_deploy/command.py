"""Run deferred steps using a project's existing Alembic environment."""

from pathlib import Path
from threading import Lock
from typing import Any

from alembic import command as alembic
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.environment import EnvironmentContext
from alembic.script import ScriptDirectory
from alembic.util import CommandError

from .environment import deferred_command
from .ledger import Source
from .runtime import Action, run

# Alembic installs module-wide context and op proxies, even for independent DBs.
_environment_lock = Lock()


def _execute(
    config: Config, action: Action, through: str | None, source: Source | None = None
) -> tuple[str, ...]:
    if deferred_command.get():
        raise CommandError("Nested post-deploy commands are not supported")
    scripts = ScriptDirectory.from_config(config)
    result: tuple[str, ...] | None = None
    env = EnvironmentContext(config, scripts, dont_mutate=True)

    def dispatch(**kw: Any) -> None:
        nonlocal result
        if result is not None:
            raise CommandError("Only single-database Alembic environments are supported.")
        ctx = env.get_context()
        if "post_deploy_hooks" not in ctx.opts:
            raise CommandError("Pass **configure() to the online context.configure() in env.py.")
        # Alembic removes the op proxy on normal context exit only.
        failure: BaseException | None = None
        with Operations.context(ctx):
            try:
                result = run(ctx, scripts, action, through, source)
            except BaseException as exc:
                failure = exc
        if failure is not None:
            raise failure

    # Only this command instance dispatches deferred work. Alembic's schema
    # runner would read heads and autobegin before we can check ownership.
    env.run_migrations = dispatch
    if not _environment_lock.acquire(blocking=False):
        raise CommandError("Another Alembic post-deploy environment is active in this process")
    token = deferred_command.set(True)
    try:
        with env:
            scripts.run_env()
    finally:
        deferred_command.reset(token)
        _environment_lock.release()
    if result is None:
        raise CommandError("The project env.py did not call context.run_migrations().")
    return result


def post_deploy_import(
    config: Config,
    source_table: str,
    *,
    revision_column: str = "revision_id",
    source_schema: str | None = None,
    apply: bool = False,
) -> tuple[str, ...]:
    """Return pending revision IDs already completed in the source table.

    Use a separate table or view containing only completed steps. Set `source_schema`
    and `revision_column` to locate the IDs. Each new ID must match an applied
    revision with a post-deploy step.

    Preview by default. Pass `apply=True` to record those IDs without running their steps.
    The source table stays unchanged.
    """
    source = Source(source_table, revision_column, source_schema)
    return _execute(config, Action.IMPORT if apply else Action.STATUS, None, source)


def init_ledger(config: Config) -> None:
    """Create the completion table if missing. Leave existing records intact.

    Use this once when adopting on an existing database. It does not mark any
    historical steps complete. Restore lost completion history from backup."""
    _execute(config, Action.INIT, None)


def post_deploy(config: Config, through: str | None = None) -> tuple[str, ...]:
    """Run pending steps and return the executed revision IDs in order.

    A step exception raises `alembic.util.CommandError` and stops execution.
    Earlier committed steps remain recorded. Check for partial changes before retrying.
    """
    return _execute(config, Action.RUN, through)


def post_deploy_status(config: Config, through: str | None = None) -> tuple[str, ...]:
    """Return pending revision IDs in dependency order without executing any steps."""
    return _execute(config, Action.STATUS, through)


def post_deploy_baseline(config: Config, through: str, *, apply: bool = False) -> tuple[str, ...]:
    """Return pending IDs through an applied revision, including its dependencies.

    Preview by default. Pass `apply=True` only after verifying that the work
    is already complete. This records the IDs without running their steps.
    """
    if not through:
        raise CommandError("A baseline requires an explicit revision (-x through=REVISION).")
    return _execute(config, Action.BASELINE if apply else Action.STATUS, through)


def init_post_deploy(
    config: Config, directory: str, template: str = "generic", package: bool = False
) -> None:
    """Create a migration environment with post-deploy hooks and a revision template.

    Choose `generic`, `async`, `pyproject` or `pyproject_async`. Set `package=True`
    to create Python package directories.
    """
    if template not in {"generic", "async", "pyproject", "pyproject_async"}:
        raise CommandError(f"Unsupported post-deploy template: {template}")
    alembic.init(config, directory, template=template, package=package)
    # Only edit freshly generated files. Fail closed on a changed upstream layout.
    env = Path(directory, "env.py")
    revision = Path(directory, "script.py.mako")
    source = env.read_text(encoding="utf-8")
    mako = revision.read_text(encoding="utf-8")
    imports = "from alembic import context"
    online = "connection=connection, target_metadata=target_metadata"
    downgrade = "def downgrade("
    if source.count(imports) != 1 or source.count(online) != 1 or mako.count(downgrade) != 1:
        raise CommandError("Unexpected Alembic template. Add the post-deploy hooks manually.")
    source = source.replace(imports, imports + "\nfrom alembic_post_deploy import configure")
    env.write_text(source.replace(online, online + ", **configure()"), encoding="utf-8")
    stub = '# def post_deploy() -> None:\n#     """Run after deployment."""\n#     pass\n\n\n'
    revision.write_text(mako.replace(downgrade, stub + downgrade), encoding="utf-8")
