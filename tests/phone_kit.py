"""A stand-in for the Telegram channel, for the tests of the phone's line and desk."""

from typing import cast

from lamplighter.adapters.telegram import TelegramChannel


class StandInChannel:
    """Notes what is done to it: its code, acks, where it read on from, its lines."""

    def __init__(self, account: int) -> None:
        self.account = account
        self.pairing_code: str | None = None
        self.taken_since: str | None = None
        self.closed = False
        self.acked: list[str] = []
        self.told: list[str] = []
        self.read_on_from: object | None = None

    async def close(self) -> None:
        self.closed = True

    async def ack(self, native_id: str) -> None:
        self.acked.append(native_id)

    def carry_on_from(self, other: object) -> None:
        self.read_on_from = other

    async def tell(self, text: str) -> None:
        self.told.append(text)


def as_channel(stand_in: StandInChannel) -> TelegramChannel:
    """Give the stand-in where a channel is taken: it has what the line and desk use."""
    return cast(TelegramChannel, stand_in)


def stand_in(channel: TelegramChannel | None) -> StandInChannel:
    """Give back the stand-in a channel is."""
    assert isinstance(channel, StandInChannel), channel
    return channel
