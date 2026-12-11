"""The fields of a record that hold the service's state now, filled as it is sent.

The fold holds only what the log says, so a change replayed to a client
that catches up carries each of these as it is at the replay. Every
record leaves the service through here: on a read, on the stream and in
a signal.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from lamplighter.ports import owner_records as records


@dataclass(frozen=True, slots=True)
class Now:
    """The service's state now, as the records sent need it.

    `states` holds the state of each session a record names, from
    `session_state`.
    """

    states: Mapping[records.SessionId, records.SessionState]


def as_sent(change: records.Change, now: Now) -> records.Change:
    """Give one change of the stream with its fields that are about now."""
    if isinstance(change, records.SessionChange):
        return replace(change, session=session_as_sent(change.session, now))
    return change


def session_as_sent(session: records.Session, now: Now) -> records.Session:
    """Give a session's record with its state now."""
    return replace(session, state=now.states[session.id])
