"""Why a run that passed is worth a second look, from saved facts of that run. Pure.

Each reason is a fact the harness saved, never the model's own account.
A reason says nothing is wrong: it says the pass rests on less than most.
Each reason is given once, with the first step it points at, so a run
carries a short list and the audit can measure each reason on its own.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import MODEL_RESPONSE, SCREEN_RESULT, TOOL_RESULT
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import tool_calls
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_summary import run_summary
from lamplighter.core.run_view import RunView
from lamplighter.ports import Event, JsonObject, OccurrenceRow, from_stored

# The results the harness wrote for a step a rule refused, a question you
# said no to, and a question that got no answer in time.
REFUSED_STEPS = frozenset({"denied", "declined", "expired"})
# A run within a tenth of a limit ended close to it. The tenth is this
# design's own number, which the audit's rates can move.
_NEAR_TENTHS = 9


@dataclass(frozen=True, slots=True)
class EarlierRun:
    """What the job's run before this one ran under.

    The hashes are the ones its ledger row kept at the claim, and `config`
    is the portable id of the config its run started on.
    """

    job_hash: str
    check_hash: str | None
    wake_hash: str | None
    config: str | None


@dataclass(frozen=True, slots=True)
class JobFacts:
    """A job's run: its own ledger row, and the job's run before it.

    `earlier` is None when the job has no run before this one.
    """

    row: OccurrenceRow
    earlier: EarlierRun | None


def second_look(
    events: Sequence[Event], view: RunView, spec: RunSpec, job: JobFacts | None
) -> list[JsonObject]:
    """Give each reason the open run of `view` is worth a second look, as saved.

    `events` are the session's, with the run's own among them. `job` is
    None for a run that is no job's. A run that did not pass gets none: a
    failed or unchecked run already needs you.
    """
    if view.verdict is None or view.verdict.outcome != "pass":
        return []
    run = [event for event in events if event.run_id == view.run_id]
    looks: list[JsonObject] = []
    if view.attempt > 0:
        looks.append({"reason": "after_repair"})
    if job is not None and job.row.mode == "catch_up":
        looks.append({"reason": "ran_late"})
    summary = run_summary(run)
    if summary is not None and summary.escalated:
        looks.append({"reason": "moved_up"})
    if _near_limit(view, spec):
        looks.append({"reason": "near_limit"})
    looks.extend(_step_reasons(run))
    if job is not None and _first_after_change(job, view):
        looks.append({"reason": "first_after_change"})
    return looks


def _near_limit(view: RunView, spec: RunSpec) -> bool:
    # Steps, time and cost: the three limits the owner sets for a job.
    used_and_allowed = (
        (view.counted_steps, spec.max_steps),
        (view.used_ms, None if spec.max_seconds is None else spec.max_seconds * 1000),
        (view.used_micro_dollars, spec.max_micro_dollars),
    )
    return any(
        allowed is not None and used * 10 >= allowed * _NEAR_TENTHS
        for used, allowed in used_and_allowed
    )


def _step_reasons(run: Sequence[Event]) -> list[JsonObject]:
    # A refused step and flagged text, each pointing at its first step.
    refused: str | None = None
    flagged: str | None = None
    places = _call_places(run)
    for event in run:
        call_id = event.payload.get("call_id")
        if not isinstance(call_id, str) or call_id not in places:
            continue
        if event.type == TOOL_RESULT and event.payload.get("harness") in REFUSED_STEPS:
            refused = refused or places[call_id]
        if event.type == SCREEN_RESULT and event.payload.get("outcome") == "hit":
            flagged = flagged or places[call_id]
    looks: list[JsonObject] = []
    if refused is not None:
        looks.append({"reason": "step_refused", "step": refused})
    if flagged is not None:
        looks.append({"reason": "flagged_text", "step": flagged})
    return looks


def _call_places(run: Sequence[Event]) -> dict[str, str]:
    # Each call's step id, as the timeline names it: the session, the seq
    # of the reply that made the call, and the call's place in that reply.
    places: dict[str, str] = {}
    for event in run:
        if event.type != MODEL_RESPONSE:
            continue
        reply = from_stored(Reply, event.payload)
        for place, call in enumerate(tool_calls(reply)):
            places[call.id] = f"{event.session_id}/{event.seq}/{place}"
    return places


def _first_after_change(job: JobFacts, view: RunView) -> bool:
    # The first run of the job, or the first since the job, its check, its
    # wake test or the version in use changed.
    earlier, row = job.earlier, job.row
    if earlier is None:
        return True
    return (earlier.job_hash, earlier.check_hash, earlier.wake_hash) != (
        row.job_hash,
        row.check_hash,
        row.wake_hash,
    ) or earlier.config != view.portable_config_id
