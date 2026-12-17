"""The wire of the models: what the models page reads of the running service."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime

from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import HealthCheck


@dataclass(frozen=True)
class ModelsParts:
    """What the service knows of its models beside the settings.

    `health` checks each model on this Mac, by its name, of the config the
    service started on. `down` gives each of those that has not answered
    for a while, with since when. `has_key` says the paid model's key was
    read at the start: the paid model's client of this process is built
    with it, so a key added since is used only after a restart. None where
    no service runs, as in the reader.
    """

    health: Mapping[str, HealthCheck]
    down: Callable[[], Mapping[str, datetime]]
    has_key: bool | None


def wire_models(sources: WireSources) -> ModelsParts | None:
    """Give the models' parts in the running service, and none in the reader."""
    service = sources.service
    if service is None:
        return None
    return ModelsParts(
        health=service.model_health,
        down=service.models_down,
        has_key=service.parts.has_key,
    )
