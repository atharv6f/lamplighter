"""Where a job's check began to fail, from the verdicts of its runs in order.

The page asks where the check began to fail now, so an older stretch of
failures that a pass ended does not count. A run whose check said nothing
either way is left out by the caller, so it neither starts nor ends one.
"""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RunChecked:
    """One run of a job: its id, its config, and whether its check passed."""

    run_id: str
    config_id: str | None
    passed: bool


@dataclass(frozen=True, slots=True)
class BeganFailing:
    """The first run of the newest stretch of failures, and the pass just before it.

    `passed` is None when the job failed from its first run with a verdict.
    """

    failed: RunChecked
    passed: RunChecked | None


def began_failing(runs: Sequence[RunChecked]) -> BeganFailing | None:
    """Give where the newest stretch of failures began, or None when no run failed.

    `runs` are in the order they started.
    """
    last_fail = next(
        (index for index in reversed(range(len(runs))) if not runs[index].passed),
        None,
    )
    if last_fail is None:
        return None
    start = last_fail
    while start > 0 and not runs[start - 1].passed:
        start -= 1
    return BeganFailing(runs[start], runs[start - 1] if start > 0 else None)
