"""Starts the run that puts to you what a job's run put aside, once its reply is out.

It is one more row in the job's session, put before the run's end is saved. So a
kill between the two loses nothing: the run is closed again, and the inbox keeps
one row for each key.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core import harness_texts
from lamplighter.core.job_run_before import JOB_TRIGGERS
from lamplighter.core.job_runs import JOB_SENDER, job_of
from lamplighter.core.next_move import STOP_COMMAND
from lamplighter.core.put_aside import (
    ASKED_AGAIN,
    FOLLOW_UP,
    PutAside,
    not_told_of,
    put_aside_at,
    still_undone,
)
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import open_run_id
from lamplighter.core.run_view import Ending, RunView, view_of
from lamplighter.ports import (
    JOBS_CHANNEL,
    Clock,
    Event,
    EventLog,
    Failure,
    FollowUp,
    Inbound,
    Inbox,
    JobLedger,
    OccurrenceRow,
    utc_text,
)


@dataclass(frozen=True, slots=True)
class AskingStores:
    """What the questions of a job's earlier runs are found in and ended through."""

    log: EventLog
    inbox: Inbox
    jobs: JobLedger
    clock: Clock


async def ask_after_the_reply(
    session_id: str,
    view: RunView,
    ending: Ending,
    deps: Deps,
) -> Failure | None:
    """Put the row of the follow-up that the run now closing leaves work for, if any.

    A job's run leaves what it put aside, when it ended with a whole reply. The
    older cards of the job for the same thing are closed then. A follow-up leaves
    what it didn't get to, but for what a newer run asks about instead.
    """
    if view.trigger not in (*JOB_TRIGGERS, FOLLOW_UP) or deps.jobs is None:
        return None
    if view.trigger != FOLLOW_UP and not view.put_aside:
        return None
    row = await deps.jobs.of_session(session_id)
    if row is None or isinstance(row, Failure):
        return row
    events = await deps.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    if view.trigger == FOLLOW_UP:
        newer = await _newer_asks(session_id, deps)
        if isinstance(newer, Failure):
            return newer
        left = _left(events, view, ending)
        left = {seq: one for seq, one in left.items() if seq not in newer}
    else:
        # A run that put something aside is never repaired: see `run_check`.
        done = ending.run_reason == "done"
        left = put_aside_at(events, view.put_aside) if done else {}
        stores = AskingStores(deps.log, deps.inbox, deps.jobs, deps.clock)
        failed = await _close_older(row, open_run_id(view), left.values(), stores)
        if failed is not None:
            return failed
    if not left:
        return None
    accepted = await deps.inbox.accept(_follow_up_row(row, view, tuple(left)))
    return accepted if isinstance(accepted, Failure) else None


def _left(
    events: Sequence[Event],
    view: RunView,
    ending: Ending,
) -> dict[int, PutAside]:
    # One that ended well has left the calls that its first reply had no room for,
    # and a text that was held and that its model then dropped: you would never hear
    # that it didn't go out. After a yes that came late, its model chose not to go
    # on. One that you stopped, or that failed, asks no more.
    run_id = open_run_id(view)
    if ending.run_reason == "done":
        return not_told_of(events, run_id)
    if ending.run_detail not in ASKED_AGAIN:
        return {}
    undone = still_undone(events, run_id)
    return {s: one for s, one in undone.items() if s not in ending.asked_instead}


async def _newer_asks(session_id: str, deps: Deps) -> set[int] | Failure:
    # What the stops of newer runs that still wait here name: one may have come
    # after this run's end was decided.
    pending = await deps.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    return {
        seq
        for entry in pending
        if entry.inbound.conversation == session_id and entry.inbound.kind == "command"
        for seq in _asks(entry.inbound)
    }


def _asks(inbound: Inbound) -> tuple[int, ...]:
    return () if inbound.follow_up is None else inbound.follow_up.asks


