"""The model providers' API keys, one for each provider, by its name.

A provider has one name for all of these: the `adapter` of its models in
the settings, its key's item in the Keychain, and its place here.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from lamplighter.adapters.chatgpt import ChatGptPlan
from lamplighter.app.accounts import Account, account_of
from lamplighter.app.config import Config
from lamplighter.app.model_settings import PROVIDERS
from lamplighter.core import Held
from lamplighter.ports import KeyCheck, ModelList, Secret


class ModelKeys:
    """The key held for each provider now, or None where there is none.

    `addresses` says where each account you added is, by its name. It is
    the one place a key of such an account is sent to, and it changes when
    you add one or take one out. `plan` keeps the sign-in to your ChatGPT
    plan good, which is held here as a key is, or is None where nothing here
    may call its models.
    """

    def __init__(
        self, given: Mapping[str, Secret], addresses: Mapping[str, str]
    ) -> None:
        """Hold the keys `given`, each by its provider's name."""
        names = (*PROVIDERS, *addresses)
        self._held = {name: Held(given.get(name)) for name in names}
        self.addresses = dict(addresses)
        self.plan: ChatGptPlan | None = None

    def __getitem__(self, name: str) -> Held[Secret | None]:
        """Give the holder of a provider's key.

        A provider that has none yet gets one, so a model the settings name
        works as soon as its account is added.
        """
        return self._held.setdefault(name, Held(None))

    def items(self) -> list[tuple[str, Held[Secret | None]]]:
        """Give each provider's name with the holder of its key."""
        return list(self._held.items())

    def account(self, name: str) -> Account | None:
        """Give the account you added under this name, or None."""
        address = self.addresses.get(name)
        return None if address is None else account_of(name, address)


class AccountCheck(KeyCheck, ModelList, Protocol):
    """What can be asked of an account you added: its key, and its models."""


@dataclass(frozen=True)
class KeyChecks:
    """What asks each provider whether it takes a key.

    `by_provider` has the providers with a place of their own, and
    `at_account` gives what asks one of the accounts you added.
    """

    by_provider: Mapping[str, KeyCheck]
    at_account: Callable[[Account], AccountCheck]


def held_keys(
    *keys: Secret | None, addresses: Mapping[str, str] | None = None
) -> ModelKeys:
    """Hold the keys given, each under its own name, and none for the other providers.

    A None among them is a key that was looked for and is not there.
    """
    given = {key.name: key for key in keys if key is not None}
    return ModelKeys(given, addresses or {})


def providers_of(config: Config) -> list[str]:
    """Give the providers the settings' models are at, each once, yours last."""
    hosted = [e.profile.adapter for e in config.models if not e.profile.stays_on_mac]
    own = [name for name in PROVIDERS if name in hosted]
    return [*own, *dict.fromkeys(name for name in hosted if name not in PROVIDERS)]


def provider_needed(config: Config) -> str | None:
    """Give the provider an ordinary run starts at, so it needs that key.

    None when it starts on this Mac. A paid model named only higher on the
    ladder, or on no route at all, is skipped while there is no key for it.
    """
    first = config.default_model()
    return None if first.profile.stays_on_mac else first.profile.adapter
