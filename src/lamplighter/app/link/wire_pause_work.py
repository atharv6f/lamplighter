"""The wire of pausing all work: how the service's workers are told."""

from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.app.link.own_parts import WireSources


@dataclass(frozen=True)
class PauseWorkParts:
    """`changed` tells the workers that you paused all work, or let it go on."""

    changed: Callable[[], None]


def wire_pause_work(sources: WireSources) -> PauseWorkParts | None:
    """Give the part in the running service, where acts are taken."""
    service = sources.service
    return None if service is None else PauseWorkParts(service.pause_changed)
