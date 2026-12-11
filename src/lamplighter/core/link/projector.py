"""The fold: one session's saved events turned into the records a client holds.

It is given the session's own events and its side log's, one at a time in
`pos` order, and gives the new state and what each event changed. It is
pure, and it never fails on an event: one it cannot place changes
nothing, and the caller writes a line to the service's log.

Each event type has one case, in the file of the kind of thing it makes.
A new case is a function there and one line in a table here.
"""

from collections.abc import Mapping
from dataclasses import replace

from lamplighter.core.event_types import (
    ANSWER_SAVED,
    MESSAGE_TAKEN_BACK,
    MODE_CHANGED,
    READ_VERSION,
    RUN_SEEN,
    SESSION_MOVED,
    SESSION_NAMED,
    SESSION_STARTED,
)
from lamplighter.core.link import project_session
from lamplighter.core.link.session_fold import Case, Folded, SessionFold
from lamplighter.ports import Event

# The types only a side log holds. Any other type belongs to a session's
# own stream, and either kind in the wrong stream cannot be placed.
SIDE_LOG_TYPES = frozenset(
    {
        SESSION_NAMED,
        SESSION_MOVED,
        MODE_CHANGED,
        RUN_SEEN,
        MESSAGE_TAKEN_BACK,
        ANSWER_SAVED,
    }
)

# The case of each type the session's own stream holds. A type the code
# reads that has no case here changes nothing of its own, though its
# outside text may still mark the session.
OWN_CASES: Mapping[str, Case] = {
    SESSION_STARTED: project_session.session_started,
}

# The case of each type a side log holds.
SIDE_CASES: Mapping[str, Case] = {
    MODE_CHANGED: project_session.mode_changed,
}


def fold(state: SessionFold, event: Event) -> Folded:
    """Give the fold after one event of the session, and what it changed.

    An event of another session is a mistake of the caller's, not of the
    log, so it raises.
    """
    if event.session_id not in (state.session_id, state.side_log):
        raise ValueError(f"event {event.event_id} is not of session {state.session_id}")
    unplaced = Folded(state, (), False)
    if not _fits_its_stream(state, event):
        return unplaced
    on_side = event.session_id == state.side_log
    case = (SIDE_CASES if on_side else OWN_CASES).get(event.type)
    moved = state if on_side else _with_newest_time(state, event)
    folded = Folded(moved, (), True) if case is None else case(moved, event)
    if folded is None:
        return unplaced
    return folded if on_side else project_session.read_outside(folded, event)


def _fits_its_stream(state: SessionFold, event: Event) -> bool:
    # A type or version this code does not read was written by newer code,
    # and the fold never guesses at it. Each stream holds its own types, and
    # the session's own stream begins with its one `session_started`.
    if READ_VERSION.get(event.type) != event.v:
        return False
    if event.session_id == state.side_log:
        return event.type in SIDE_LOG_TYPES
    if event.type in SIDE_LOG_TYPES:
        return False
    return (event.type == SESSION_STARTED) == (state.session is None)


def _with_newest_time(state: SessionFold, event: Event) -> SessionFold:
    # A session's newest time moves with each event of its own stream, and
    # is sent with the session's next change. The owner's own acts in the
    # side log, such as marking a run seen, do not move it, so a list sorted
    # by it does not reorder when the owner looks. A writer stamps its time
    # before its transaction, so an event later in `pos` may carry an
    # earlier time: the later of the two is kept.
    if state.session is None:
        return state
    newest = max(state.session.last_at, event.at)
    return replace(state, session=replace(state.session, last_at=newest))
