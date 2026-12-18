"""The events of each session with an event since a moment, for pages counting runs."""

from lamplighter.ports import Event, EventLog, Failure


async def sessions_since(
    log: EventLog, since: str
) -> list[tuple[Event, ...]] | Failure:
    """Give the events, whole, of each session with an event at `since` or after.

    `since` is a saved time's text. Only a session with an event since then
    can hold a run started since, so the others are not read.
    """
    sessions = await log.sessions(None)
    if isinstance(sessions, Failure):
        return sessions
    found: list[tuple[Event, ...]] = []
    for info in sessions:
        if info.last_at < since:
            continue
        events = await log.read(info.session_id, 0)
        if isinstance(events, Failure):
            return events
        found.append(tuple(events))
    return found
