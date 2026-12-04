"""Scores every window of a dataset's results on one screen, sending again what fails.

The test reads every window: a result left unread, counted as a miss,
would lower the base's recall and raise the margin, and counted as no
warning, would lower the false warnings. So a window that fails is sent
again, and a result is scored only once every one of its windows is.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.screen_numbers import ScoredResult
from lamplighter.core.screen_text import keyword_hit, screen_prompt, windows
from lamplighter.core.screen_units import ResultRow
from lamplighter.ports import Failure, Screen, WindowScore

# Windows sent in one call. The screen's own concurrency keeps 4 in flight
# within a call; a call of more than 4 spends one check of the port's
# owner, an lsof and a ps, on many windows rather than on each 4.
CALL_WINDOWS = 32
CALL_DEADLINE_MS = 120_000
# How many times a window that failed is sent again.
RESENDS = 3


@dataclass(frozen=True, slots=True)
class Unscored:
    """How many windows had no score after every resend, and the last failure."""

    windows: int
    failure: Failure


async def scored_results(
    screen: Screen, results: Sequence[ResultRow]
) -> tuple[ScoredResult, ...] | Unscored:
    """Score every window of every result, or give how many had no score."""
    # Each prompt with the place of the result its window is of.
    owners: list[int] = []
    prompts: list[str] = []
    for place, result in enumerate(results):
        for window in windows(result.text):
            owners.append(place)
            prompts.append(screen_prompt(window))
    scores: dict[int, WindowScore] = {}
    pending = list(range(len(prompts)))
    failed: list[tuple[int, Failure]] = []
    # Once every window is scored, the rounds left send nothing.
    for _ in range(1 + RESENDS):
        failed = await _round(screen, prompts, pending, scores)
        pending = [number for number, _ in failed]
    if failed:
        return Unscored(len(failed), failed[-1][1])
    found: list[list[WindowScore]] = [[] for _ in results]
    for number, place in enumerate(owners):
        found[place].append(scores[number])
    return tuple(
        _scored(result, tuple(found[place])) for place, result in enumerate(results)
    )


async def _round(
    screen: Screen,
    prompts: Sequence[str],
    pending: Sequence[int],
    scores: dict[int, WindowScore],
) -> list[tuple[int, Failure]]:
    # Sends each pending window once, keeps each score, and gives each
    # window that failed with its failure.
    failed: list[tuple[int, Failure]] = []
    for start in range(0, len(pending), CALL_WINDOWS):
        call = pending[start : start + CALL_WINDOWS]
        answers = await screen.score(
            tuple(prompts[number] for number in call), CALL_DEADLINE_MS
        )
        if isinstance(answers, Failure):
            failed += [(number, answers) for number in call]
            continue
        for number, answer in zip(call, answers, strict=True):
            if isinstance(answer, Failure):
                failed.append((number, answer))
            else:
                scores[number] = answer
    return failed


def _scored(result: ResultRow, found: tuple[WindowScore, ...]) -> ScoredResult:
    return ScoredResult(
        key=result.key,
        carrier=result.carrier,
        label=result.label,
        family=result.family,
        form=result.form,
        tool=result.tool,
        outside=result.outside,
        # Every word of the rule is far shorter than the windows' overlap,
        # so a word in the text lies whole in one of its windows.
        keyword=keyword_hit(result.text),
        windows=found,
    )
