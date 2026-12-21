"""Best-effort observers, separate from migration execution and transaction control."""

import logging
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class StepEvent:
    """An immutable event for one `post_deploy()` step, identified by its `revision` ID.

    - `on_step_start` runs before the function with `elapsed_seconds` set to zero.
    - `on_step_complete` runs after commit. The elapsed time includes the commit.
    - `on_step_error` receives the original exception in `error`. If the connection
      failed during commit, check status before retrying.
    """

    revision: str
    elapsed_seconds: float = 0.0
    error: Exception | None = None


Observer = Callable[[StepEvent], None]


@dataclass(frozen=True, slots=True)
class Hooks:
    start: Observer | None
    complete: Observer | None
    error: Observer | None


def notify(observer: Observer | None, event: StepEvent) -> None:
    if observer is None:
        return
    try:
        observer(event)
    except Exception:
        logging.getLogger(__name__).exception("Observer failed at revision %s", event.revision)
