"""The wire of the models: what the models page reads of the running service."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime

from lamplighter.app.account_models import AccountModels, HostedClients
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.local_models import without_file
from lamplighter.app.model_downloads import ModelHub
from lamplighter.app.model_keys import KeyChecks
from lamplighter.ports import HealthCheck


@dataclass(frozen=True)
class ModelsParts:
    """What the service knows of its models beside the settings.

    `health()` checks each model on this Mac, by its name, that runs may
    call now. One being downloaded passes. `down` gives each of those that
    has not answered for a while, with since when. `has_key` says whether
    the service holds a provider's key now, by the provider's name. It
    gives None where no key was looked for. `not_fetched` names the models
    whose weights are not on this Mac, and `without_file` those whose file
    is gone, as after you deleted it. `coming` gives the models being
    downloaded, by the name their servers know. `accounts` gives the
    accounts you added and their models, or is None where no key was looked
    for.
    """

    health: Callable[[], Mapping[str, HealthCheck]]
    down: Callable[[], Mapping[str, datetime]]
    has_key: Callable[[str], bool | None]
    not_fetched: Callable[[], frozenset[str]] = frozenset
    without_file: Callable[[], frozenset[str]] = frozenset
    coming: Callable[[], frozenset[str]] = frozenset
    accounts: AccountModels | None = None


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
    servers_now = service.parts.servers_now
    hub = sources.built.find(ModelHub)

    def deleted() -> frozenset[str]:
        downloads = () if hub is None else hub.downloads.all()
        paths = frozenset(download.name for download in downloads)
        return without_file(servers_now(), paths)

    return ModelsParts(
        health=service.model_health,
        down=service.models_down,
        has_key=lambda provider: keys[provider].get() is not None,
        not_fetched=service.parts.not_fetched,
        without_file=deleted,
        coming=service.parts.coming,
        accounts=AccountModels(
            keys, sources.built.get(KeyChecks), sources.built.get(HostedClients)
        ),
    )
