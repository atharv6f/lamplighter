"""Moves a job's session to your default mode when your reply starts a run there."""

from lamplighter.core.event_types import SESSION_STARTED
from lamplighter.core.mode_in_force import (
    changed_mode,
    looser,
    mode_changed,
    mode_in_force,
)
from lamplighter.core.run_deps import Deps
from lamplighter.ports import (
    JOBS_CHANNEL,
    Event,
    Failure,
    Inbound,
    side_log_id,
    utc_text,
)


async def ask_as_your_chats(
    session_id: str, first: Inbound, deps: Deps
) -> Failure | None:
    """Tighten a job's session to your default mode, for the run `first` starts.

    A job's session starts in its job's mode, which may let the job change
    things with nobody asked. A run you start there is a chat, so it asks
    when your chats do. The mode is never made looser, and one you set for
    the session stays. It is moved here, as your run starts, and not when
    you send the message: until then the session's runs are the job's. A
    kill before the run is saved finds the mode moved, and moves it no more.
    """
    while True:
        side = await deps.log.read(side_log_id(session_id), 0)
        if isinstance(side, Failure):
            return side
        if changed_mode(session_id, side) is not None:
            return None
        events = await deps.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        was, yours = mode_in_force(session_id, events, side), deps.default_mode()
        if not _is_a_job_s(events) or not looser(was, yours):
            return None
        at = utc_text(deps.clock.now())
        moved = mode_changed(session_id, was, yours, first.channel, at)
        saved = await deps.log.append(
            side_log_id(session_id), (moved,), side[-1].seq if side else 0
        )
        # A conflict is something saved since the read, such as a mode you
        # just set, so what is there now decides.
        if not isinstance(saved, Failure):
            return None
        if saved.kind != "conflict":
            return saved


def _is_a_job_s(events: tuple[Event, ...]) -> bool:
    return (
        bool(events)
        and events[0].type == SESSION_STARTED
        and events[0].payload.get("channel") == JOBS_CHANNEL
    )
