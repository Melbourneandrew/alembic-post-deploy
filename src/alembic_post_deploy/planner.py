"""Resolve pending functions in the applied Alembic graph without database access."""

from dataclasses import dataclass
from typing import Final

from alembic.script import Script, ScriptDirectory
from alembic.script.revision import RevisionError
from alembic.util import CommandError


@dataclass(frozen=True, slots=True)
class _Phase:
    function_name: str
    table_name: str


POST_DEPLOY: Final = _Phase("post_deploy", "alembic_post_deploy")


def history(scripts: ScriptDirectory, heads: tuple[str, ...]) -> tuple[Script, ...]:
    """Return applied revisions in Alembic dependency order, parents first.

    Independent siblings can trade places across Python hash seeds because
    Alembic normalizes depends_on through sets. Only dependency order is promised.
    """
    if not heads:
        return ()
    if any(not head or "@" in head or head.startswith("-") for head in heads):
        raise CommandError(f"Invalid database revisions: {heads}")
    try:
        revisions = tuple(scripts.iterate_revisions(tuple(sorted(heads)), "base"))
        # A database stamp must be an exact ID, not an alias or abbreviated target.
        if unknown := set(heads) - {s.revision for s in revisions}:
            raise CommandError(f"Unknown database revisions: {sorted(unknown)}")
        return revisions[::-1]
    except RevisionError as exc:
        raise CommandError(str(exc)) from exc
    except KeyError as exc:
        # Alembic may fail while constructing a graph with missing parents.
        raise CommandError(f"Missing revision in migration history: {exc}") from exc


def plan(
    scripts: ScriptDirectory,
    heads: tuple[str, ...],
    completed: frozenset[str],
    through: str | None = None,
) -> tuple[Script, ...]:
    """Return pending steps in dependency order, optionally bounded by a release."""
    revisions = history(scripts, heads)
    applied = {script.revision for script in revisions}
    if stale := completed - applied:
        raise CommandError(f"Completed revisions are no longer applied: {sorted(stale)}")
    if through is not None:
        if not through or through.endswith("@"):
            raise CommandError(f"Invalid post-deploy target {through!r}")
        resolved = scripts.get_revisions(through)
        # A relative target past the root can resolve to Alembic's base sentinel.
        if any(getattr(script, "revision", None) is None for script in resolved):
            raise CommandError(f"Invalid post-deploy target {through!r}")
        targets = tuple(s.revision for s in resolved)
        if not targets or not applied.issuperset(targets):
            raise CommandError(f"Post-deploy target {through!r} is not applied")
        revisions = history(scripts, targets)

    pending: list[Script] = []
    for script in revisions:
        if script.revision in completed:
            continue
        step = getattr(script.module, POST_DEPLOY.function_name, None)
        if step is None:
            continue
        if not callable(step):
            raise CommandError(f"{script.revision}.{POST_DEPLOY.function_name} must be callable")
        pending.append(script)
    return tuple(pending)
