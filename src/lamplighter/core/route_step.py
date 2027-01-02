"""Chooses the run's model when it has none or a signal stands, and saves the choice."""

import asyncio
import logging
from collections.abc import Mapping, Sequence

from lamplighter.core.event_types import ROUTE_DECIDED
from lamplighter.core.model_choice import (
    Choice,
    Keep,
    ModelCall,
    NoModel,
    RouteState,
    Signal,
    allowed,
    choose,
    choose_repair,
    route_for,
)
from lamplighter.core.route_table import Route
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RouteFact, RunView
from lamplighter.ports import (
    MODEL_HEALTH_SECONDS,
    Failure,
    HealthCheck,
    JsonObject,
    ModelProfile,
    utc_text,
)

# The checks end by themselves within their promise, and say what they waited
# for. This much later is the backstop behind that.
_BACKSTOP_SECONDS = MODEL_HEALTH_SECONDS + 1.0
# What the log says of a check: words and numbers this repo wrote. The rest of
# a failure's detail can hold what a stranger on the port sent.
_LOGGED = (
    "health",
    "waited_for",
    "path",
    "status",
    "transport",
    "port_owner",
    "models",
)
# How long a look at the models waits when nothing is lost by a wrong "down",
# such as a list you look at.
QUICK_HEALTH_SECONDS = 2.0
_log = logging.getLogger(__name__)


def is_kept(view: RunView, spec: RunSpec) -> bool:
    """Say whether the run's calls must stay on this Mac.

    They must in a kept run, and in one asked to use only the model on
    this Mac.
    """
    return spec.kept_here or view.kept_here or view.on_this_mac


def _still_fits(
    chosen: RouteFact | None,
    route: Route,
    known: Mapping[str, ModelProfile],
    stays_on_mac: bool,
) -> RouteFact | None:
    # The run's choice, while it still fits. Keeping all work on this Mac,
    # switched on while a run works, moves the run to the route and the
    # models a kept run has. Switched off, it moves the run back to the
    # route of a run that is not kept here.
    if chosen is None or chosen.route_id != route.id:
        return None
    if stays_on_mac and not known[chosen.model].stays_on_mac:
        return None
    return chosen


def profiles(spec: RunSpec) -> Mapping[str, ModelProfile]:
    """Give each model's profile by its name."""
    return {entry.name: entry.profile for entry in spec.models}


def next_call_is_free(view: RunView, spec: RunSpec, kept_here: bool) -> bool:
    """Say whether the run's next call goes to a model on this Mac, which costs nothing.

    That is the model it runs on or, before its first choice, the one its
    route starts on: its attempt's for a repair, else the first. `kept_here`
    says the run must stay on this Mac, and then every call it makes is free.
    """
    if kept_here:
        return True
    route = route_for(spec.routes, kept_here)
    known = profiles(spec)
    kept = _still_fits(view.route, route, known, kept_here)
    if kept is not None:
        return known[kept.model].stays_on_mac
    before = view.repaired_choice if view.trigger == "repair" else None
    fits = before is not None and before.route_id == route.id
    start = before.position if before is not None and fits else 0
    return known[route.models[start]].stays_on_mac


