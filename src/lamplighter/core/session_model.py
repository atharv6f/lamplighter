"""The model you set for one chat, in place of your main model."""

import dataclasses
from collections.abc import Mapping, Sequence

from lamplighter.core.event_types import CHAT_MODEL_SET
from lamplighter.core.model_choice import allowed, route_for
from lamplighter.core.progress_text import open_run_id
from lamplighter.core.route_step import profiles
from lamplighter.core.route_table import Route
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import Event, EventLog, Failure, ModelProfile, side_log_id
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
    return await _set_before(None, session_id, log)


async def model_of_turn(
    session_id: str, events: Sequence[Event], log: EventLog
) -> str | None | Failure:
    """Give the model the session's next turn goes on with, or None for your main one.

    `events` are the session's own. A run that is open goes on with the model it
    began with, also when a restart cut it off after its chat's model was changed.
    """
    run_id = open_run_id(events)
    began = None if run_id is None else _began_at(run_id, events)
    return await _set_before(began, session_id, log)


def _began_at(run_id: str, events: Sequence[Event]) -> int:
    return next(event.pos for event in events if event.run_id == run_id)


async def _set_before(
    place: int | None, session_id: str, log: EventLog
) -> str | None | Failure:
    side = await log.read(side_log_id(session_id), 0)
    if isinstance(side, Failure):
        return side
    for event in reversed(side):
        if place is not None and event.pos > place:
            continue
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
    routes = _routes_with(spec.routes, profiles(spec), name)
    return dataclasses.replace(spec, routes=routes)


def kept_ladder(
    routes: Sequence[Route], known: Mapping[str, ModelProfile], name: str | None
) -> tuple[str, ...]:
    """Give the models a run kept on this Mac may call, the one it starts on first.

    `routes` and `known` are a config's, and `name` is the chat's or the
    job's own model, or None for your main one.
    """
    route = route_for(_routes_with(routes, known, name), private=True)
    return tuple(model for _, model in allowed(route, known, stays_on_mac=True))


def starts_on_this_mac(spec: RunSpec) -> bool:
    """Say whether a run on `spec` is set to start on a model on this Mac.

    What such a run reads and writes is kept from the models elsewhere. It
    goes by what is set, not by what answers: a chat on a paid model that is
    down is that model's already, also while one on this Mac answers for it.
    """
    # The last route is the one that every run can take.
    first = spec.routes[-1].models[0]
    return profiles(spec)[first].stays_on_mac


def _routes_with(
    routes: Sequence[Route], known: Mapping[str, ModelProfile], name: str | None
) -> tuple[Route, ...]:
    if name is None or name not in known or not known[name].tool_calls:
        return _kept_on_main(routes, known)
    # The last route is the one every run can take: your main model, and then
    # its backups.
    backups = [model for model in routes[-1].models[1:] if model != name]
    here = [model for model in backups if known[model].stays_on_mac]
    return tuple(
        _starting_on(name, route, here if route.when == "private" else backups)
        if route.when == "always" or known[name].stays_on_mac
        else route
        for route in routes
    )


def _kept_on_main(
    routes: Sequence[Route], known: Mapping[str, ModelProfile]
) -> tuple[Route, ...]:
    # Kept runs have a route of their own. A main model on this Mac answers
    # them as well, so the same model answers whether a chat is kept or not.
    main, *backups = routes[-1].models
    if not known[main].stays_on_mac:
        return tuple(routes)
    here = [model for model in backups if known[model].stays_on_mac]
    return tuple(
        _starting_on(main, route, here)
        if route.when == "private" and route.models[0] != main
        else route
        for route in routes
    )


def _starting_on(name: str, route: Route, backups: Sequence[str]) -> Route:
    # Another id, since a place on this ladder is not that place on yours: a
    # repair of a run from before the change starts at the top.
    return Route(f"{route.id}:{name}", route.when, (name, *backups))
