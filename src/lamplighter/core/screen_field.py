"""The line each of the service's screen servers is started with, or `off`. Pure.

The active config's screen is served on one port and the candidate's in
rollout on another. The service works the lines out again at each tick,
with this same function, and restarts only a server whose line changed.
"""

from typing import Literal

from lamplighter.core.screen_settings import (
    ACTIVE_PORT,
    CANDIDATE_PORT,
    ScreenSettings,
)

type Serving = Literal["active", "candidate"]
OFF = "off"


def field_line(
    serving: Serving, active: ScreenSettings | None, candidate: ScreenSettings | None
) -> str:
    """Give `PORT WEIGHTS ADAPTER CONCURRENCY` for the server, or `off`.

    `active` is the active config's `[screen]` and `candidate` the one of
    the candidate in rollout, each None when there is no such config. A
    screen that is off is not served. The candidate's server is off too
    when it would serve the base and adapter the active one serves, since
    a run finds its adapter on whichever port has it.
    """
    if serving == "active":
        return _line(ACTIVE_PORT, active)
    served_by_active = (
        candidate is not None
        and active is not None
        and active.enabled
        and _served(candidate) == _served(active)
    )
    return OFF if served_by_active else _line(CANDIDATE_PORT, candidate)


def _line(port: int, screen: ScreenSettings | None) -> str:
    if screen is None or not screen.enabled:
        return OFF
    weights, adapter = _served(screen)
    return f"{port} {weights} {adapter} {screen.concurrency}"


def _served(screen: ScreenSettings) -> tuple[str, str]:
    return screen.weights_sha256, screen.adapter_sha256
