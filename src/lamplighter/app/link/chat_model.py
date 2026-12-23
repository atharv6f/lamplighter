"""The act `session.set_model`: you set the model that answers one chat.

The change is a `chat_model_set` in the chat's side log, and holds from its
next run on. As with Private, nothing changes while a run is open: a run a
restart cut off goes on with the model it began with.
"""

import dataclasses
from collections.abc import Mapping

from lamplighter.app.chosen_routes import assigned_routes, on_this_mac
from lamplighter.app.config_record import refused_config
from lamplighter.app.draft_in_use import version_now
from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Unchanged
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.models import (
    changed,
    entries_of,
    names_here,
    routes_of,
    with_routes,
)
from lamplighter.app.link.session_now import session_now
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.core.event_types import CHAT_MODEL_SET, READ_VERSION
from lamplighter.ports import (
    ActChange,
    Failure,
    LogUnchanged,
    NewEvent,
    SideLogEvents,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    Session,
    SessionSetModelParams,
    SessionSetModelReturns,
)

NOT_A_CHAT = "Only a chat can have a model of its own."
BUSY = "The model can't be changed until the reply is done."


async def session_set_model(
    context: LinkContext, params: SessionSetModelParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan setting the model of a chat with nothing at work in it."""
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, params.session, head)
    if isinstance(found, Failure):
        return found
    if found is None:
        return refusal("no_such", "No session has that id.")
    session = found.session
    if session.model == params.model:
        return Unchanged(SessionSetModelReturns(session=session, at_pos=0))
    refused = _refused(session) or await refused_model(context, params.model)
    if refused is not None:
        return refused
    events = await context.log.read(session.id, 0)
    if isinstance(events, Failure):
        return events
    # Only those up to `head`, where the session was seen at rest: a run
    # that starts after that is one the change would come too late for.
    seen = [event.seq for event in events if event.pos <= head]
    at = utc_text(context.clock.now())
    changed_to = model_set(session.id, params.model, client, at)
    shown = dataclasses.replace(session, model=params.model)
    return Plan(
        Saved(
            ActChange(
                side_logs=(SideLogEvents(session.id, (changed_to,)),),
                holds=(LogUnchanged(session.id, seen[-1]),),
            ),
            SessionSetModelReturns(session=shown, at_pos=0),
            clash=refusal("run_open", BUSY),
        ),
        state="",
        session_id=session.id,
    )


def model_set(session_id: str, model: str | None, client: str, at: str) -> NewEvent:
    """Give the event that sets a chat's model. None is your main model."""
    payload: JsonObject = {"session": session_id, "to": model, "client": client}
    return NewEvent(CHAT_MODEL_SET, READ_VERSION[CHAT_MODEL_SET], payload, at)


def _refused(session: Session) -> Refusal | None:
    if session.session_kind != "chat":
        return refusal("bad_request", NOT_A_CHAT)
    if session.state != "idle":
        return refusal("run_open", BUSY)
    return None


async def refused_model(
    context: LinkContext, model: str | None
) -> Refusal | Failure | None:
    """Say why a chat's next run could not start on the model, or None."""
    if model is None:
        return None
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    entries = entries_of(now.active)
    entry = next((entry for entry in entries if entry.name == model), None)
    if now.active is None or entry is None:
        return changed("The settings in use do not name that model.")
    # A chat's own model meets every rule the main model does: it takes tool
    # calls, and the start of each request fits it.
    routes = assigned_routes(routes_of(now.active), "main", model, names_here(entries))
    unfit = refused_config(with_routes(now.active, routes))
    if unfit is not None:
        return refusal("bad_request", f"That model can't be used: {unfit.message}")
    if on_this_mac(entry):
        return None
    if not context.own.get(ModelsParts).has_key(entry.profile.adapter):
        return refusal("no_key", "There is no API key for that model. Add one first.")
    return None


ACTS: Mapping[str, ActRow] = {"session.set_model": ActRow(handler=session_set_model)}
