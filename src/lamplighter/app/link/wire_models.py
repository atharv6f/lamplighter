"""The wire of the models: what the models page reads of the running service."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime

from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import HealthCheck


@dataclass(frozen=True)
class ModelsParts:
    """What the service knows of its models beside the settings.

    `health()` checks each model on this Mac, by its name, that runs may
    call now. One being downloaded passes. `down` gives each of those that
    has not answered for a while, with since when. `has_key` says whether
    the service holds a provider's key now, by the provider's name. It
    gives None where no key was looked for. `not_fetched` names the models
    whose weights are not on this Mac.
    """

    health: Callable[[], Mapping[str, HealthCheck]]
    down: Callable[[], Mapping[str, datetime]]
    has_key: Callable[[str], bool | None]
    not_fetched: Callable[[], frozenset[str]] = frozenset


def wire_models(sources: WireSources) -> ModelsParts:
    """Give the models' parts in the running service, or in the reader.

    The reader asks no model on this Mac how it is and reads no Keychain,
    as the service is stopped, so it gives their empty forms: no readings,
    none down, and the key not known.
    """
    service = sources.service
    if service is None:
        return ModelsParts(health=dict, down=lambda: {}, has_key=lambda _: None)
    keys = service.parts.held.keys
    return ModelsParts(
        health=service.model_health,
        down=service.models_down,
        has_key=lambda provider: keys[provider].get() is not None,
        not_fetched=service.parts.not_fetched,
    )
