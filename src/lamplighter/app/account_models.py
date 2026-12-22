"""The models of the accounts you added, and a try of one nobody has listed.

The models of a provider on the list come from the list. An account added by
its address is asked for its models, and says little more than their names.
So before one of those is used it is given one small job with a tool, which
every chat here needs.

Your ChatGPT plan is asked for its models too, since they are not the same for
every plan.
"""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from lamplighter.adapters.responses import CHATGPT
from lamplighter.app.accounts import Account, is_by_address
from lamplighter.app.config_record import MOVING_ALIAS
from lamplighter.app.model_catalog import CatalogModel, hosted_entry, model_catalog
from lamplighter.app.model_keys import KeyChecks, ModelKeys
from lamplighter.app.model_settings import read_models
from lamplighter.app.other_providers import other_providers
from lamplighter.app.secret_change import stands_for_none
from lamplighter.app.window_share import LEAST_WINDOW, reply_share
from lamplighter.core import fold_reply
from lamplighter.ports import (
    ErrorEvent,
    Failure,
    Message,
    ModelClient,
    ModelList,
    ModelProfile,
    ModelRequest,
    OfferedModel,
    Secret,
    TextPart,
    ToolCallPart,
    ToolSpec,
)

# Your ChatGPT plan among the accounts. Nothing is sent to it by this address:
# its own client knows where it is.
PLAN = Account(CHATGPT.name, CHATGPT.label, CHATGPT.base_url)
# The models page waits for this, so an account that is away is given up soon.
_WAIT_S = 3.0
# What a model is taken to have when nothing says. Too small only makes a
# long chat be summed up sooner; too large makes it fail.
_WINDOW = 32_768
_MOST_OUTPUT = 8_192
# The app waits 30 seconds for any answer.
_TRY_MS = 20_000
_TRY = ModelRequest(
    system=(),
    messages=(Message("user", (TextPart("Look up the time in Lisbon."),)),),
    tools=(
        ToolSpec(
            name="look_up_time",
            description="Give the time in a city. Use it for any question of time.",
            arguments_schema={
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
            },
        ),
    ),
    max_output=2_000,
    cache_hints=(),
    deadline_ms=_TRY_MS,
    retries=0,
)


@dataclass(frozen=True)
class HostedClients:
    """What builds the client of a hosted model, reading its key from those given."""

    client: Callable[[ModelProfile, ModelKeys], ModelClient]


class AccountModels:
    """Gives the models of each account you added, and tries one."""

    def __init__(
        self, keys: ModelKeys, checks: KeyChecks, clients: HostedClients
    ) -> None:
        """Take the keys held now, and what asks an account."""
        self._keys = keys
        self._checks = checks
        self._clients = clients
        # What each account said last, with the key and the address it was
        # asked with. A new key or a new address is asked again.
        self._said: dict[Account, tuple[Secret, tuple[CatalogModel, ...]]] = {}

    def accounts(self) -> list[Account]:
        """Give your ChatGPT plan, then the accounts you added.

        Each is given with a key held for it or not. A key its provider
        refused is not held, and the account stays listed so you can put
        another.
        """
        found = [self._keys.account(name) for name in list(self._keys.addresses)]
        return [PLAN, *[account for account in found if account is not None]]

    def is_keyless(self, account: str) -> bool:
        """Say whether the account of this name was added without a key."""
        return stands_for_none(self._keys[account].get())

    async def models(self, account: Account) -> tuple[CatalogModel, ...]:
        """Give the models the account offers, or none while it does not say."""
        known = other_providers().get(account.name)
        if known is not None:
            return known.models()
        key = self._keys[account.name].get()
        if key is None:
            return ()
        said = self._said.get(account)
        if said is not None and said[0] is key:
            return said[1]
        try:
            async with asyncio.timeout(_WAIT_S):
                offered = await self._listing(account).offered(key)
        except TimeoutError:
            return ()
        if isinstance(offered, Failure):
            return ()
        models = _read(offered)
        self._said[account] = (key, models)
        return models

    def _listing(self, account: Account) -> ModelList:
        if account != PLAN:
            return self._checks.at_account(account)
        assert self._keys.plan is not None, "a sign-in is held only with its plan"
        return self._keys.plan

    async def tried(self, account: Account, model: CatalogModel) -> str | None:
        """Say why a chat could not use the model, or None when it could.

        A model of the list is not tried: the list says that it uses tools.
        Nor is one of your ChatGPT plan: all of OpenAI's do.
        """
        if not is_by_address(account.name):
            return None
        if model.window < LEAST_WINDOW:
            return f"{model.label}'s context window is too small."
        [entry] = read_models([hosted_entry(account.name, model, "tried")])
        client = self._clients.client(entry.profile, self._keys)
        reply = fold_reply([event async for event in client.stream(_TRY)])
        if isinstance(reply.end, ErrorEvent):
            return reply.end.failure.message
        calls = [part for part in reply.message.parts if isinstance(part, ToolCallPart)]
        if any(call.arguments is not None for call in calls):
            return None
        return f"{model.label} can't use tools."


def _read(offered: Sequence[OfferedModel]) -> tuple[CatalogModel, ...]:
    # The settings refuse a name that moves on to a newer model by itself.
    kept = [model for model in offered if not model.id.endswith(MOVING_ALIAS)]
    known = {
        model.id.rsplit("/", 1)[-1]: model
        for provider in model_catalog()
        for model in provider.models
    }
    return tuple(_model(one, known.get(one.id.rsplit("/", 1)[-1])) for one in kept)


def _model(offered: OfferedModel, known: CatalogModel | None) -> CatalogModel:
    """Give a model with what the account says of it, then what the list says.

    Its price is the account's own, which nothing here knows.
    """
    window = offered.window or (known.window if known else _WINDOW)
    most = known.max_output if known else _MOST_OUTPUT
    said = offered.images
    return CatalogModel(
        id=offered.id,
        label=known.label if known else offered.label or offered.id,
        window=window,
        max_output=reply_share(window, min(most, max(1, window // 2))),
        images=bool(known and known.images) if said is None else said,
        prices=None,
    )
