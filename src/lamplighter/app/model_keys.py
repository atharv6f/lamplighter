"""The model providers' API keys, one for each provider, by its name.

A provider has one name for all of these: the `adapter` of its models in
the settings, its key's item in the Keychain, and its place here.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.app.config import Config
from lamplighter.app.model_settings import PROVIDERS
from lamplighter.core import Held
from lamplighter.ports import KeyCheck, Secret

# The key held for each provider now, or None where there is none.
type ModelKeys = Mapping[str, Held[Secret | None]]


@dataclass(frozen=True)
class KeyChecks:
    """What asks each provider whether it takes a key, by the provider's name."""

    by_provider: Mapping[str, KeyCheck]


def held_keys(*keys: Secret | None) -> ModelKeys:
    """Hold the keys given, each under its own name, and none for the other providers.

    A None among them is a key that was looked for and is not there.
    """
    given = {key.name: key for key in keys if key is not None}
    return {name: Held(given.get(name)) for name in PROVIDERS}


def providers_of(config: Config) -> list[str]:
    """Give the providers the settings' models are at, each once."""
    named = {entry.profile.adapter for entry in config.models}
    return [name for name in PROVIDERS if name in named]


def provider_needed(config: Config) -> str | None:
    """Give the provider an ordinary run starts at, so it needs that key.

    None when it starts on this Mac. A paid model named only higher on the
    ladder, or on no route at all, is skipped while there is no key for it.
    """
    first = config.default_model()
    return None if first.profile.stays_on_mac else first.profile.adapter
