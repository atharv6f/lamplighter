"""The Keychain secrets the service reads, each held so a new one can be put."""

from dataclasses import dataclass

from lamplighter.core import Held
from lamplighter.ports import Secret


@dataclass(frozen=True)
class HeldSecrets:
    """The model key, the bot's token and the heartbeat's URL, as they are now.

    Each holds None when the Keychain had none at the start. A new value
    put in one is taken up where it is read: `key` at each build of a
    config's models, `bot_token` when the Telegram channel starts, and
    `ping_url` only at the service's start, when the heartbeat ping is made.
    """

    key: Held[Secret | None]
    bot_token: Held[Secret | None]
    ping_url: Held[Secret | None]
