"""A rehearsal of a job: the brief a shadow session gets, and how it stands.

Every function here is pure: the service reads the ledger, the inbox and
the logs, and writes what these give.
"""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import cast

from lamplighter.core.artifact_tools import SAVING_ARTIFACT_TOOLS
from lamplighter.core.event_types import (
    MODEL_RESPONSE,
    TOOL_RESULT,
    USER_MESSAGE,
)
from lamplighter.core.job_runs import job_inbound
from lamplighter.core.memory_tools import FORGET, REMEMBER
from lamplighter.core.occurrence_facts import REHEARSAL_KEY_END, facts_of
from lamplighter.core.progress_text import open_run_id
from lamplighter.core.rollout_reads import met_a_wall, session_cost
from lamplighter.core.run_view import RunReason
from lamplighter.core.saved_facts import reply_failure
from lamplighter.core.schedule import KEY_TIME
from lamplighter.core.shadow_actions import wanted_actions
from lamplighter.core.shadow_report import Rehearsal, RunEnd
from lamplighter.ports import (
    RUN_END,
    SHADOW_CHANNEL,
    CameBefore,
    Event,
    Inbound,
    OccurrenceRow,
    ScheduledJob,
    ToolEntry,
    job_with_id,
    shadow_session_id,
)


def shadow_inbound(
    row: OccurrenceRow, candidate: str, before: CameBefore | None = None
) -> Inbound:
    """Give the inbox row that starts the rehearsal of an occurrence on `candidate`.

    It is the job's own brief, on the shadow channel, for the session of
    this candidate and occurrence. Its native id is the occurrence's key,
    so a second put after a kill is the same row, which the inbox keeps
    once. `before` is what the job's own run is told of the past.
    """
    return _on_shadow_channel(row, shadow_session_id(candidate, row.key), before)


def owner_rehearsal_inbound(
    row: OccurrenceRow, before: CameBefore | None = None
) -> Inbound:
    """Give the inbox row that starts a rehearsal you asked for, from its row.

    It is the job's brief on the shadow channel, as a candidate's rehearsal
    gets, for the session the row names. A second put after a kill is the
    same row, which the inbox keeps once. `before` is what a run of the job
    would be told of its past now.
    """
    session_id = row.session_id
    if session_id is None:
        raise ValueError(f"the rehearsal {row.key} names no session")
    return _on_shadow_channel(row, session_id, before)


def rehearsal_row(
    key: str, jobs: Sequence[ScheduledJob], check_hashes: Mapping[str, str | None]
) -> OccurrenceRow | None:
    """Give the row a rehearsal you asked for is built from, from its key.

    The row is never saved, so the worker builds it again from the jobs
    now and the hashes of their checks, at the instant the key names.
    None when its job is gone.
    """
    job_id, at = key.removesuffix(REHEARSAL_KEY_END).rsplit("@", 1)
    job = job_with_id(jobs, job_id)
    if job is None:
        return None
    instant = datetime.strptime(at, KEY_TIME).replace(tzinfo=UTC)
    return facts_of(job, check_hashes, instant).rehearsed(instant)


def _on_shadow_channel(
    row: OccurrenceRow, session_id: str, before: CameBefore | None
) -> Inbound:
    # A rehearsal is never carried on in a copy, so its brief asks for none.
    brief = job_inbound(row, None)
    return Inbound(
        channel=SHADOW_CHANNEL,
        native_id=brief.native_id,
        conversation=session_id,
        sender=brief.sender,
        kind=brief.kind,
        text=brief.text,
        sent_at=brief.sent_at,
        received_at=brief.received_at,
        outside=brief.outside,
        kept_here=brief.kept_here,
        skill=brief.skill,
        before=before,
    )


def rehearsal_tools(entries: Sequence[ToolEntry]) -> tuple[ToolEntry, ...]:
    """Give the tools a rehearsal lists: all but those that write your store.

    Memory's `remember` and `forget`, and the tools that make and change an
    artifact, are reads to the policy, and a standing tool sets up work of
    its own, so none would be skipped as a change is. Left out, a call to
    one is a call to a tool not listed.
    """
    saving = {REMEMBER, FORGET, *SAVING_ARTIFACT_TOOLS}
    return tuple(
        entry
        for entry in entries
        if not entry.standing and entry.spec.name not in saving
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
        micro_dollars=session_cost(events),
        denied=met_a_wall(events),
    )


def rehearsal_refused(events: Sequence[Event]) -> tuple[int, bool]:
    """Give how many calls a rehearsal did not do, and if any was kept on this Mac.

    The count is of every change the rehearsal skipped, every call it
    answered no to, and every outward call held because all work is kept on
    this Mac, which a rehearsal gives up at once. The second says there was
    one of those, so the rehearsal saw nothing of the web or an account.
    """
    given_up = sum(
        1
        for event in events
        if event.type == TOOL_RESULT and event.payload.get("harness") == "lapsed"
    )
    return len(wanted_actions(events)) + given_up, given_up > 0


def rehearsal_ended(events: Sequence[Event]) -> bool:
    """Say whether a rehearsal's session has ended its run, from its log."""
    return open_run_id(events) is None and any(e.type == RUN_END for e in events)
