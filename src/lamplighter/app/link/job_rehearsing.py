"""What a rehearsal you ask for is given: the caps, this Mac's models, the lanes."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from lamplighter.core import CapsReached
from lamplighter.ports import Failure, HealthCheck


@dataclass(frozen=True)
class JobRehearsing:
    """What only the running service gives a rehearsal, as the reader runs nothing.

    `caps` gives the caps today has reached. `local_models` gives the
    health of each model of this Mac the config in use has, which a
    private job's rehearsal runs on, or None when no config is in use.
    `wake` wakes the workers, which carry the rehearsal on as any session.
    `stop` asks a session's run to stop, once its stop row is in the inbox.
    """

    caps: Callable[[], Awaitable[CapsReached | Failure]]
    local_models: Callable[[], Awaitable[Mapping[str, HealthCheck] | None | Failure]]
    wake: Callable[[], None]
    stop: Callable[[str], None]
