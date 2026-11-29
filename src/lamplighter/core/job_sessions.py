"""Which sessions are jobs' runs, and the row each was claimed with."""

from lamplighter.ports import Failure, JobLedger, OccurrenceRow


class JobSessions:
    """The run ledger's row of each job's session, read once and kept.

    A row's job, its due time and where its messages go never change, so a
    kept row is right for those. Its state is the one it had when it was
    read: a caller that needs the state now asks the ledger.
    """

    __slots__ = ("_known", "_ledger")

    def __init__(self, ledger: JobLedger) -> None:
        """Read from this ledger."""
        self._ledger = ledger
        self._known: dict[str, OccurrenceRow | None] = {}

    async def row_of(self, session_id: str) -> OccurrenceRow | None | Failure:
        """Give the row of a job's session, or None for any other session.

        The ledger's row is written before the inbox row that starts its
        session, so a session that is not a job's when asked never becomes
        one, and None is kept too.
        """
        if session_id in self._known:
            return self._known[session_id]
        found = await self._ledger.of_session(session_id)
        if isinstance(found, Failure):
            return found
        self._known[session_id] = found
        return found
