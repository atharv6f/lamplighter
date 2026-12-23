"""The model you set for one chat, in place of your main model."""

import dataclasses
from collections.abc import Sequence

from lamplighter.core.event_types import CHAT_MODEL_SET
from lamplighter.core.route_step import profiles
from lamplighter.core.route_table import Route
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import EventLog, Failure, side_log_id
from lamplighter.ports.json_value import JsonObject


@dataclasses.dataclass(frozen=True, slots=True)
class ChatModel:
    """What a `chat_model_set` sets. `name` is None for your main model."""

    name: str | None


def chat_model(payload: JsonObject, session_id: str) -> ChatModel | None:
    """Give what a `chat_model_set` sets for this session, or None if it is not one."""
    to = payload.get("to")
    if payload.get("session") != session_id or not isinstance(to, str | None):
        return None
    return ChatModel(to)


async def model_now(session_id: str, log: EventLog) -> str | None | Failure:
    """Give the model you set for the session last, or None for your main model."""
    side = await log.read(side_log_id(session_id), 0)
    if isinstance(side, Failure):
        return side
    for event in reversed(side):
        if event.type == CHAT_MODEL_SET:
            found = chat_model(event.payload, session_id)
            if found is not None:
                return found.name
    return None


def with_chat_model(spec: RunSpec, name: str | None) -> RunSpec:
    """Give the spec with the chat's own model first, and your backup after it.

    A model your settings no longer name, or one that no longer takes tool
    calls there, is passed over, so the main model answers. A private run
    takes it only when it is on this Mac.
    """
    known = profiles(spec)
    if name is None or name not in known or not known[name].tool_calls:
        return spec
    # The last route is the one every run can take: your main model, and then
    # its backups.
    backups = [model for model in spec.routes[-1].models[1:] if model != name]
    here = [model for model in backups if known[model].stays_on_mac]
    routes = tuple(
        _starting_on(name, route, here if route.when == "private" else backups)
        if route.when == "always" or known[name].stays_on_mac
        else route
        for route in spec.routes
    )
    return dataclasses.replace(spec, routes=routes)


def _starting_on(name: str, route: Route, backups: Sequence[str]) -> Route:
    # Another id, since a place on this ladder is not that place on yours: a
    # repair of a run from before the change starts at the top.
    return Route(f"{route.id}:{name}", route.when, (name, *backups))
