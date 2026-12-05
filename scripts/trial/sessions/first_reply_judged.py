"""The `first-reply` session's rule and numbers, from its own chats in the store.

Only the 6 sessions the script opened are counted, so the runs of
`kills` and `attended` in the same trial store do not count. The times are
`scripts.numbers`'s own, so they are what that script would print for
these messages.
"""

from collections.abc import Mapping, Sequence

from lamplighter.ports import Event, JsonObject, inbound_event_id
from scripts.numbers import Arrival, ReplyTime, Sending, nearest_rank, reply_times
from scripts.trial.first_reply_plan import FirstReplyPlan
from scripts.trial.sessions.first_reply import Played
from scripts.trial.socket_client import CHANNEL

# Each planned message's reply time in the plan's order, or None for a
# message that started no run.
type Timed = tuple[ReplyTime | None, ...]


def timed_messages(
    plan: FirstReplyPlan,
    played: Played,
    events: Mapping[str, Sequence[Event]],
    arrivals: Sequence[Arrival],
    sendings: Sequence[Sending],
) -> Timed:
    """Give each message of the plan its reply time, from the session's own chats."""
    by_id = {a.event_id: a for a in arrivals}
    rows = {s.out_id: s for s in sendings}
    found = {
        time.event_id: time
        for session_id in _own(played)
        for time in reply_times(events.get(session_id, ()), by_id, rows)
    }
    return tuple(
        found.get(inbound_event_id(CHANNEL, line.native_id))
        for chat in plan.chats
        for line in chat
    )


def first_reply_wrong(timed: Timed, played: Played) -> list[str]:
    """Give the session's rule, broken, and a start that was not quiet.

    The rule: every message has a time to first reply.
    """
    wrong: list[str] = []
    if not played.quiet:
        wrong.append("the trial was never quiet before the first message")
    untimed = sum(1 for t in timed if t is None or t.first_text_ms is None)
    if untimed:
        wrong.append(f"{untimed} of {len(timed)} messages have no time to first reply")
    return wrong


def numbers_line(timed: Timed, played: Played, configs: Sequence[str]) -> JsonObject:
    """Give the report's line of the numbers, in ms, with none of a message's words.

    `first_ms` is the first message's own time, apart, since that message
    may load the model. A spread with no sample is None.
    """
    first = [t.first_text_ms for t in timed if t and t.first_text_ms is not None]
    shown = [t.shown_ms for t in timed if t and t.shown_ms is not None]
    return {
        "kind": "first_reply",
        "quiet": played.quiet,
        "messages": len(timed),
        "ended": sum(played.ended),
        "timed": len(first),
        "first_text": _spread(first),
        "shown": _spread(shown),
        "first_ms": timed[0].first_text_ms if timed[0] else None,
        "models": sorted({t.model for t in timed if t and t.model}),
        "configs": list(configs),
    }


def configs_of(events: Mapping[str, Sequence[Event]], played: Played) -> list[str]:
    """Give each config id and code revision the session's own runs began with."""
    pairs = {
        f"config {e.payload.get('config_id')}, code {e.payload.get('code_revision')}"
        for session_id in _own(played)
        for e in events.get(session_id, ())
        if e.type == "run_started"
    }
    return sorted(pairs)


def _own(played: Played) -> list[str]:
    return [t.session_id for t in played.talks if t.session_id is not None]


def _spread(values: Sequence[int]) -> JsonObject | None:
    if not values:
        return None
    return {
        "p50_ms": nearest_rank(values, 50),
        "p95_ms": nearest_rank(values, 95),
        "largest_ms": max(values),
    }
