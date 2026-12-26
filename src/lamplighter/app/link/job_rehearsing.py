"""What a rehearsal you ask for is given: the caps, this Mac's models, the lanes."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from lamplighter.core import CapsReached
from lamplighter.ports import Failure, HealthCheck
from lamplighter.ports.owner_link import Refusal, refusal


@dataclass(frozen=True)
class JobRehearsing:
    """What only the running service gives a rehearsal, as the reader runs nothing.

    `caps` gives the caps today has reached. `local_models` gives the
    health of each model of this Mac the config in use has, which a
    private job's rehearsal runs on, or None when no config is in use.
    `skills` gives the names of the skills in use there, or None the same way.
    `wake` wakes the workers, which carry the rehearsal on as any session.
    `stop` asks a session's run to stop, once its stop row is in the inbox.
    """

    caps: Callable[[], Awaitable[CapsReached | Failure]]
    local_models: Callable[[], Awaitable[Mapping[str, HealthCheck] | None | Failure]]
    skills: Callable[[], Awaitable[frozenset[str] | None | Failure]]
    wake: Callable[[], None]
    stop: Callable[[str], None]


CAP_REACHED = (
    "Half of today's limit on spend is used, and a rehearsal never takes the money"
    " of today's real runs. Try again tomorrow, or raise the limit."
)


async def cap_reached(rehearsing: JobRehearsing) -> Refusal | Failure | None:
    """Refuse a rehearsal once half the day's dollars cap is spent: it ends at once."""
    reached = await rehearsing.caps()
    if isinstance(reached, Failure):
        return reached
    if reached.half_spent or reached.micro_dollars is not None:
        return refusal("cap_reached", CAP_REACHED)
    return None


async def no_local_model(rehearsing: JobRehearsing, down: str) -> Refusal | None:
    """Refuse a private rehearsal with `down` when no model of this Mac is up.

    A private one runs only on a model of this Mac, so it would end
    before its first step.
    """
    checks = await rehearsing.local_models()
    if checks is None or isinstance(checks, Failure):
        # No config is in use, or its models could not be read, so no
        # model of this Mac is known to be up.
        return refusal("local_model_down", down)
    for check in checks.values():
        if await check.health() is None:
            return None
    return refusal("local_model_down", down)
