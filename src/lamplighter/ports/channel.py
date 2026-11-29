"""The port for a place where you talk to the agent: messages in, messages out."""

from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.inbound import Inbound
from lamplighter.ports.outbound import DeliveryReceipt, Outbound


@dataclass(frozen=True, slots=True)
class Capabilities:
    """What a channel can do, for the code that decides what to send it.

    `buttons` says a question can be answered by a press, `edits` that a
    message shown can be changed, and `leaves_mac` that what is sent goes
    to a service off this Mac.
    """

    buttons: bool
    edits: bool
    leaves_mac: bool


class Channel(Protocol):
    """One way in and out, such as a terminal.

    Callers can rely on this:

    - `receive` yields each arriving message as an `Inbound` the inbox
      accepts, with `sender.verified` set by the adapter. It ends when the
      channel has no more input.
    - `ack` tells the channel a message is saved. A channel that keeps a
      place in a stream moves on only then.
    - `send` shows one message and returns a receipt. It is not idempotent:
      a second `send` shows the message a second time.
    - A `send` that fails returns a `Failure`. Its `effect` says whether the
      message may have been shown anyway.
    - `capabilities` is the same for the channel's whole life.
    - `show_progress` is a convenience. It may show nothing, it never
      raises, and it returns within 10 seconds. What it showed may be lost
      at a restart.
    """

    @property
    def capabilities(self) -> Capabilities:
        """Say what this channel can do."""
        ...

    def receive(self) -> AsyncGenerator[Inbound]:
        """Yield each message as it arrives, until the input ends."""
        ...

    async def ack(self, native_id: str) -> None:
        """Say that the message with this id is saved."""
        ...

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        """Show one message."""
        ...

    async def show_progress(self, run_id: str, text: str) -> None:
        """Show how a run is going, replacing what was shown for it before."""
        ...
