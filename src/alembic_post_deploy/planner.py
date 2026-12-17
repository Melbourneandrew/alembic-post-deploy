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


def _history(scripts: ScriptDirectory, heads: tuple[str, ...]) -> tuple[Script, ...]:
    if not heads:
        return ()
    # Alembic emits descendants first and resolves both merges and depends_on.
    return tuple(scripts.iterate_revisions(tuple(sorted(heads)), "base"))


def plan(
    scripts: ScriptDirectory,
    heads: tuple[str, ...],
    completed: frozenset[str],
    through: str | None = None,
) -> tuple[Script, ...]:
    """Return pending steps in dependency order, optionally bounded by a release."""
    try:
        history = _history(scripts, heads)
        applied = {script.revision for script in history}
        # Database values are exact identifiers, never Alembic aliases or prefixes.
        if unknown := set(heads) - applied:
            raise CommandError(f"Unknown database revisions: {sorted(unknown)}")
        if stale := completed - applied:
            raise CommandError(f"Completed revisions are no longer applied: {sorted(stale)}")
        if through is not None:
            targets = tuple(s.revision for s in scripts.get_revisions(through))
            if not targets or not applied.issuperset(targets):
                raise CommandError(f"Post-deploy target {through!r} is not applied")
            history = _history(scripts, targets)
    except RevisionError as exc:
        raise CommandError(str(exc)) from exc
    except KeyError as exc:
        # Alembic can raise KeyError while constructing a graph with missing parents.
        raise CommandError(f"Missing revision in migration history: {exc}") from exc

    pending: list[Script] = []
    for script in reversed(history):
        if script.revision in completed:
            continue
        step = getattr(script.module, POST_DEPLOY.function_name, None)
        if step is None:
            continue
        if not callable(step):
            raise CommandError(f"{script.revision}.{POST_DEPLOY.function_name} must be callable")
        pending.append(script)
    return tuple(pending)
