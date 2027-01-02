"""Keeps each request inside its model's limit: plans it, then sends, trims or compacts.

It runs once the route step has kept the run's model. The plan is pure,
so a pass killed before any write changed nothing. Every blob a request
names is saved before the event that first lists it, so a kill leaves at
worst a blob that nothing names yet. Only a send calls the model for the
step. The other answers end the move, and the next pass plans again from
the log, so one pass makes at most one model call. A request that seems too
large is counted by its model first, which writes nothing.
"""

from collections.abc import Sequence

from lamplighter.core.context_build import Built, NamedText
from lamplighter.core.context_plan import (
    Compact,
    Count,
    Plan,
    PlanInput,
    Send,
    TooLarge,
    Trim,
    plan_context,
    plan_counted,
)
from lamplighter.core.count_request import count_request
from lamplighter.core.event_types import CONTEXT_TOO_LARGE, CONTEXT_TRIMMED
from lamplighter.core.live_path import live_path
from lamplighter.core.model_step import call_for_summary, call_model
from lamplighter.core.prompt_front import Front, texts_for
from lamplighter.core.prompt_limit import own_output, prompt_limit
from lamplighter.core.repair_context import repair_shown, shown_events
from lamplighter.core.route_table import NamedModel
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.core.session_front import after_a_switch, session_front
from lamplighter.ports import (
    BlobHandle,
    Event,
    Failure,
    JsonObject,
    ToolSpec,
    to_plain,
    utc_text,
)


