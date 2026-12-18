"""The phone while the service runs: the channel to it, and a pairing open now.

You open a pairing from the app. The service then reads the bot's
messages, through a channel that verifies no one when no phone is paired,
and the intake shows each message to the pairing first. The account that
sends the code is saved in the owner file, under the act lock, and a
channel for it takes the place of the one before, from the same place in
Telegram's queue.
"""

import asyncio
import dataclasses
import logging
from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.app.owner import Owner
from lamplighter.app.phone_line import PhoneLine
from lamplighter.app.phone_pairing import PAIRED_LINE, OpenPairing, Pairing
from lamplighter.core import Held
from lamplighter.ports import Clock, Failure, Inbound, Secret, utc_text

_log = logging.getLogger(__name__)
# Telegram gives no account the id 0, so a channel for it verifies no one:
# while no phone is paired, every message is only shown to the pairing.
NO_ONE = 0


@dataclass(frozen=True)
class PhoneParts:
    """What the phone's desk works with.

    `settings` holds your settings, the paired account among them, and
    `write` saves them in the owner file, forced to the drive. `lock` is
    the act lock, which a pairing's save takes as an act's does. `token`
    holds the bot's token. `channel_for(token, account)` makes a channel
    to that account. `changed` tells the link that the phone changed.
    """

    settings: Held[Owner]
    write: Callable[[Owner], Failure | None]
    lock: asyncio.Lock
    token: Held[Secret | None]
    channel_for: Callable[[Secret, int], TelegramChannel]
    clock: Clock
    changed: Callable[[], None]


class PhoneDesk:
    """The channel to your phone, the pairing open now, and how one ends."""

    def __init__(self, parts: PhoneParts, line: PhoneLine) -> None:
        """Work with `parts`, on the channel `line` holds."""
        self._parts = parts
        self.line = line
        self.pairing = OpenPairing(parts.clock)

    @property
    def lock(self) -> asyncio.Lock:
        """Give the act lock, which a pairing's save takes as an act does."""
        return self._parts.lock

    def paired_channel(self) -> TelegramChannel | None:
        """Give the channel to your paired phone, or None when none is paired.

        The channel that only waits for a pairing's code is no phone's, so
        nothing is sent through it.
        """
        if self._parts.settings.get().telegram_user_id is None:
            return None
        return self.line.channel

    def open_pairing(self, code: str, token: Secret) -> Pairing:
        """Open a pairing with `code`, reading the bot's messages with `token`.

        With no phone paired, a channel that verifies no one is put in for
        the pairing's time. A paired phone's channel reads on, and shows
        the code to the pairing as well.
        """
        pairing = self.pairing.open(code)
        channel = self.line.channel
        if channel is None:
            channel = self._parts.channel_for(token, NO_ONE)
            self.line.put(channel)
        channel.pairing_code = code
        self._parts.changed()
        return pairing

    async def code_sent(self, inbound: Inbound) -> bool | Failure:
        """Take the message when it is the open pairing's code, and pair its sender.

        Gives True for the code, False for any other message, or the owner
        file's failure, which ends the intake.
        """
        was = self.pairing.now()
        account = self.pairing.take(inbound)
        if account is None:
            if was is not None and self.pairing.now() is None:
                # Too many wrong codes ended it.
                self._code_forgotten()
                self._parts.changed()
            return False
        saved = await self._saved(account)
        if saved is not None:
            return saved
        await self._moved_to(account, inbound.native_id)
        return True

    def unpair(self) -> Failure | None:
        """Write your settings with no phone, and take out the phone's channel.

        Any pairing open now ends too. The caller holds the act lock: this
        is an act's write. Gives the owner file's failure, with nothing
        else changed.
        """
        parts = self._parts
        owner = dataclasses.replace(
            parts.settings.get(), telegram_user_id=None, phone_paired_at=None
        )
        failed = parts.write(owner)
        if failed is not None:
            return failed
        parts.settings.put(owner)
        self.pairing.close()
        if self.line.channel is not None:
            self.line.put(None)
        parts.changed()
        return None

    async def tick(self, at: float) -> None:
        """Take out the channel that only waited for a pairing's code, once it ended.

        Called at each of the service's ticks. The link reads the pairing's
        end itself, since every mark is worked out again at each tick.
        """
        del at
        if self.pairing.now() is not None:
            return
        self._code_forgotten()
        if self.paired_channel() is None and self.line.channel is not None:
            self.line.put(None)

    async def close(self) -> None:
        """Close every channel."""
        await self.line.close()

    async def _saved(self, account: int) -> Failure | None:
        # Under the act lock, as an act changes the owner file, so an act
        # that read your settings before cannot write them back over this.
        parts = self._parts
        async with parts.lock:
            owner = dataclasses.replace(
                parts.settings.get(),
                telegram_user_id=account,
                phone_paired_at=utc_text(parts.clock.now()),
            )
            failed = parts.write(owner)
            if failed is not None:
                return failed
            parts.settings.put(owner)
        parts.changed()
        return None

    async def _moved_to(self, account: int, native_id: str) -> None:
        # The new account's channel starts where the one before stopped,
        # past the code, which would otherwise come again as your message.
        token = self._parts.token.get()
        if token is None:
            _log.warning("The phone is paired, but the bot's token is gone.")
            self.line.put(None)
            return
        channel = self._parts.channel_for(token, account)
        before = self.line.channel
        if before is not None:
            await before.ack(native_id)
            channel.carry_on_from(before)
        await channel.tell(PAIRED_LINE)
        self.line.put(channel)

    def _code_forgotten(self) -> None:
        # A channel keeps no stranger's text once no pairing is open.
        if self.line.channel is not None:
            self.line.channel.pairing_code = None
