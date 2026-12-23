"""A made-up account at a provider: the keys it takes and the models it offers."""

from collections.abc import Collection, Sequence

from lamplighter.adapters import FakeKeyCheck, FakeModelList
from lamplighter.app.account_models import HostedClients
from lamplighter.app.accounts import Account
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.model_keys import KeyChecks, ModelKeys
from lamplighter.ports import (
    Failure,
    KeyCheck,
    ModelClient,
    ModelProfile,
    OfferedModel,
    Secret,
)


class MadeUpAccount:
    """Asked as an account you added is: whether a key works, and for its models."""

    def __init__(self, good: str, models: Sequence[OfferedModel] = ()) -> None:
        """Take the key it takes and the models it offers."""
        self.keys = FakeKeyCheck([good])
        self.listed = FakeModelList(good, models)
        self.asked = 0

    async def check(self, key: Secret) -> Failure | None:
        """Say whether the key is the good one."""
        return await self.keys.check(key)

    async def offered(self, key: Secret) -> tuple[OfferedModel, ...] | Failure:
        """Give the models, and count how often they were asked for."""
        self.asked += 1
        return await self.listed.offered(key)


def no_account(account: Account) -> MadeUpAccount:
    """Refuse to be asked of any account: a test that adds none."""
    raise AssertionError(f"no account was added, and {account.name} was asked for")


def no_checks(names: Collection[str] = ()) -> KeyChecks:
    """Give checks that know the providers named, each taking no key at all."""
    checks: dict[str, KeyCheck] = {name: FakeKeyCheck([]) for name in names}
    return KeyChecks(checks, no_account)


def no_providers() -> OwnParts:
    """Give what the service's wiring needs for a test that asks no provider."""
    return OwnParts([no_checks(), HostedClients(no_client)])


def no_client(profile: ModelProfile, keys: ModelKeys) -> ModelClient:
    """Refuse to build a client: a test that tries no model."""
    del keys
    raise AssertionError(f"no model is tried, and {profile.model} was")
