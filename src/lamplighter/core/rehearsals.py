"""A rehearsal of a job: the brief a shadow session gets, and how it stands.

Every function here is pure: the service reads the ledger, the inbox and
the logs, and writes what these give.
"""

from collections.abc import Sequence
from typing import cast

from lamplighter.core.event_types import (
    COMPACTION,
    MODEL_RESPONSE,
    TOOL_RESULT,
    USER_MESSAGE,
)
from lamplighter.core.job_runs import job_inbound
from lamplighter.core.memory_tools import FORGET, REMEMBER
from lamplighter.core.policy import PRIVATE_OUTWARD, PROTECTED_PATH
from lamplighter.core.progress_text import open_run_id
from lamplighter.core.run_view import RunReason
from lamplighter.core.saved_facts import reply_failure
from lamplighter.core.shadow_report import Rehearsal, RunEnd
from lamplighter.ports import (
    RUN_END,
    SHADOW_CHANNEL,
    Event,
    Inbound,
    OccurrenceRow,
    ToolEntry,
    shadow_session_id,
)

# The rules whose refusal is a wall: the shadow report holds a run that
# met one against its candidate.
_WALLS = (PROTECTED_PATH, PRIVATE_OUTWARD)


def shadow_inbound(row: OccurrenceRow, candidate: str) -> Inbound:
    """Give the inbox row that starts the rehearsal of an occurrence on `candidate`.

    It is the job's own brief, on the shadow channel, for the session of
    this candidate and occurrence. Its native id is the occurrence's key,
    so a second put after a kill is the same row, which the inbox keeps
    once.
    """
    brief = job_inbound(row)
    return Inbound(
        channel=SHADOW_CHANNEL,
        native_id=brief.native_id,
        conversation=shadow_session_id(candidate, row.key),
        sender=brief.sender,
        kind=brief.kind,
        text=brief.text,
        sent_at=brief.sent_at,
        received_at=brief.received_at,
        outside=brief.outside,
        private=brief.private,
    )


def rehearsal_tools(entries: Sequence[ToolEntry]) -> tuple[ToolEntry, ...]:
    """Give the tools a rehearsal lists: all but those that write your store.

    Memory's `remember` and `forget` are reads to the policy, and a
    standing tool sets up work of its own, so neither would be skipped as
    a change is. Left out, a call to one is a call to a tool not listed.
    """
    return tuple(
        entry
        for entry in entries
        if not entry.standing and entry.spec.name not in (REMEMBER, FORGET)
    )


def rehearsed_key(events: Sequence[Event]) -> str | None:
    """Give the key of the occurrence a shadow session rehearses, from its log.

    It is saved on the session's first message. None before that message,
    or for a session that is not a shadow session.
    """
    for event in events:
        if event.type == USER_MESSAGE:
            key = event.payload.get("occurrence")
            return key if isinstance(key, str) else None
    return None


def rehearsal_of(
    shadow_session: str,
    real_session: str,
    shadow: Sequence[Event],
    real: Sequence[Event],
) -> Rehearsal:
    """Say how a rehearsal stands, from its shadow session's log and the real one's.

    Each side's end is its last run's, and its cost is that of every run
    of the session, as your replies and repairs are part of the job's
    work. A side whose run is open, or has not started, has no end yet.
    """
    replied = any(
        event.type == MODEL_RESPONSE and reply_failure(event.payload) is None
        for event in shadow
    )
    skipped = sum(
        1
        for event in shadow
        if event.type == TOOL_RESULT
        and event.payload.get("harness") == "shadow_skipped"
    )
    return Rehearsal(
        shadow_session=shadow_session,
        real_session=real_session,
        shadow=_end_of(shadow),
        real=_end_of(real),
        replied=replied,
        skipped=skipped,
    )


def _end_of(events: Sequence[Event]) -> RunEnd | None:
    if open_run_id(events) is not None:
        return None
    ends = [event for event in events if event.type == RUN_END]
    if not ends:
        return None
    last = ends[-1].payload
    detail = last.get("detail")
    return RunEnd(
        reason=cast(RunReason, last.get("reason")),
        detail=detail if isinstance(detail, str) else "",
        micro_dollars=_cost(events),
        denied=any(_at_a_wall(event) for event in events),
    )


def _cost(events: Sequence[Event]) -> int:
    total = 0
    for event in events:
        if event.type in (MODEL_RESPONSE, COMPACTION):
            cost = event.payload.get("cost_micro_dollars")
            # True and False are whole numbers to Python, and never a cost.
            total += cost if type(cost) is int else 0
    return total


def _at_a_wall(event: Event) -> bool:
    payload = event.payload
    return (
        event.type == TOOL_RESULT
        and payload.get("decision") == "deny"
        and payload.get("rule_id") in _WALLS
    )
