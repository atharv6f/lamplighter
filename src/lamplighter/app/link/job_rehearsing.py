"""What a rehearsal you ask for is given: the caps, this Mac's models, the lanes."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.free_run import begins_free
from lamplighter.core import QUICK_HEALTH_SECONDS, CapsReached, ask_health
from lamplighter.ports import Failure, HealthCheck, ModelProfile
from lamplighter.ports.owner_link import Refusal, refusal


@dataclass(frozen=True)
class JobRehearsing:
    """What only the running service gives a rehearsal, as the reader runs nothing.

    `caps` gives the caps today has reached. `local_models` gives the
    health of each model that a rehearsal kept on this Mac may call on the
    config in use, or None when no config is in use. It is given the job's own
    model, or None for your main one.
    `skills` gives the names of the skills in use there that a run kept on this Mac
    can load, or any other run, as it is told, or None the same way,
    and `profiles` what each model of that config can do.
    `wake` wakes the workers, which carry the rehearsal on as any session.
    `stop` asks a session's run to stop, once its stop row is in the inbox.
    """

    caps: Callable[[], Awaitable[CapsReached | Failure]]
    local_models: Callable[
        [str | None], Awaitable[Mapping[str, HealthCheck] | None | Failure]
    ]
    skills: Callable[[bool], Awaitable[frozenset[str] | None | Failure]]
    profiles: Callable[[], Awaitable[Mapping[str, ModelProfile] | None | Failure]]
    wake: Callable[[], None]
    stop: Callable[[str], None]


CAP_REACHED = (
    "Half of today's limit on spend is used, and a rehearsal never takes the money"
    " of today's real runs. Try again tomorrow, or raise the limit."
)


async def cap_reached(
    context: LinkContext,
    rehearsing: JobRehearsing,
    kept_here: bool,
    own_model: str | None,
) -> Refusal | Failure | None:
    """Refuse a rehearsal once half the day's dollars cap is spent: it ends at once.

    One that begins on a model on this Mac costs nothing, so it is not refused.
    `own_model` is the job's own, which it begins on in place of the main one.
    """
    reached = await rehearsing.caps()
    if isinstance(reached, Failure):
        return reached
    if not reached.half_spent:
        return None
    free = await begins_free(context, kept_here, own_model)
    if isinstance(free, Failure):
        return free
    return None if free else refusal("cap_reached", CAP_REACHED)


async def no_local_model(
    rehearsing: JobRehearsing, own_model: str | None, down: str
) -> Refusal | None:
    """Refuse a rehearsal kept here with `down` when no model it may call is up.

    It would end before its first step. `own_model` is the job's own.
    """
    checks = await rehearsing.local_models(own_model)
    if checks is None or isinstance(checks, Failure):
        # No config is in use, or its models could not be read, so no
        # model of this Mac is known to be up.
        return refusal("local_model_down", down)
    # Asked while other acts of yours wait, a stop among them, so quickly.
    told = await ask_health(checks, list(checks), QUICK_HEALTH_SECONDS)
    if None in told.values():
        return None
    return refusal("local_model_down", down)
