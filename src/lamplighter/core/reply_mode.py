"""Puts a job's session in the mode of the run that starts there."""

from collections.abc import Callable

from lamplighter.core.mode_in_force import (
    in_force,
    mode_changed,
    mode_in_force,
    newest_change,
    started_mode,
    strictest,
)
from lamplighter.core.run_deps import Deps
from lamplighter.ports import Failure, Inbound, side_log_id, utc_text
from lamplighter.ports.owner_records import PermissionMode

# The mode a run is to have, from the job's own mode and the one in force now.
type _Wanted = Callable[[PermissionMode, PermissionMode], PermissionMode]


async def ask_as_your_chats(
    session_id: str, first: Inbound, deps: Deps
) -> Failure | None:
    """Tighten a job's session to your default mode, for the run your message starts.

    A job's session starts in its job's mode, which may let the job change
    things with nobody asked. A run you start there is a chat, so it asks
    when your chats do. The mode is never made looser, and one you set for
    the session stays. It is moved here, as your run starts, and not when
    you send the message: until then the session's runs are the job's. A
    kill before the run is saved finds the mode moved, and moves it no more.
    """
    return await _put_in(
        session_id, first, lambda _, now: strictest((now, deps.default_mode())), deps
    )


async def act_as_the_job(session_id: str, first: Inbound, deps: Deps) -> Failure | None:
    """Put the session back in its job's mode, for a run of the job after yours.

    A repair can start after your reply. Nobody watches it, so it would
    wait for a yes the job was told not to ask for. A mode you set for the
    session stays.
    """
    return await _put_in(session_id, first, lambda job_s, _: job_s, deps)


async def _put_in(
    session_id: str, first: Inbound, wanted: _Wanted, deps: Deps
) -> Failure | None:
    events = await deps.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    while True:
        side = await deps.log.read(side_log_id(session_id), 0)
        if isinstance(side, Failure):
            return side
        newest = newest_change(session_id, side)
        if newest is not None and newest.get("by") != "harness":
            return None
        now = mode_in_force(session_id, events, side)
        to = wanted(in_force(None, started_mode(events)), now)
        if to == now:
            return None
        at = utc_text(deps.clock.now())
        moved = mode_changed(session_id, now, to, first.channel, at, by="harness")
        saved = await deps.log.append(
            side_log_id(session_id), (moved,), side[-1].seq if side else 0
        )
        # A conflict is something saved since the read, such as a mode you
        # just set, so what is there now decides.
        if not isinstance(saved, Failure):
            return None
        if saved.kind != "conflict":
            return saved
