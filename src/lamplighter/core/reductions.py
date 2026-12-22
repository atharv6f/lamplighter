"""Reads the reductions in force from a session's log, and whether one is forced. Pure.

A trim and a compaction change nothing in the log but their own events,
so the builder works out the shorter history from these facts at every
build, and the same log always gives the same request.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import (
    COMPACTION,
    CONTEXT_TRIMMED,
    MODEL_RESPONSE,
    ROUTE_DECIDED,
)
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import final_text, tool_calls
from lamplighter.core.taint import holds_outside_text
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    ErrorEvent,
    Event,
    StopEvent,
    from_stored,
)


@dataclass(frozen=True, slots=True)
class Reductions:
    """The reductions in force.

    `cut` is the cut of the newest compaction in force, or 0 with none, and
    `summary` its summary. `compacted` is that compaction's own seq, or 0.
    `tainted` says some event below the cut holds
    text you did not type, so the summary does too. `trim_upto` is the highest reach
    of every trim, and `newest` the seq of the newest trim or compaction in
    force, or 0: a reply saved before it is sent without its reasoning.
    """

    cut: int = 0
    summary: str | None = None
    tainted: bool = False
    trim_upto: int = 0
    newest: int = 0
    compacted: int = 0


def reductions_in_force(events: Sequence[Event]) -> Reductions:
    """Give the reductions that the session's events hold.

    Raises ValueError for a `compaction` or a `context_trimmed` whose
    payload does not fit its type.
    """
    cut, summary, compacted, trim_upto, trimmed = 0, None, 0, 0, 0
    for event in events:
        if event.type == COMPACTION:
            text = summary_of(from_stored(Reply, event.payload))
            if text is not None:
                cut, summary, compacted = _whole(event, "cut"), text, event.seq
        elif event.type == CONTEXT_TRIMMED:
            trim_upto, trimmed = max(trim_upto, _whole(event, "upto")), event.seq
    tainted = any(event.seq < cut and holds_outside_text(event) for event in events)
    newest = max(compacted, trimmed)
    return Reductions(cut, summary, tainted, trim_upto, newest, compacted)


def summary_of(reply: Reply) -> str | None:
    """Give the summary a compaction's reply holds, or None when it failed.

    A summary is in force only when the reply stopped by itself at its end,
    has visible text and calls no tool. A reply cut at the output limit, or
    one that stopped to call a tool, is a failed compaction.
    """
    end = reply.end
    if not isinstance(end, StopEvent) or end.reason != "end" or tool_calls(reply):
        return None
    text = final_text(reply)
    return text or None


def forced_compaction(events: Sequence[Event]) -> bool:
    """Say whether the open run's newest reply forces one compaction.

    It does when that reply failed as `too_large`, no compaction lies
    between its request and the run's reply before it, or the run's start
    when it has none, and no compaction has been saved since it. A refusal
    in a run that has ended forces nothing, and nor does one by a model the
    run has moved away from since: the next model is asked first.
    """
    run = _open_run(events)
    replies = [place for place, event in enumerate(run) if event.type == MODEL_RESPONSE]
    if not replies:
        return False
    newest = run[replies[-1]]
    reply = from_stored(Reply, newest.payload)
    if not isinstance(reply.end, ErrorEvent) or reply.end.failure.kind != "too_large":
        return False
    before = replies[-2] if len(replies) > 1 else 0
    compacted = any(event.type == COMPACTION for event in run[before:])
    moved = any(event.type == ROUTE_DECIDED for event in run[replies[-1] :])
    return not compacted and not moved


def _open_run(events: Sequence[Event]) -> Sequence[Event]:
    for place in range(len(events) - 1, -1, -1):
        if events[place].type == RUN_END:
            return ()
        if events[place].type == RUN_STARTED:
            return events[place:]
    return ()


def _whole(event: Event, name: str) -> int:
    value = event.payload.get(name)
    if type(value) is not int or value < 0:
        raise ValueError(f"{event.type} has no whole number field {name}")
    return value
