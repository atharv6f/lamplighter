"""The Keychain secrets the service reads, each held so a new one can be put."""

from dataclasses import dataclass

from lamplighter.app.model_keys import ModelKeys
from lamplighter.core import Held
from lamplighter.ports import Secret


@dataclass(frozen=True)
class HeldSecrets:
    """The model keys, the bot's token and the heartbeat's URL, as they are now.

    Each holds None when the Keychain had none at the start. A new value
    put in one is taken up where it is read: `keys` at each model request,
    `ping_url` at each heartbeat ping, and `bot_token` when the Telegram
    channel starts. A provider's models are chosen by no run while
    `keys` holds none for it. The ping that was off at the start, as its
    secret was missing, stays off until a restart.
    A value put must have passed the same form checks as one read at start.
    """

    keys: ModelKeys
    bot_token: Held[Secret | None]
    ping_url: Held[Secret | None]
