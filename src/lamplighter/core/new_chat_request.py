"""The request a new chat starts with, made before you have typed anything."""

from dataclasses import dataclass

from lamplighter.core.context_step import front_of
from lamplighter.core.event_types import MEMORY_SNAPSHOT, READ_VERSION
from lamplighter.core.memory_snapshot import snapshot_payload
from lamplighter.core.model_choice import allowed, route_for
from lamplighter.core.route_step import profiles
from lamplighter.core.route_table import NamedModel
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_turn import tools_of_a_new_chat
from lamplighter.core.session_model import with_chat_model
from lamplighter.core.thinking import effort_for
from lamplighter.ports import (
    RUN_STARTED,
    Event,
    JsonObject,
    Message,
    ModelRequest,
    TextPart,
    utc_text,
)

# Any words do: what a new chat shares with this request ends where they begin.
_WORDS = Message(role="user", parts=(TextPart("Hello"),))


@dataclass(frozen=True, slots=True)
class NewChatRequest:
    """What a model on this Mac is sent first in a new chat. `model` is its name."""

    model: str
    request: ModelRequest


async def new_chat_request(spec: RunSpec, deps: Deps) -> NewChatRequest | None:
    """Give what a chat on `spec` would send first now, or None for a paid model.

    Its tools and system texts are those of a chat that starts now, to the last
    character, so a server that keeps what it read has read that chat's start.
    It asks for one token, since nobody reads the answer. A model that isn't on
    this Mac gets None: a call of it costs money.
    """
    spec = with_chat_model(spec, None)
    named = _first_model(spec, deps)
    if named is None or not named.profile.stays_on_mac:
        return None
    told = await _memory_told(spec, deps)
    front = front_of(tools_of_a_new_chat(spec, deps), spec, named, told)
    request = ModelRequest(
        system=front.system,
        messages=(_WORDS,),
        tools=front.tools,
        max_output=1,
        cache_hints=(),
        deadline_ms=spec.model_deadline_ms,
        retries=0,
        effort=effort_for(named.profile, spec.thinking),
    )
    return NewChatRequest(named.name, request)


def _first_model(spec: RunSpec, deps: Deps) -> NamedModel | None:
    # Only the first: when a chat would fall back to another, that one is called
    # because something is down, and that is no time to keep it busy.
    here_only = spec.kept_here or deps.keep_here()
    route = route_for(spec.routes, here_only)
    ladder = allowed(route, profiles(spec), here_only)
    return spec.model(ladder[0][1]) if ladder else None


async def _memory_told(spec: RunSpec, deps: Deps) -> tuple[Event, ...]:
    # What a chat's first run saves as it starts, with no chat to save it in.
    if spec.memory is None:
        return ()
    snapshot = snapshot_payload(
        await deps.memory.items(),
        spec.memory,
        spec.kept_here,
        spec.context.estimate_bytes_per_token,
        spec.skills,
    )
    at = utc_text(deps.clock.now())
    return (
        _unsaved(RUN_STARTED, {"kept_here": spec.kept_here}, 1, at),
        _unsaved(MEMORY_SNAPSHOT, snapshot, 2, at),
    )


def _unsaved(kind: str, payload: JsonObject, seq: int, at: str) -> Event:
    return Event(
        session_id="",
        seq=seq,
        pos=seq,
        event_id="",
        type=kind,
        v=READ_VERSION[kind],
        payload=payload,
        at=at,
        run_id=None,
        step=None,
        duration_ms=None,
        cause=None,
    )
