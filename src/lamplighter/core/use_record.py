"""What each run took: its model calls, its tool calls and what it asked you.

Every number is read from the saved events. Each thing a run did is kept
with the moment it ended, so a count of a day holds the same calls as the
day's limit does.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Literal

from lamplighter.core.event_types import (
    APPROVAL_ASKED,
    APPROVAL_EXPIRED,
    APPROVAL_SUPERSEDED,
    COMPACTION,
    COMPACTION_REQUEST,
    MODEL_REQUEST,
    MODEL_RESPONSE,
    TOOL_INTENT,
    TOOL_RESULT,
)
from lamplighter.core.saved_facts import saved_cost, token_counts, tool_error
from lamplighter.ports import (
    APPROVAL_ANSWERED,
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    Event,
)

# How a question of yours ended, or "none" when nobody answered it.
type Answer = Literal["yes", "no", "none"]


@dataclass(frozen=True, slots=True)
class ModelName:
    """A model as a call named it: its name in the settings, and what you see."""

    name: str
    label: str


# What starts a rehearsal's run. It costs what it costs, and is no use of yours.
REHEARSAL = "shadow"
# Who answers a question that is never put to you: a rehearsal, and the bench.
_HARNESS_ANSWERS = ("shadow", "bench")
UNNAMED_MODEL = ModelName("", "unknown")


@dataclass(frozen=True, slots=True)
class ModelCall:
    """One model call that ended. Times are in ms, and `cost` in micro-dollars.

    `cost` is None for a call with no price. `fresh` counts the tokens read
    for the first time, `cached` those read again, `written` those it wrote.
    """

    model: ModelName
    at: int
    ms: int
    cost: int | None
    fresh: int
    cached: int
    written: int


@dataclass(frozen=True, slots=True)
class ToolCall:
    """One tool call that ended, and the model that asked for it."""

    name: str
    model: ModelName
    at: int
    ms: int
    failed: bool


@dataclass(frozen=True, slots=True)
class Question:
    """One time the run waited for your yes. `until` is None while it still waits."""

    approval_id: str
    at: int
    until: int | None = None
    answer: Answer = "none"


@dataclass(slots=True)
class RunUse:
    """What one run took, as far as its events say.

    `trigger` is what started it, `said` the message it answers, and `reason`
    how it ended, or None for one that has not. `session` is where the run
    is, which for a helper's is not where you see it.
    """

    session: str
    run_id: str
    trigger: str
    started: int
    said: str = ""
    reason: str | None = None
    models: list[ModelCall] = field(default_factory=list[ModelCall])
    tools: list[ToolCall] = field(default_factory=list[ToolCall])
    questions: list[Question] = field(default_factory=list[Question])
    # What the run asked and has not heard back about: the model it called,
    # and each tool call's name by its id.
    asked_model: ModelName = UNNAMED_MODEL
    open_tools: dict[str, str] = field(default_factory=dict[str, str])

    @property
    def counts_as_one(self) -> bool:
        """Say whether the day's limit on runs counts it, as all but a rehearsal's."""
        return self.trigger != REHEARSAL

    def add(self, event: Event) -> None:
        """Take in the run's next event. One of no use here changes nothing."""
        case = _CASES.get(event.type)
        if case is not None:
            case(self, event, in_ms(event.at))


def _said(run: RunUse, event: Event, at: int) -> None:
    # A message you sent while the run worked joins it, and doesn't name it.
    del at
    run.said = run.said or _text(event, "text")


def _model_asked(run: RunUse, event: Event, at: int) -> None:
    del at
    run.asked_model = _model(event)


def _model_ended(run: RunUse, event: Event, at: int) -> None:
    tokens = token_counts(event.payload)
    call = ModelCall(
        model=run.asked_model,
        at=at,
        ms=event.duration_ms or 0,
        cost=saved_cost(event.payload),
        fresh=0 if tokens is None else tokens.uncached + tokens.written,
        cached=0 if tokens is None else tokens.read,
        written=0 if tokens is None else tokens.output,
    )
    run.models.append(call)


def _tool_begun(run: RunUse, event: Event, at: int) -> None:
    del at
    run.open_tools[_text(event, "call_id")] = _text(event, "name")


def _tool_ended(run: RunUse, event: Event, at: int) -> None:
    # A call you said no to was never begun, so it has no name here and is no
    # call that ran.
    name = run.open_tools.pop(_text(event, "call_id"), None)
    if name is None:
        return
    failed = tool_error(event.payload) is not None
    took = event.duration_ms or 0
    run.tools.append(ToolCall(name, run.asked_model, at, took, failed))