def _follow_up_row(row: OccurrenceRow, view: RunView, asks: tuple[int, ...]) -> Inbound:
    # The times are those of the job's own message, so that its reply's stamp says
    # when the job was due.
    return Inbound(
        channel=JOBS_CHANNEL,
        native_id=f"{row.key}#follow-up-{open_run_id(view)}",
        conversation=row.session_id or "",
        sender=JOB_SENDER,
        kind="message",
        text=harness_texts.follow_up(row.job_id),
        sent_at=row.due_at,
        received_at=row.claimed_at,
        kept_here=job_of(row).kept_here,
        on_this_mac=row.on_this_mac,
        follow_up=FollowUp(asks),
    )


async def let_go_of_the_copy(
    row: OccurrenceRow, stores: AskingStores
) -> Failure | None:
    """End what the earlier runs of a coding job still ask, before its next one starts.

    They hold the job's copy until you answer, so the next run would wait for your
    yes. It works in the same copy, so what they had to ask about is still there,
    and it is told that none of that was done. Done again after a kill, it puts
    the same stops.
    """
    waiting = await _older_waiting(row, stores)
    if isinstance(waiting, Failure):
        return waiting
    for older, asks in waiting.items():
        failed = await _stop(older, row.key, tuple(asks), stores) if asks else None
        if failed is not None:
            return failed
    return None


async def _close_older(
    row: OccurrenceRow,
    run_id: str,
    asked: Collection[PutAside],
    stores: AskingStores,
) -> Failure | None:
    # What an older session asks about the same thing. What else it had to ask is
    # asked again.
    if not asked:
        return None
    waiting = await _older_waiting(row, stores)
    if isinstance(waiting, Failure):
        return waiting
    for older, asks in waiting.items():
        same = tuple(
            seq
            for seq, older_one in asks.items()
            if any(one.takes_the_place_of(older_one) for one in asked)
        )
        failed = await _stop(older, run_id, same, stores) if same else None
        if failed is not None:
            return failed
    return None


async def _stop(
    older: OccurrenceRow, by: str, asks: tuple[int, ...], stores: AskingStores
) -> Failure | None:
    # A stop in the older session ends its follow-up for the calls it names.
    now = utc_text(stores.clock.now())
    stop = Inbound(
        channel=JOBS_CHANNEL,
        native_id=f"{older.key}#asked-by-{by}",
        conversation=older.session_id or "",
        sender=JOB_SENDER,
        kind="command",
        command=STOP_COMMAND,
        text=harness_texts.NEWER_RUN_ASKS,
        sent_at=now,
        received_at=now,
        follow_up=FollowUp(asks),
    )
    accepted = await stores.inbox.accept(stop)
    return accepted if isinstance(accepted, Failure) else None


async def _older_waiting(
    row: OccurrenceRow, stores: AskingStores
) -> Mapping[OccurrenceRow, dict[int, PutAside]] | Failure:
    # What the job's other sessions have still to ask, in a follow-up that is
    # open or whose row waits, by the session's row.
    unfinished = await stores.log.sessions("unfinished")
    if isinstance(unfinished, Failure):
        return unfinished
    pending = await stores.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    rows = {
        entry.inbound.conversation: _asks(entry.inbound)
        for entry in pending
        if _asks(entry.inbound) and entry.inbound.kind == "message"
    }
    found: dict[OccurrenceRow, dict[int, PutAside]] = {}
    for session_id in sorted({*rows, *(each.session_id for each in unfinished)}):
        older = await stores.jobs.of_session(session_id)
        if isinstance(older, Failure):
            return older
        if older is None or older.job_id != row.job_id or older.key == row.key:
            continue
        events = await stores.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        found[older] = {
            **put_aside_at(events, rows.get(session_id, ())),
            **_open_asks(events),
        }
    return found


def _open_asks(events: Sequence[Event]) -> dict[int, PutAside]:
    # A damaged log is no reason to keep the newer run from ending: its own
    # turn says what is wrong with it.
    view = view_of(events)
    if isinstance(view, Failure) or view.trigger != FOLLOW_UP or view.run_id is None:
        return {}
    if any(each.request and each.request.answer for each in view.open_calls):
        # Your answer is in, so it is carried out.
        return {}
    return still_undone(events, view.run_id)