async def route_step(
    session_id: str,
    view: RunView,
    spec: RunSpec,
    deps: Deps,
    given: Signal | None,
    free_only: bool = False,
) -> Choice | Keep | NoModel | Failure | None:
    """Give the model the run calls next, and save a new choice as `route_decided`.

    `given` is the signal of the move, from how the last reply would end
    the run. With a choice already made and no signal, the answer is Keep
    and nothing is asked. Otherwise the health of each model left on the
    ladder is asked, all at once, and a Choice is saved before it is given.
    A model `deps.models` has no client for counts as down, `no_client`,
    and a run kept on one is given NoModel.

    A repair's first choice follows from the attempt it repairs, and
    is saved even when it names the same model, so the log says why.

    While you keep all work on this Mac, the run is routed as a kept
    one is. A choice made before you switched it on or off that no longer
    fits, on another route or on a model whose calls leave this Mac, is
    made again from the start of the new route at the next model call.

    None is a stop of yours while the models were asked. Nothing is saved,
    and the next pass finds the stop.

    `free_only` says the day's money is used up, so no paid model is chosen.
    """
    signal = given or view.signal
    # Read once, so the route and the veto below agree.
    kept_here = is_kept(view, spec) or deps.keep_here()
    route = route_for(spec.routes, kept_here)
    known = profiles(spec)
    stays = kept_here or free_only
    kept = _still_fits(view.route, route, known, stays)
    if kept is not None and signal is None:
        # A run carried on by a process that built no client for its model,
        # such as one started with no key, cannot call it.
        if kept.model not in deps.models:
            return NoModel(kept.route_id, (kept.model,))
        return Keep()
    names = [name for _, name in allowed(route, known, stays)]
    asked = [name for name in names if name in deps.health]
    told = await _asked_until_stopped(session_id, deps, asked)
    if told is None:
        return None
    _log_down(told)
    answers = {
        name: "up" if answer is None else answer.kind for name, answer in told.items()
    }
    # A model this process built no client for, such as one on the API
    # when no key was read at its start, cannot answer this run.
    answers.update({name: "no_client" for name in names if name not in deps.models})
    call = ModelCall(
        kept_here,
        view.session_size,
        spec.model_max_output,
        spec.context.max_prompt_tokens,
        bool(view.images),
        free_only,
    )
    up = {name: answer == "up" for name, answer in answers.items()}
    if view.route is None and view.trigger == "repair":
        # A repair runs only under its first attempt's settings, so the place
        # the attempt chose names a place on the same ladder.
        answer = choose_repair(spec.routes, known, call, view.repaired_choice, up)
    else:
        # A run whose choice no longer fits starts again on its new route.
        position = None if kept is None else kept.position
        answer = choose(spec.routes, known, call, RouteState(position, signal, up))
    if not isinstance(answer, Choice):
        return answer
    payload: JsonObject = {
        "route_id": answer.route_id,
        "model": answer.model,
        "position": answer.position,
        "reason": answer.reason,
        "kept_here": kept_here,
        "size": call.size,
        "health": {name: answers.get(name, "not_asked") for name in route.models},
    }
    event = in_run(view, utc_text(deps.clock.now()), ROUTE_DECIDED, payload)
    saved = await deps.log.append(session_id, (event,), view.last_seq)
    return saved if isinstance(saved, Failure) else answer


async def _asked_until_stopped(
    session_id: str, deps: Deps, names: Sequence[str]
) -> dict[str, Failure | None] | None:
    # None is a stop. The checks can wait for seconds on a busy Mac, and a
    # stop doesn't wait with them. They end by themselves in time, so this
    # needs no time limit of its own.
    stop = deps.running.signal_for(session_id)
    if stop.known():
        return None
    if not names:
        return {}
    asked = asyncio.ensure_future(ask_health(deps.health, names, _BACKSTOP_SECONDS))
    stopped = asyncio.ensure_future(stop.wait())
    try:
        await asyncio.wait({asked, stopped}, return_when=asyncio.FIRST_COMPLETED)
        return asked.result() if asked.done() else None
    finally:
        asked.cancel()
        stopped.cancel()
        await asyncio.gather(asked, stopped, return_exceptions=True)


def _log_down(told: Mapping[str, Failure | None]) -> None:
    # The run saves only the kind. Which part of the check failed is said
    # here, to tell a Mac that was busy from a model that is gone.
    for name, answer in told.items():
        if answer is not None:
            known = {key: answer.detail[key] for key in _LOGGED if key in answer.detail}
            _log.warning("The model %s counts as down: %s %s", name, answer.kind, known)


async def ask_health(
    checks: Mapping[str, HealthCheck], names: Sequence[str], seconds: float
) -> dict[str, Failure | None]:
    """Ask each named check at once, and give each one's answer.

    A check that has not answered within `seconds` is stopped, and its
    answer is `unavailable`. No check is left running after this returns.
    """
    tasks = {name: asyncio.create_task(checks[name].health()) for name in names}
    late: list[asyncio.Task[Failure | None]] = []
    try:
        if tasks:
            await asyncio.wait(tasks.values(), timeout=seconds)
    finally:
        # Also when a stop cancels the wait.
        late = [task for task in tasks.values() if not task.done()]
        for task in late:
            task.cancel()
        await asyncio.gather(*late, return_exceptions=True)
    too_late = Failure(
        kind="unavailable",
        effect="none",
        message=f"The health check did not answer within {seconds:g} seconds.",
        source="route_step",
        detail={"health": "no answer in time"},
    )
    return {
        name: too_late if task in late else task.result()
        for name, task in tasks.items()
    }
