"""A session's log as its runs saw it: a re-run's seen after the first run's past."""

from lamplighter.core.from_step import as_its_turn_saw, from_step_of
from lamplighter.ports import Event, EventLog, Failure


async def log_as_seen(log: EventLog, session_id: str) -> tuple[Event, ...] | Failure:
    """Give the session's events as its runs saw them.

    A re-run from a step saves only its own events, and its turn saw the
    first run's events before the call ahead of them. So its calls are
    counted, and built again, as they were made. Any other session is its
    own log.
    """
    own = await log.read(session_id, 0)
    if isinstance(own, Failure):
        return own
    start = from_step_of(own)
    if start is None:
        return own
    source_id = await log.session_of_run(start.run_id)
    if isinstance(source_id, Failure):
        return source_id
    if source_id is None:
        return own
    source = await log.read(source_id, 0)
    if isinstance(source, Failure):
        return source
    return as_its_turn_saw(own, source)
