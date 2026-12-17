"""Best-effort observers, separate from migration execution and transaction control."""

import logging
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class StepEvent:
    """A running or finished post_deploy function. Durations include the commit."""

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
