"""Deleting what is kept of an artifact's sends: the session that asked you of each."""

from dataclasses import dataclass

from lamplighter.core import SavedSession, sessions_deleted
from lamplighter.ports import (
    RUN_END,
    ActChange,
    ActStore,
    ArtifactSend,
    DeletedThing,
    EventLog,
    Failure,
    LogUnchanged,
    SessionDelete,
    ThingName,
)


@dataclass(frozen=True)
class SendDelete:
    """What deleting a send works with: its session's log, and what saves a delete."""

    log: EventLog
    acts: ActStore

    async def is_open(self, send: ArtifactSend) -> bool | Failure:
        """Say whether the send still waits for you, or is on its way."""
        if send.session_id is None:
            return False
        events = await self.log.read(send.session_id, 0)
        if isinstance(events, Failure):
            return events
        return all(event.type != RUN_END for event in events)

    async def save(self, session_id: str, kept_here: bool, at: str) -> Failure | None:
        """Put a send's session aside, as a deleted chat's is, to be emptied next.

        `kept_here` says whether its artifact is. A session deleted before stays so.
        """
        events = await self.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        if not events:
            return None
        session = SavedSession(session_id, events)
        # It has no title: nobody looks for it, and it is emptied at once.
        thing = DeletedThing(ThingName("chat", session_id), "", kept_here, at)
        change = ActChange(
            delete=SessionDelete(thing),
            service=sessions_deleted((session,), at),
            holds=(LogUnchanged(session.session_id, len(events)),),
        )
        saved = await self.acts.save(None, change)
        return saved if isinstance(saved, Failure) else None
