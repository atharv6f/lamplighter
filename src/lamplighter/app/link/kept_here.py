"""Where the words of a session's next run go, and whether you let them go there."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.app.chosen_routes import models_in_use
from lamplighter.app.draft_in_use import version_now
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.models import entries_of, names_here, routes_of
from lamplighter.core.session_privacy import open_run_is_private
from lamplighter.ports import Event, Failure
from lamplighter.ports.owner_records import Session


@dataclass(frozen=True, slots=True)
class Reach:
    """Where what you add to a message goes.

    `kept` says that only a model on this Mac reads it. `send_out` is your
    yes to send what is kept on this Mac to another model all the same.
    """

    kept: bool
    send_out: bool


async def starts_here(context: LinkContext, own_model: str | None) -> bool | Failure:
    """Say whether a run is set to start on a model on this Mac.

    It starts on `own_model`, the one you set for its chat or its job, or else
    on your main model. With no model in use yet, nothing is set to.
    """
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    entries = entries_of(now.active)
    named = own_model in {entry.name for entry in entries}
    first = own_model if named else models_in_use(routes_of(now.active)).get("main")
    return first in names_here(entries)


async def reach_in(
    context: LinkContext,
    session: Session,
    events: Sequence[Event],
    send_out: bool | None,
) -> Reach | Failure:
    """Give where a message to this session goes: into its open run, or a new one.

    An open run keeps to what it began as, whatever model you chose since.
    `events` are the session's own.
    """
    open_one = open_run_is_private(events)
    if session.private or open_one is not None:
        return Reach(session.private or open_one is True, send_out is True)
    here = await starts_here(context, session.model)
    return here if isinstance(here, Failure) else Reach(here, send_out is True)


async def reach_of_new(
    context: LinkContext,
    own_model: str | None,
    send_out: bool | None,
    kept: bool = False,
) -> Reach | Failure:
    """Give where a message that starts a run of its own on `own_model` goes.

    `kept` says that its session is kept on this Mac already.
    """
    if kept:
        return Reach(True, send_out is True)
    here = await starts_here(context, own_model)
    return here if isinstance(here, Failure) else Reach(here, send_out is True)
