"""The root of each session: the one you talk to, whose work a sub-run's child does."""

from lamplighter.ports import EventLog, Failure, Inbound, JsonObject


class SessionRoots:
    """Gives each session's root, read from the `parent` of its first event and kept.

    A session with no parent is its own root. A child's `session_started`
    names its parent, which never changes, so each is read once. A row for
    a child that has not started yet names its parent in its `sub_run`.
    The root is the session that is carried on, shown and answered: a
    child is only ever carried inside its parent's pass.
    """

    __slots__ = ("_known", "_log")

    def __init__(self, log: EventLog) -> None:
        """Read the parents from this log."""
        self._log = log
        self._known: dict[str, str] = {}

    async def root_of(self, session_id: str) -> str | Failure:
        """Give the root of a session, which is itself when it has no parent."""
        known = self._known.get(session_id)
        if known is not None:
            return known
        events = await self._log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        if not events:
            # Not kept: a row that names no parent may come before its start.
            return session_id
        parent = parent_of(events[0].payload)
        root = session_id if parent is None else await self.root_of(parent)
        if isinstance(root, Failure):
            return root
        self._known[session_id] = root
        return root

    async def root_of_row(self, inbound: Inbound) -> str | Failure:
        """Give the root of the session a row is for, started or not."""
        if inbound.sub_run is not None:
            return await self.root_of(inbound.sub_run.session_id)
        return await self.root_of(inbound.conversation)


def parent_of(started: JsonObject) -> str | None:
    """Give the parent a `session_started` names, or None for a session you started."""
    parent = started.get("parent")
    if parent is None:
        return None
    if not isinstance(parent, dict):
        raise ValueError("session_started has a parent that is not a record")
    found = parent.get("session_id")
    if not isinstance(found, str):
        raise ValueError("session_started has a parent with no session id")
    return found
