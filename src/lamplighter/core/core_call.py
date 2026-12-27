"""Runs a tool that core answers itself: its intent, its work, and its result.

The work is not raced against a stop or the run's time, as a tool's of the
provider is: a cancel could fall between two writes. A stop already known
keeps the work from starting, as the next move keeps a call from starting once
the run's time is up. Once started, the work runs to its end, and a stop that
comes during it is seen after the result is saved.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from lamplighter.core import harness_texts
from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.core.observers import ToolCallEnded, ToolCallStarted, notify
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import elapsed_ms, in_run, open_run_id
from lamplighter.core.run_view import OpenCall, RunView
from lamplighter.core.tool_step import harness_result
from lamplighter.ports import (
    Failure,
    JsonObject,
    JsonValue,
    NewEvent,
    ToolEntry,
    ToolResultPart,
    event_id_for,
    from_stored,
    utc_text,
)


@dataclass(frozen=True, slots=True)
class CoreDone:
    """What the work gave: its result's payload.

    `beside` is an event to save in one batch with the result and before it,
    as its type and its payload, or None.
    """

    payload: JsonObject
    beside: tuple[str, JsonObject] | None = None


@dataclass(frozen=True, slots=True)
class CoreCall:
    """A call that core answers, with what let it run.

    `kept` is what the work needs again if the call runs once more after a
    kill. It is saved with the intent.
    """

    session_id: str
    call: OpenCall
    entry: ToolEntry
    decision: JsonObject
    kept: JsonObject = field(default_factory=dict[str, JsonValue])


async def run_in_core(
    asked: CoreCall,
    view: RunView,
    deps: Deps,
    work: Callable[[], Awaitable[CoreDone]],
) -> Failure | None:
    """Save `tool_intent`, do the work, and save its result.

    The intent carries the decision, as every call's does, so an approved
    call is never run again after a kill.
    """
    session_id, part = asked.session_id, asked.call.call
    intent = in_run(
        view,
        utc_text(deps.clock.now()),
        TOOL_INTENT,
        {
            "call_id": part.id,
            "name": part.name,
            "action_class": asked.entry.action_class,
            "outward": asked.entry.outward,
            "seen_by_others": asked.entry.seen_by_others,
            **asked.decision,
            **asked.kept,
        },
        cause=asked.call.reply_id,
    )
    intent_seq = await deps.log.append(session_id, (intent,), view.last_seq)
    if isinstance(intent_seq, Failure):
        return intent_seq
    run_id = open_run_id(view)
    started = ToolCallStarted(session_id, run_id, view.step, part)
    await notify(deps.observers.before_tool, started, deps.clock)
    start = deps.clock.monotonic()
    ran = not deps.running.signal_for(session_id).known()
    if ran:
        done = await work()
    else:
        text = harness_texts.not_run(part.name)
        done = CoreDone(harness_result(asked.call, "not_run", text))
    duration_ms = elapsed_ms(start, deps.clock.monotonic())
    at = utc_text(deps.clock.now())
    cause = event_id_for(session_id, intent_seq)
    batch: list[NewEvent] = []
    if done.beside is not None:
        batch.append(in_run(view, at, *done.beside, cause=cause))
    took = duration_ms if ran else None
    batch.append(in_run(view, at, TOOL_RESULT, done.payload, cause, took))
    saved = await deps.log.append(session_id, batch, intent_seq)
    if isinstance(saved, Failure):
        return saved
    if ran:
        shown = from_stored(ToolResultPart, done.payload)
        ended = ToolCallEnded(session_id, run_id, view.step, part, shown, duration_ms)
        await notify(deps.observers.after_tool, ended, deps.clock)
    return None