def _asked_you(run: RunUse, event: Event, at: int) -> None:
    run.questions.append(Question(_text(event, "approval_id"), at))


def _answered(run: RunUse, event: Event, at: int) -> None:
    if event.payload.get("answered_by") in _HARNESS_ANSWERS:
        # The harness answers a rehearsal's question as it is saved, so it
        # was never put to you.
        asked = _text(event, "approval_id")
        run.questions = [each for each in run.questions if each.approval_id != asked]
        return
    answer: Answer = "yes" if _text(event, "answer") == "yes" else "no"
    _closed(run, _text(event, "approval_id"), at, answer)


def _not_answered(run: RunUse, event: Event, at: int) -> None:
    _closed(run, _text(event, "approval_id"), at, "none")


def _run_ended(run: RunUse, event: Event, at: int) -> None:
    run.reason = _text(event, "reason")
    for each in tuple(run.questions):
        _closed(run, each.approval_id, at, "none")


def _closed(run: RunUse, approval_id: str, at: int, answer: Answer) -> None:
    run.questions = [
        replace(each, until=at, answer=answer)
        if each.approval_id == approval_id and each.until is None
        else each
        for each in run.questions
    ]


_CASES: Mapping[str, Callable[[RunUse, Event, int], None]] = {
    USER_MESSAGE: _said,
    MODEL_REQUEST: _model_asked,
    COMPACTION_REQUEST: _model_asked,
    # A summary is a model call, paid for like a reply.
    MODEL_RESPONSE: _model_ended,
    COMPACTION: _model_ended,
    TOOL_INTENT: _tool_begun,
    TOOL_RESULT: _tool_ended,
    APPROVAL_ASKED: _asked_you,
    APPROVAL_ANSWERED: _answered,
    APPROVAL_EXPIRED: _not_answered,
    APPROVAL_SUPERSEDED: _not_answered,
    RUN_END: _run_ended,
}


@dataclass(frozen=True, slots=True)
class Work:
    """A stretch of work no other stretch covers, and what was done in it.

    `tool` is None for a model's own work. `model` made the call or asked
    for it, so the stretches of each model add up to the whole.
    """

    model: ModelName
    tool: str | None
    at: int
    ms: int


def work_of(run: RunUse) -> list[Work]:
    """Give the time the run worked, with things done side by side counted once.

    It is the time the model and tool calls cover, so waiting for your answer,
    a Mac that slept and a service that was off are in none of it.
    """
    calls: list[tuple[int, int, ModelName, str | None]] = [
        *((each.at - each.ms, each.at, each.model, None) for each in run.models),
        *((each.at - each.ms, each.at, each.model, each.name) for each in run.tools),
    ]
    work: list[Work] = []
    covered = 0
    for start, end, model, tool in sorted(calls, key=lambda call: call[:2]):
        own = end - max(start, covered)
        if own > 0:
            work.append(Work(model, tool, end, own))
        covered = max(covered, end)
    return work


def covered(spans: Iterable[tuple[int, int]]) -> int:
    """Give the time at least one span covers, so spans side by side count once."""
    total = upto = 0
    for start, end in sorted(spans):
        total += max(0, end - max(start, upto))
        upto = max(upto, end)
    return total


def waited(questions: Sequence[Question]) -> int:
    """Give how long the run waited for you. A question still open adds nothing."""
    return covered((each.at, each.until) for each in questions if each.until)


def runs_of(events: Iterable[Event]) -> dict[str, RunUse]:
    """Give what each run of one session took, by the run's id."""
    runs: dict[str, RunUse] = {}
    for event in events:
        take_in(runs, event)
    return runs


def take_in(runs: dict[str, RunUse], event: Event) -> None:
    """Add a session's next event to the run it belongs to, which it may begin."""
    if event.run_id is None:
        return
    if event.type == RUN_STARTED:
        trigger = _text(event, "trigger")
        runs[event.run_id] = RunUse(
            event.session_id, event.run_id, trigger, in_ms(event.at)
        )
    elif event.run_id in runs:
        runs[event.run_id].add(event)


def in_ms(at: str) -> int:
    """Give a saved time as whole milliseconds."""
    return round(datetime.fromisoformat(at).timestamp() * 1000)


def _model(event: Event) -> ModelName:
    # A call saved before calls named their settings entry has the model only.
    model = _text(event, "model")
    name = _text(event, "model_name") or model
    return ModelName(name, _text(event, "model_label") or model or name or "unknown")


def _text(event: Event, key: str) -> str:
    value = event.payload.get(key)
    return value if isinstance(value, str) else ""
