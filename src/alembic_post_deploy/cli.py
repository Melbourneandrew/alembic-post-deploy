"""Extend the installed Alembic CLI."""

from alembic.config import CommandLine, Config
from alembic.util import CommandError

from . import command


def _options(config: Config) -> dict[str, str]:
    options: dict[str, str] = {}
    arguments: list[str] = getattr(config.cmd_opts, "x", None) or []
    for argument in arguments:
        key, _, value = argument.partition("=")
        if key in {"through", "apply"}:
            if key in options or not value.strip():
                raise CommandError(f"Supply one nonempty -x {key}=VALUE.")
            options[key] = value
    return options


def _report(config: Config, label: str, revisions: tuple[str, ...]) -> None:
    config.print_stdout(f"{label}: {', '.join(revisions) or 'none'}")


def post_deploy(config: Config) -> None:
    """Run pending steps, optionally limited by -x through=REVISION."""
    _report(config, "Executed", command.post_deploy(config, _options(config).get("through")))


def post_deploy_status(config: Config) -> None:
    """Show pending post-deploy steps."""
    _report(config, "Pending", command.post_deploy_status(config, _options(config).get("through")))


def post_deploy_baseline(config: Config) -> None:
    """Preview -x through=REVISION or acknowledge with -x apply=true."""
    options = _options(config)
    if options.get("apply", "false") not in {"true", "false"}:
        raise CommandError("Use -x apply=true or -x apply=false.")
    apply = options.get("apply") == "true"
    revisions = command.post_deploy_baseline(config, options.get("through", ""), apply=apply)
    _report(config, "Baselined" if apply else "Would baseline", revisions)


def main() -> None:
    """Run all built-in Alembic commands and the additional deferred commands."""
    cli = CommandLine(prog="alembic-pd")
    cli.register_command(command.init_post_deploy)
    cli.register_command(command.init_ledger)
    cli.register_command(post_deploy)
    cli.register_command(post_deploy_status)
    cli.register_command(post_deploy_baseline)
    cli.main()
