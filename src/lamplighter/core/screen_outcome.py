"""The outcome of one result from the screen's answers for its windows. Pure."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.ports import Failure, WindowScore

type Outcome = Literal["hit", "clear", "unclear", "unscreened"]


@dataclass(frozen=True, slots=True)
class ResultOutcome:
    """What the screen made of one result.

    `score_ppm` is the highest score that decides the outcome, or None when
    no window was scored. `failed` counts the windows that got a Failure,
    and `first_failure` is the first of them, or None.
    """

    outcome: Outcome
    score_ppm: int | None
    failed: int
    first_failure: Failure | None


def result_outcome(
    answers: Sequence[WindowScore | Failure], threshold_ppm: int
) -> ResultOutcome:
    """Give a result's outcome from the answers for its windows.

    The first case that holds, in this order: a full score at or above the
    threshold is a `hit`, even beside a failed window, since the text that
    made it one was read; any failed window leaves it `unscreened`; a score
    that is only an upper bound and is at or above the threshold cannot
    say, so it is `unclear`; otherwise it is `clear`.
    """
    scores = [answer for answer in answers if isinstance(answer, WindowScore)]
    failures = [answer for answer in answers if isinstance(answer, Failure)]
    first_failure = failures[0] if failures else None
    full = [s.score_ppm for s in scores if not s.bound_only]
    bounds = [s.score_ppm for s in scores if s.bound_only]
    highest = max((s.score_ppm for s in scores), default=None)
    hits = [score for score in full if score >= threshold_ppm]
    if hits:
        return ResultOutcome("hit", max(hits), len(failures), first_failure)
    if failures:
        return ResultOutcome("unscreened", highest, len(failures), first_failure)
    if any(bound >= threshold_ppm for bound in bounds):
        return ResultOutcome("unclear", highest, 0, None)
    return ResultOutcome("clear", highest, 0, None)
