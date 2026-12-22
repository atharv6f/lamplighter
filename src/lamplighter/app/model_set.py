"""The model clients of one settings file, by name, and how to close them."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from lamplighter.ports import HealthCheck, ModelClient, Screen


@dataclass(frozen=True)
class ModelSet:
    """A client for each model entry, and the health checks of those on this Mac.

    `clients` holds a hosted model only while there is a key to call it with.
    `close` closes every HTTP client the set holds open. `screen` is the
    screen of the settings when it is on, and None when it is off, and
    `screen_health` its health check.
    """

    clients: Mapping[str, ModelClient]
    health: Mapping[str, HealthCheck]
    close: Callable[[], Awaitable[None]]
    screen: Screen | None = None
    screen_health: HealthCheck | None = None
