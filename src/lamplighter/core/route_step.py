"""Chooses the run's model when it has none or a signal stands, and saves the choice."""

import asyncio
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
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.ports import Failure, HealthCheck, JsonObject, ModelProfile, utc_text

# The loop's own bound on all the health checks of one step. Each check
# promises an answer within two seconds; this is the backstop behind that.
_HEALTH_SECONDS = 2.0
_LATE = Failure(
    kind="unavailable",
    effect="none",
    message="The health check did not answer within two seconds.",
    source="route_step",
)


def is_private(view: RunView, spec: RunSpec) -> bool:
    """Say whether the run's calls must stay on this Mac.

    They must in a private session, and in a run asked to use only the
    model on this Mac.
    """
    return spec.private or view.session_private or view.on_this_mac


def profiles(spec: RunSpec) -> Mapping[str, ModelProfile]:
    """Give each model's profile by its name."""
    return {entry.name: entry.profile for entry in spec.models}


async def route_step(
    session_id: str,
    view: RunView,
    spec: RunSpec,
    deps: Deps,
    given: Signal | None,
) -> Choice | Keep | NoModel | Failure:
    """Give the model the run calls next, and save a new choice as `route_decided`.

    `given` is the signal of the move, from how the last reply would end
    the run. With a choice already made and no signal, the answer is Keep
    and nothing is asked. Otherwise the health of each model left on the
    ladder is asked, all at once, and a Choice is saved before it is given.
    A model `deps.models` has no client for counts as down, `no_client`,
    and a run kept on one is given NoModel.

    A repair's first choice moves one up from the attempt it repairs, and
    is saved even when it names the same model, so the log says why.
    """
    signal = given or view.signal
    if view.route is not None and signal is None:
        # A run carried on by a process that built no client for its model,
        # such as one started with no key, cannot call it.
        if view.route.model not in deps.models:
            return NoModel(view.route.route_id, (view.route.model,))
        return Keep()
    private = is_private(view, spec)
    route = route_for(spec.routes, private)
    known = profiles(spec)
    names = [name for _, name in allowed(route, known, private)]
    asked = [name for name in names if name in deps.health]
    answers = {
        name: "up" if answer is None else answer.kind
        for name, answer in (await ask_health(deps.health, asked)).items()
    }
    # A model this process built no client for, such as one on the API
    # when no key was read at its start, cannot answer this run.
    answers.update({name: "no_client" for name in names if name not in deps.models})
    call = ModelCall(
        private,
        view.session_size,
        spec.model_max_output,
        spec.context.max_prompt_tokens,
    )
    up = {name: answer == "up" for name, answer in answers.items()}
    if view.route is None and view.trigger == "repair":
        # A failed check moves the job's next attempt one model up. A
        # repair runs only under its first attempt's settings, so the place
        # the attempt chose names a place on the same ladder.
        answer = choose_repair(spec.routes, known, call, view.repaired_choice, up)
    else:
        position = None if view.route is None else view.route.position
        answer = choose(spec.routes, known, call, RouteState(position, signal, up))
    if not isinstance(answer, Choice):
        return answer
    payload: JsonObject = {
        "route_id": answer.route_id,
        "model": answer.model,
        "position": answer.position,
        "reason": answer.reason,
        "private": private,
        "size": call.size,
        "health": {name: answers.get(name, "not_asked") for name in route.models},
    }
    event = in_run(view, utc_text(deps.clock.now()), ROUTE_DECIDED, payload)
    saved = await deps.log.append(session_id, (event,), view.last_seq)
    return saved if isinstance(saved, Failure) else answer


async def ask_health(
    checks: Mapping[str, HealthCheck], names: Sequence[str]
) -> dict[str, Failure | None]:
    """Ask each named check at once, and give each one's answer.

    A check that has not answered within two seconds is stopped, and its
    answer is `unavailable`. No check is left running after this returns.
    """
    tasks = {name: asyncio.create_task(checks[name].health()) for name in names}
    if tasks:
        await asyncio.wait(tasks.values(), timeout=_HEALTH_SECONDS)
    late = [task for task in tasks.values() if not task.done()]
    for task in late:
        task.cancel()
    await asyncio.gather(*late, return_exceptions=True)
    return {
        name: _LATE if task in late else task.result() for name, task in tasks.items()
    }
