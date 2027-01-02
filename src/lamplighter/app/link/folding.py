"""Folding a run of saved events into their sessions' folds, for the feed and a watch.

The feed folds each new event once for every watch. A watch that opens
behind the feed folds the events it missed with folds of its own, built
the same way, so the two never disagree about what an event changed.

A notice that a key was enrolled or dropped comes with every strong
question open then, in the same message: the proofs a yes takes changed,
and no client is left offering one that is no longer taken. A watch that
catches up past the notice gets them the same way.
"""

import heapq
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field

from lamplighter.core.event_types import (
    NOTICE_SAVED,
    SESSION_BROUGHT_BACK,
    SESSION_DELETED,
)
from lamplighter.core.link import SIDE_LOG_TYPES, Outside, SessionFold, fold, new_fold
from lamplighter.ports import Event, EventLog, Failure, is_id, side_log_id
from lamplighter.ports import owner_records as records

# Looks up what a session's own log does not say, given the session and
# its own events.
type OutsideLookup = Callable[[str, Sequence[Event]], Awaitable[Outside | Failure]]


@dataclass(frozen=True)
class FoldedBatch:
    """A batch's folds after it, its messages in order, and what it could not place.

    `folds` holds only the sessions the batch touched. `deleted` names each
    session deleted at the batch's end, whose fold a caller that keeps folds
    drops.
    """

    folds: dict[str, SessionFold]
    messages: list[records.WatchChangesParams]
    unplaced: list[Event]
    deleted: list[str] = field(default_factory=list[str])


async def fold_batch(
    events: Sequence[Event],
    kept: Mapping[str, SessionFold],
    log: EventLog,
    outside: OutsideLookup,
) -> FoldedBatch | Failure:
    """Fold each event into its session's fold, from `kept` or built from the log.

    `kept` is not changed: the caller decides when the batch's folds
    take the place of its own.
    """
    batch = FoldedBatch({}, [], [])
    for event in events:
        session_id = session_of(event)
        if session_id is None:
            batch.unplaced.append(event)
            continue
        state = batch.folds.get(session_id) or kept.get(session_id)
        if state is None or _starts(state, event):
            # A fold made before the session started, from its side log
            # alone, is built again at the session's first own event, so
            # the look outside sees what the session's own events say.
            state = await built_fold(log, outside, session_id, event.pos)
            if isinstance(state, Failure):
                return state
        after = fold(state, event)
        if not after.placed:
            batch.unplaced.append(event)
        elif event.type == SESSION_DELETED:
            batch.deleted.append(str(event.payload["session"]))
        batch.folds[session_id] = after.fold
        also = await _of_other_sessions(event, batch, kept, log, outside)
        if isinstance(also, Failure):
            return also
        changes = (*after.changes, *also)
        if changes:
            batch.messages.append(
                records.WatchChangesParams(pos=event.pos, at=event.at, changes=changes)
            )
    return batch


async def _of_other_sessions(
    event: Event,
    batch: FoldedBatch,
    kept: Mapping[str, SessionFold],
    log: EventLog,
    outside: OutsideLookup,
) -> Sequence[records.ItemChange | records.SessionChange] | Failure:
    # What an event of the service's own session changes of the others.
    if _changes_proofs(event):
        return await _strong_questions(event, batch, kept, log, outside)
    if event.type == SESSION_BROUGHT_BACK:
        return await _brought_back(event, batch, log, outside)
    return ()


async def _brought_back(
    event: Event, batch: FoldedBatch, log: EventLog, outside: OutsideLookup
) -> list[records.SessionChange] | Failure:
    # The session's own events stand at the places they had, which a watch
    # has passed, so the session is folded whole here and sent again. One
    # deleted again since has no events left, and gives nothing.
    session_id = str(event.payload["session"])
    state = await built_fold(log, outside, session_id, event.pos + 1)
    if isinstance(state, Failure):
        return state
    if state.session is None:
        return []
    batch.folds[session_id] = state
    batch.deleted[:] = [each for each in batch.deleted if each != session_id]
    return [records.SessionChange(session=state.session)]


async def _strong_questions(
    event: Event,
    batch: FoldedBatch,
    kept: Mapping[str, SessionFold],
    log: EventLog,
    outside: OutsideLookup,
) -> list[records.ItemChange] | Failure:
    # Every strong question open as of `event`, sent whole again: the proofs
    # taken changed, and the record as sent fills `accepts` with them. A
    # question is open only in a session that has not ended.
    infos = await log.sessions("unfinished")
    if isinstance(infos, Failure):
        return infos
    asked: list[records.ItemChange] = []
    for info in infos:
        session_id = info.session_id
        state = batch.folds.get(session_id) or kept.get(session_id)
        if state is None:
            state = await built_fold(log, outside, session_id, event.pos + 1)
            if isinstance(state, Failure):
                return state
        question = state.question
        if question is not None and question.level == "strong":
            asked.append(records.ItemChange(session=session_id, item=question))
    return asked


def _changes_proofs(event: Event) -> bool:
    # A notice that a key was enrolled or dropped: the proofs a strong yes
    # is taken with may have changed with it.
    kind = event.payload.get("notice_kind")
    return event.type == NOTICE_SAVED and kind in ("key_enrolled", "key_removed")


async def built_fold(
    log: EventLog, outside: OutsideLookup, session_id: str, before: int
) -> SessionFold | Failure:
    """Give a session's fold from its own events and its side log's, up to `before`.

    The two are read together in `pos` order, and the event at `before`
    and every one after it are left out.
    """
    read = await session_events(log, outside, session_id, before)
    if isinstance(read, Failure):
        return read
    state, events = read
    for event in events:
        state = fold(state, event).fold
    return state


async def session_events(
    log: EventLog, outside: OutsideLookup, session_id: str, before: int
) -> tuple[SessionFold, tuple[Event, ...]] | Failure:
    """Give a session's fold before any event, and its events before `before`.

    The events are its own and its side log's, together in `pos` order.
    An id that breaks the id rule names no session, so it gives a fold
    with none, as an id never used does: the log would refuse to read it.
    """
    if not is_id(session_id):
        return new_fold(session_id, Outside()), ()
    own = await log.read(session_id, 0)
    if isinstance(own, Failure):
        return own
    side = await log.read(side_log_id(session_id), 0)
    if isinstance(side, Failure):
        return side
    found = await outside(session_id, own)
    if isinstance(found, Failure):
        return found
    merged = heapq.merge(own, side, key=lambda event: event.pos)
    events = tuple(event for event in merged if event.pos < before)
    return new_fold(session_id, found), events


def _starts(state: SessionFold, event: Event) -> bool:
    # The session's own first event, met by a fold that holds only what its
    # side log said before it.
    # A look's fold holds nothing at any place, so it is never built again.
    begun = state.session is not None or state.outside.look
    return not begun and event.session_id == state.session_id


def session_of(event: Event) -> str | None:
    """Give the session whose fold an event changes, or None for a misplaced one."""
    # An event of a side log names its session in its payload, and the
    # side log must be that session's. Any other event is of its stream.
    if event.type not in SIDE_LOG_TYPES:
        return event.session_id
    named = event.payload.get("session")
    if isinstance(named, str) and side_log_id(named) == event.session_id:
        return named
    return None
