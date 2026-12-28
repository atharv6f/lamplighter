"""Whether a message is kept on this Mac, worked out as it is saved."""

from collections.abc import Awaitable, Callable

from lamplighter.core.session_model import model_now
from lamplighter.core.session_privacy import open_run_is_private, private_now
from lamplighter.ports import EventLog, Failure

type StartsHere = Callable[[str | None], Awaitable[bool | Failure]]


async def is_kept_message(
    session_id: str, log: EventLog, starts_here: StartsHere
) -> bool | Failure:
    """Say whether a message to the session goes only to a model on this Mac.

    It joins an open run, which keeps to what it began as whatever model you
    chose since, or it starts one. `starts_here(model)` says whether a run with
    that model of its own, or None for your main one, starts on this Mac.
    """
    events = await log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    kept = await private_now(session_id, events, log)
    if isinstance(kept, Failure) or kept:
        return kept
    open_one = open_run_is_private(events)
    if open_one is not None:
        return open_one
    name = await model_now(session_id, log)
    return name if isinstance(name, Failure) else await starts_here(name)
