"""Carries out a screening move: the screen reads each new tainting result."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import SCREEN_RESULT
from lamplighter.core.interruptible import CutShort, Finished, NotStarted, interruptible
from lamplighter.core.limits import time_left_ms
from lamplighter.core.next_move import ScreenResults
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import elapsed_ms, in_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.core.screen_outcome import ResultOutcome, result_outcome
from lamplighter.core.screen_pending import UnscreenedResult
from lamplighter.core.screen_settings import ScreenSettings
from lamplighter.core.screen_text import screen_prompt, screened_text, windows
from lamplighter.ports import (
    Failure,
    JsonObject,
    NewEvent,
    Screen,
    WindowScore,
    utc_text,
)

# The longest reason a screen result keeps.
MOST_REASON_CHARS = 300
NO_SCREEN = "no_screen"
# What the loop's backstop says when the screen did not keep its deadline.
OUT_OF_TIME = "deadline"


@dataclass(frozen=True, slots=True)
class _Planned:
    """One result with the prompts of its windows."""

    result: UnscreenedResult
    prompts: tuple[str, ...]


async def screen_results(
    session_id: str, view: RunView, move: ScreenResults, spec: RunSpec, deps: Deps
) -> Failure | None:
    """Score every window of the move's results, and save one batch with each outcome.

    Results go to the screen fewest windows first, so a small result never
    waits behind a large one. The call's deadline is the smaller of the
    screen's `max_ms` and the run's time left. It races a stop as a model
    call does: a stop that wins saves nothing, and the next move ends the
    run. A failed screen never ends the run: its results are saved as not
    screened and the run goes on. Screening changes nothing outside the
    log, so after a kill before the save the next pass screens again.
    """
    screen = spec.screen
    if screen is None:
        raise ValueError("a screening move is picked only with the screen on")
    start = deps.clock.monotonic()
    if deps.screen is None:
        outcomes = [_not_screened(NO_SCREEN) for _ in move.results]
        counts = [0 for _ in move.results]
    else:
        planned = _planned(move.results)
        answers = await _answers(
            session_id, view, planned, (deps.screen, screen), spec, deps
        )
        if answers is None:
            return None
        by_seq = _outcomes(planned, answers, screen.threshold_ppm)
        outcomes = [by_seq[result.seq] for result in move.results]
        windows_of = {plan.result.seq: len(plan.prompts) for plan in planned}
        counts = [windows_of[result.seq] for result in move.results]
    duration_ms = elapsed_ms(start, deps.clock.monotonic())
    batch = _batch(view, move.results, outcomes, counts, screen, deps, duration_ms)
    saved = await deps.log.append(session_id, batch, view.last_seq)
    return saved if isinstance(saved, Failure) else None


def _planned(results: Sequence[UnscreenedResult]) -> list[_Planned]:
    planned = [
        _Planned(result, tuple(map(screen_prompt, windows(_screened(result)))))
        for result in results
    ]
    return sorted(planned, key=lambda plan: (len(plan.prompts), plan.result.seq))


def _screened(result: UnscreenedResult) -> str:
    return screened_text(result.text, result.outside)


async def _answers(
    session_id: str,
    view: RunView,
    planned: Sequence[_Planned],
    screening: tuple[Screen, ScreenSettings],
    spec: RunSpec,
    deps: Deps,
) -> tuple[WindowScore | Failure, ...] | Failure | None:
    # None when a stop kept the call from starting or cut it short.
    screen, settings = screening
    prompts = tuple(prompt for plan in planned for prompt in plan.prompts)
    deadline_ms = min(settings.max_ms, time_left_ms(view, spec))
    raced = await interruptible(
        screen.score(prompts, deadline_ms),
        deps.running.signal_for(session_id),
        deps.clock,
        # The adapter keeps the deadline itself. This is the backstop behind
        # it, so no rule of the loop rests on an adapter behaving well.
        allowance_s=(deadline_ms + spec.cancel_bound_ms) / 1000,
        bound_s=spec.cancel_bound_ms / 1000,
    )
    match raced:
        case NotStarted() | CutShort(reason="stop"):
            return None
        case CutShort():
            return _out_of_time()
        case Finished():
            return raced.value


def _outcomes(
    planned: Sequence[_Planned],
    answers: tuple[WindowScore | Failure, ...] | Failure,
    threshold_ppm: int,
) -> dict[int, ResultOutcome]:
    # Each result's outcome from its own windows' answers, by its seq.
    if isinstance(answers, Failure):
        return {
            plan.result.seq: _failed_call(answers, len(plan.prompts))
            for plan in planned
        }
    if len(answers) != sum(len(plan.prompts) for plan in planned):
        raise ValueError("the screen gives one answer per prompt")
    found: dict[int, ResultOutcome] = {}
    start = 0
    for plan in planned:
        own = answers[start : start + len(plan.prompts)]
        found[plan.result.seq] = result_outcome(own, threshold_ppm)
        start += len(plan.prompts)
    return found


def _failed_call(failure: Failure, windows: int) -> ResultOutcome:
    # The call's failure is every window's.
    return ResultOutcome("unscreened", None, windows, failure)


def _not_screened(reason: str) -> ResultOutcome:
    failure = Failure(
        kind="unavailable",
        effect="none",
        message="No screen was given to the run.",
        source="run_turn",
        detail={"reason": reason},
    )
    return ResultOutcome("unscreened", None, 0, failure)


def _out_of_time() -> Failure:
    return Failure(
        kind="timeout",
        effect="none",
        message="The screen did not answer by its deadline.",
        source="run_turn",
        detail={"reason": OUT_OF_TIME},
    )


def _batch(
    view: RunView,
    results: Sequence[UnscreenedResult],
    outcomes: Sequence[ResultOutcome],
    counts: Sequence[int],
    screen: ScreenSettings,
    deps: Deps,
    duration_ms: int,
) -> tuple[NewEvent, ...]:
    # One `at` for the whole batch, and its time on the first event alone,
    # so the view counts it once.
    at = utc_text(deps.clock.now())
    return tuple(
        in_run(
            view,
            at,
            SCREEN_RESULT,
            _payload(result, outcome, windows_count, screen),
            duration_ms=duration_ms if place == 0 else None,
        )
        for place, (result, outcome, windows_count) in enumerate(
            zip(results, outcomes, counts, strict=True)
        )
    )


def _payload(
    result: UnscreenedResult,
    outcome: ResultOutcome,
    windows_count: int,
    screen: ScreenSettings,
) -> JsonObject:
    return {
        "call_id": result.call_id,
        "result_seq": result.seq,
        "tool": result.tool,
        "outside": result.outside,
        "outcome": outcome.outcome,
        "score_ppm": outcome.score_ppm,
        "windows": windows_count,
        "windows_failed": outcome.failed,
        "threshold_ppm": screen.threshold_ppm,
        "adapter_sha256": screen.adapter_sha256,
        "weights_sha256": screen.weights_sha256,
        "reason": _reason(outcome),
    }


def _reason(outcome: ResultOutcome) -> str | None:
    # Only a result that was not screened says why: the first failure's kind
    # and its reason word, which the screen port promises. A hit beside a
    # failed window was read, so it has none.
    failure = outcome.first_failure
    if outcome.outcome != "unscreened" or failure is None:
        return None
    word = failure.detail.get("reason")
    text = word if isinstance(word, str) else failure.message
    return f"{failure.kind}: {text}"[:MOST_REASON_CHARS]