async def context_step(
    session_id: str,
    view: RunView,
    events: Sequence[Event],
    tools: tuple[ToolSpec, ...],
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    """Plan the next request of the run's model, and do what the plan says.

    A send saves the text the request's history is shown under and the
    blobs the request names, and makes the step's call. A trim saves the
    blobs its stubs name, then `context_trimmed`. A compaction saves the
    text it is shown under and the blobs its request names, then makes the
    summary call. Too large saves `context_too_large`. Gives a store's failure, or
    the builder's, as it is. The front names the run's model and, with memory
    on, holds the session's memory index, so every plan counts the front that
    is sent. What a message you changed replaced is left out of all of it.
    """
    if view.route is None:
        raise ValueError("the context is planned only after the run chose a model")
    events = live_path(events)
    named = spec.model(view.route.model)
    output = own_output(named.profile, spec.model_max_output)
    limit = prompt_limit(named.profile.window, output, spec.context.max_prompt_tokens)
    front = front_of(tools, spec, named, events)
    try:
        repair = repair_shown(events)
    except ValueError:
        return _repair_unreadable()
    given = PlanInput(
        front,
        spec.context,
        named,
        limit,
        output,
        repair,
    )
    plan = await _plan(
        session_id, view, shown_events(events, repair), given, spec, deps
    )
    match plan:
        case Failure() | None:
            return plan
        case Send():
            blobs = await _sent_blobs(plan.built, events, deps)
            if isinstance(blobs, Failure):
                return blobs
            return await call_model(
                session_id, view, events, plan.built, blobs, spec, deps
            )
        case Trim():
            return await _trim(session_id, view, events, plan, deps)
        case Compact():
            blobs = await _sent_blobs(plan.request, events, deps)
            if isinstance(blobs, Failure):
                return blobs
            return await call_for_summary(session_id, view, plan, blobs, spec, deps)
        case TooLarge():
            return await _too_large(session_id, view, named.name, plan, deps)


async def _plan(
    session_id: str,
    view: RunView,
    events: Sequence[Event],
    given: PlanInput,
    spec: RunSpec,
    deps: Deps,
) -> Plan | Failure | None:
    # None when you asked for a stop, or a chat needs the model. The next
    # pass finds which.
    plan = plan_context(events, given)
    if not isinstance(plan, Count):
        return plan
    tokens = await count_request(session_id, view, plan.built, spec, deps)
    return None if tokens is None else plan_counted(events, given, plan, tokens)


async def _sent_blobs(
    built: Built, events: Sequence[Event], deps: Deps
) -> tuple[BlobHandle, ...] | Failure:
    # A request sent to a model lists the text it is shown under first, so
    # the request can be built again from the log, then its named texts. A
    # trim sends nothing, so it saves only what its stubs name.
    shown = await _shown_blob(built.shown, events, deps)
    named = await _saved_blobs(built.named, events, deps)
    return named if isinstance(named, Failure) else (*shown, *named)


async def _shown_blob(
    shown: NamedText, events: Sequence[Event], deps: Deps
) -> tuple[BlobHandle, ...]:
    # No run reads this text back: it is kept so the app can show the
    # request again. So a store that fails to save it costs only that, and
    # the request is sent and lists nothing for it, as a tool result whose
    # full text could not be saved is kept with no handle. Saving the same
    # bytes again after a kill writes the same blob.
    if shown.handle.sha256 in _listed(events):
        return ()
    saved = await deps.blobs.put(shown.text.encode("utf-8"), shown.handle.media_type)
    if isinstance(saved, Failure):
        return ()
    if saved != shown.handle:
        raise ValueError("the blob store gave another handle for the same text")
    return (saved,)


def front_of(
    tools: tuple[ToolSpec, ...],
    spec: RunSpec,
    model: NamedModel,
    events: Sequence[Event],
) -> Front:
    """Give the tools and system texts `model` is sent in the session of `events`."""
    # With memory on, the front holds the session's memory index, the same
    # one for every run of the session. It comes after the texts all sessions
    # share, so other sessions on this model start with the same texts.
    front = Front(tools, texts_for(spec.system_texts, model))
    if spec.memory is not None:
        front = session_front(front, events)
    return after_a_switch(front, events, model)


async def _trim(
    session_id: str, view: RunView, events: Sequence[Event], plan: Trim, deps: Deps
) -> Failure | None:
    blobs = await _saved_blobs(plan.built.named, events, deps)
    if isinstance(blobs, Failure):
        return blobs
    payload: JsonObject = {
        "upto": plan.upto,
        "blobs": [to_plain(handle) for handle in blobs],
    }
    return await _append(session_id, view, CONTEXT_TRIMMED, payload, deps)


async def _too_large(
    session_id: str, view: RunView, model_name: str, plan: TooLarge, deps: Deps
) -> Failure | None:
    payload: JsonObject = {
        "model_name": model_name,
        "estimate": plan.estimate,
        "limit": plan.limit,
    }
    return await _append(session_id, view, CONTEXT_TOO_LARGE, payload, deps)


async def _append(
    session_id: str, view: RunView, kind: str, payload: JsonObject, deps: Deps
) -> Failure | None:
    event = in_run(view, utc_text(deps.clock.now()), kind, payload)
    saved = await deps.log.append(session_id, (event,), view.last_seq)
    return saved if isinstance(saved, Failure) else None


async def _saved_blobs(
    named: Sequence[NamedText], events: Sequence[Event], deps: Deps
) -> tuple[BlobHandle, ...] | Failure:
    """Save each named text no earlier event listed, and give their handles.

    A text an earlier event listed was saved before that event, and the
    sweep keeps it while that event stays. A text that is already there,
    from a pass a kill cut short, is not written again.
    """
    listed = _listed(events)
    new: list[BlobHandle] = []
    for text in named:
        if text.handle.sha256 in listed:
            continue
        there = await deps.blobs.exists(text.handle)
        if isinstance(there, Failure):
            return there
        if not there:
            saved = await deps.blobs.put(
                text.text.encode("utf-8"), text.handle.media_type
            )
            if isinstance(saved, Failure):
                return saved
            if saved != text.handle:
                raise ValueError("the blob store gave another handle for the same text")
        new.append(text.handle)
    return tuple(new)


def _listed(events: Sequence[Event]) -> frozenset[str]:
    # The hashes in the `blobs` of every event the context step saves, read
    # without trusting their shape: a field that is not a list of handles
    # lists nothing, and its blob is saved again, which changes nothing.
    found: set[str] = set()
    for event in events:
        blobs = event.payload.get("blobs")
        if not isinstance(blobs, list):
            continue
        for handle in blobs:
            if isinstance(handle, dict):
                sha256 = handle.get("sha256")
                if isinstance(sha256, str):
                    found.add(sha256)
    return frozenset(found)


def _repair_unreadable() -> Failure:
    # The repair's row is put only after the attempt's verdict and reply
    # are saved, so a log without them is broken, as a payload that does
    # not fit is.
    return Failure(
        kind="fatal",
        effect="none",
        message="The attempt a repair repairs is not whole in the log: its verdict,"
        " its evidence or its reply is missing.",
        source="context_step",
    )
