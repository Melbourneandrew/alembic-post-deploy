"""Run deferred steps using a project's existing Alembic environment."""

from pathlib import Path

from alembic import command as alembic
from alembic.config import Config
from alembic.runtime.environment import EnvironmentContext
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util import CommandError

from .environment import deferred_command
from .runtime import Action, run


def _execute(config: Config, action: Action, through: str | None) -> tuple[str, ...]:
    scripts = ScriptDirectory.from_config(config)
    result: tuple[str, ...] | None = None

    def invoke(heads: tuple[str, ...], context: MigrationContext) -> tuple[()]:
        nonlocal result
        if result is not None:
            raise CommandError("Only single-database Alembic environments are supported.")
        if not context.opts.get("post_deploy_enabled"):
            raise CommandError("Pass **configure() to the online context.configure() in env.py.")
        result = run(context, scripts, action, through)
        # No schema migration steps, so Alembic leaves its version table unchanged.
        return ()

    token = deferred_command.set(True)
    try:
        with EnvironmentContext(config, scripts, fn=invoke, dont_mutate=True):
            scripts.run_env()
    finally:
        deferred_command.reset(token)
    if result is None:
        raise CommandError("The project env.py did not call context.run_migrations().")
    return result


def init_ledger(config: Config) -> None:
    """Create an empty ledger when adopting on an existing database."""
    _execute(config, Action.INIT, None)


def post_deploy(config: Config, through: str | None = None) -> tuple[str, ...]:
    """Run pending steps and return successfully executed revision IDs."""
    return _execute(config, Action.RUN, through)


def post_deploy_status(config: Config, through: str | None = None) -> tuple[str, ...]:
    """Return pending revision IDs in execution order."""
    return _execute(config, Action.STATUS, through)


def post_deploy_baseline(config: Config, through: str, *, apply: bool = False) -> tuple[str, ...]:
    """Preview or acknowledge historical steps through an applied revision."""
    if not through:
        raise CommandError("A baseline requires an explicit revision (-x through=REVISION).")
    return _execute(config, Action.BASELINE if apply else Action.PREVIEW, through)


def init_post_deploy(
    config: Config, directory: str, template: str = "generic", package: bool = False
) -> None:
    """Initialize a migration environment with post-deploy hooks and revision template."""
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
