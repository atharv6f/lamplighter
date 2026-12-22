"""Sums up the newest run of a session from its saved events. Pure.

It counts as the day report does, so a trial's numbers and the report's
numbers for the same run are the same.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from lamplighter.core.event_types import (
    COMPACTION,
    COMPACTION_REQUEST,
    MODEL_REQUEST,
    MODEL_RESPONSE,
    ROUTE_DECIDED,
    TOOL_RESULT,
)
from lamplighter.core.model_choice import ChoiceReason
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import is_whole, tool_calls
from lamplighter.core.saved_facts import (
    TokenCounts,
    saved_by_cache,
    saved_cost,
    token_counts,
)
from lamplighter.ports import RUN_END, RUN_STARTED, Event, ToolCallPart, from_stored

# The tool that loads a skill, as the skills index names it.
_LOAD_SKILL = "load_skill"


@dataclass(frozen=True, slots=True)
class RunSummary:
    """What one run did, and how it ended.

    `reason` and `detail` are those of its `run_end`, or None while it has
    not ended. A summary call is a step, and its reply is summed with the
    others. A reply with a token count missing adds nothing to `tokens`.
    `micro_dollars` is None when a reply had no price, so a comparison of
    costs never takes a part for the whole. `least_micro_dollars` is what
    the replies with a price cost: the least the run spent, which a money
    stop adds up. A reply has no price when a count its model charges for
    is missing, such as one that failed before it was billed, or when it was
    saved before a local model's replies were priced at 0. `cache_saved` is
    what the run would have cost with no cache less what it cost, or None
    when that is not known of every reply. It may be below zero.

    `models_called` are the names of the models it asked, in the order it
    first asked each. `escalated` says it moved up its ladder on a signal
    and then asked the model it moved to. `took_over` is the model it asked
    last, when that was not the first on its ladder. `output_fault` is what the
    adapter's end checks found in its last reply, a step's or a summary's,
    such as `call_markup`, or None. `skills_loaded` are the names of the
    skills a `load_skill` call of the run itself loaded, each once, in the
    order first loaded; a sub-run's loads are its own.
    """

    run_id: str
    reason: str | None
    detail: str | None
    steps: int
    tool_calls: int
    tokens: TokenCounts
    micro_dollars: int | None
    least_micro_dollars: int
    cache_saved: int | None
    models_called: tuple[str, ...]
    escalated: bool
    took_over: str | None
    output_fault: str | None
    skills_loaded: tuple[str, ...]


def run_summary(events: Iterable[Event]) -> RunSummary | None:
    """Give the summary of the newest run among the events, or None with no run."""
    newest: str | None = None
    by_run: dict[str, list[Event]] = {}
    for event in events:
        if event.run_id is None:
            continue
        if event.type == RUN_STARTED:
            newest = event.run_id
        by_run.setdefault(event.run_id, []).append(event)
    if newest is None:
        return None
    return _summed(newest, by_run[newest])


def _summed(run_id: str, events: list[Event]) -> RunSummary:
    steps = tool_calls = uncached = read = written = output = 0
    reason: str | None = None
    detail: str | None = None
    for event in events:
        if event.type in (MODEL_REQUEST, COMPACTION_REQUEST):
            steps += 1
        elif event.type == TOOL_RESULT:
            tool_calls += 1
        elif event.type == RUN_END:
            reason = _text(event.payload.get("reason"))
            detail = _text(event.payload.get("detail"))
        elif event.type in (MODEL_RESPONSE, COMPACTION):
            counts = token_counts(event.payload)
            if counts is not None:
                uncached += counts.uncached
                read += counts.read
                written += counts.written
                output += counts.output
    replies = [
        event.payload for event in events if event.type in (MODEL_RESPONSE, COMPACTION)
    ]
    known = [cost for cost in map(saved_cost, replies) if cost is not None]
    saved = [each for each in map(saved_by_cache, replies) if each is not None]
    return RunSummary(
        run_id=run_id,
        reason=reason,
        detail=detail,
        steps=steps,
        tool_calls=tool_calls,
        tokens=TokenCounts(uncached, read, written, output),
        micro_dollars=sum(known) if len(known) == len(replies) else None,
        least_micro_dollars=sum(known),
        cache_saved=sum(saved) if len(saved) == len(replies) else None,
        models_called=_models_called(events),
        escalated=bool(moves_up(events)),
        took_over=_took_over(events),
        output_fault=_output_fault(events),
        skills_loaded=_skills_loaded(events),
    )


# The reasons of a choice that are not a signal to move up.
_NOT_SIGNALS: frozenset[ChoiceReason] = frozenset({"start", "skipped"})


def _models_called(events: list[Event]) -> tuple[str, ...]:
    names = [
        event.payload.get("model_name")
        for event in events
        if event.type in (MODEL_REQUEST, COMPACTION_REQUEST)
    ]
    return tuple(dict.fromkeys(n for n in names if isinstance(n, str)))


def _skill_body_asked(call: ToolCallPart) -> str | None:
    # The body holds a skill's instructions. A call with a file reads one
    # of its references, which only the body tells the model to read.
    arguments = call.arguments or {}
    name = arguments.get("name")
    if call.name != _LOAD_SKILL or arguments.get("file") is not None:
        return None
    return name if isinstance(name, str) else None


def _skills_loaded(events: list[Event]) -> tuple[str, ...]:
    # A result answers a call of the newest whole reply by its id, as the
    # harness pairs them. Only a result that is no error counts, which
    # leaves out the harness's answer to a call it refused. The text of a
    # result is never read, since a file the run read can say anything.
    waiting: list[tuple[str, str]] = []
    loaded: list[str] = []
    for event in events:
        if event.type == MODEL_RESPONSE:
            reply = from_stored(Reply, event.payload)
            if is_whole(reply):
                waiting = [
                    (call.id, skill)
                    for call in tool_calls(reply)
                    if (skill := _skill_body_asked(call)) is not None
                ]
        elif event.type == TOOL_RESULT:
            match = next(
                (one for one in waiting if one[0] == event.payload.get("call_id")),
                None,
            )
            if match is None:
                continue
            waiting.remove(match)
            if not event.payload.get("is_error"):
                loaded.append(match[1])
    return tuple(dict.fromkeys(loaded))


@dataclass(frozen=True, slots=True)
class MoveUp:
    """One move of a run up its ladder: the model moved to, and the signal why."""

    model: str
    reason: str


def moves_up(events: Iterable[Event]) -> tuple[MoveUp, ...]:
    """Give each move a run made up its ladder on a signal and then asked, in order.

    A choice at the start, or of a model skipped, is no move up; nor is a
    move to a model the run never asked.
    """
    moved: MoveUp | None = None
    found: list[MoveUp] = []
    for event in events:
        if event.type == ROUTE_DECIDED:
            reason = event.payload.get("reason")
            model = _text(event.payload.get("model"))
            moved = None
            if isinstance(reason, str) and reason not in _NOT_SIGNALS and model:
                moved = MoveUp(model, reason)
            continue
        called = event.type in (MODEL_REQUEST, COMPACTION_REQUEST)
        asked = event.payload.get("model_name") if called else None
        if moved is not None and asked == moved.model:
            found.append(moved)
            moved = None
    return tuple(found)


def _took_over(events: list[Event]) -> str | None:
    # Every model call comes after the choice that names its model, so the
    # choice in force at the last call says where that model stands.
    position: object = None
    took_over: str | None = None
    for event in events:
        if event.type == ROUTE_DECIDED:
            position = event.payload.get("position")
        elif event.type in (MODEL_REQUEST, COMPACTION_REQUEST):
            asked = _text(event.payload.get("model_name"))
            took_over = asked if isinstance(position, int) and position > 0 else None
    return took_over


def _output_fault(events: list[Event]) -> str | None:
    # A summary's reply passes the same end checks as a step's, and a run
    # can end on either.
    replies = [e.payload for e in events if e.type in (MODEL_RESPONSE, COMPACTION)]
    end = replies[-1].get("end") if replies else None
    failure = end.get("failure") if isinstance(end, dict) else None
    detail = failure.get("detail") if isinstance(failure, dict) else None
    return _text(detail.get("model_output")) if isinstance(detail, dict) else None


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None
