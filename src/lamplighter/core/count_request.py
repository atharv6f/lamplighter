"""Asks the run's model how many tokens the step's request takes."""

from lamplighter.core.context_build import Built
from lamplighter.core.interruptible import CutShort, Finished, NotStarted, interruptible
from lamplighter.core.limits import time_left_ms
from lamplighter.core.prompt_limit import own_output
from lamplighter.core.right_of_way import call_signal
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.core.token_estimate import Rate, tokens_at
from lamplighter.ports import Failure


async def count_request(
    session_id: str, view: RunView, built: Built, spec: RunSpec, deps: Deps
) -> int | None:
    """Give the run's model's own count of the step's request, or None when cut.

    It is cut by your stop, or by a chat that needs the model: the next pass
    finds which.

    The most that the count can be out by is added to it. A model that
    can't count, or gives no count in time, leaves the request's estimate.
    Nothing is saved, so a pass killed here only counts again.
    """
    if view.route is None:
        raise ValueError("a model is asked only after the run chose one")
    named = spec.model(view.route.model)
    deadline_ms = min(spec.model_deadline_ms, time_left_ms(view, spec))
    output = own_output(named.profile, spec.model_max_output)
    request = built.request(output, deadline_ms, retries=0)
    raced = await interruptible(
        deps.models[named.name].count_tokens(request),
        call_signal(
            deps.running.signal_for(session_id), deps.way, named.profile.stays_on_mac
        ),
        deps.clock,
        allowance_s=(deadline_ms + spec.cancel_bound_ms) / 1000,
        bound_s=spec.cancel_bound_ms / 1000,
    )
    match raced:
        case NotStarted() | CutShort(reason="stop"):
            return None
        case CutShort():
            return built.estimate
        case Finished():
            counted = raced.value
    if isinstance(counted, Failure):
        return built.estimate
    return tokens_at(Rate(1_000 + named.profile.count_error_permille, 1_000), counted)
