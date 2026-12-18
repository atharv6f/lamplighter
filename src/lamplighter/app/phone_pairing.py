"""The pairing of a phone that is open now: its code, its end, and the wrong codes sent.

A pairing lives in memory only, as a challenge does. A restart forgets it,
and you open it again. It ends when its time is up, when an account sends
its code, or after five private messages from other accounts that are not
the code, so the code cannot be guessed in its window.
"""

import hashlib
from dataclasses import dataclass
from datetime import timedelta

from lamplighter.ports import Clock, Inbound, utc_text

# How long a pairing stays open.
PAIRING_OPEN_S = 600.0
# Private messages from other accounts that end a pairing.
MOST_WRONG = 5
# The line the newly paired phone is sent.
PAIRED_LINE = "Paired. This bot now answers only you."


@dataclass(frozen=True, slots=True)
class Pairing:
    """One open pairing: the code to send the bot, and when it ends.

    `ends_at` is in the saved time form, for the app. `until` is the same
    moment on the clock's monotonic scale, which a change of the Mac's
    time does not move.
    """

    code: str
    ends_at: str
    until: float


def pairing_code(new_id: str) -> str:
    """Give six digits worked out from a new id.

    The service's ids are 64 random bits, so the digits are as random as
    the id, and a test that knows its ids knows its codes.
    """
    digest = hashlib.sha256(new_id.encode("utf-8")).digest()
    return f"{int.from_bytes(digest[:8]) % 1_000_000:06d}"


class OpenPairing:
    """The pairing open now, if any, and what each message shows it."""

    def __init__(self, clock: Clock) -> None:
        """Hold no pairing."""
        self._clock = clock
        self._open: Pairing | None = None
        self._wrong = 0

    def open(self, code: str) -> Pairing:
        """Open a pairing with `code`, in place of any open now."""
        ends_at = utc_text(self._clock.now() + timedelta(seconds=PAIRING_OPEN_S))
        self._open = Pairing(code, ends_at, self._clock.monotonic() + PAIRING_OPEN_S)
        self._wrong = 0
        return self._open

    def now(self) -> Pairing | None:
        """Give the pairing open now, or None once it has ended."""
        if self._open is not None and self._clock.monotonic() >= self._open.until:
            self._open = None
        return self._open

    def close(self) -> None:
        """End the pairing open now, if any."""
        self._open = None

    def take(self, inbound: Inbound) -> int | None:
        """Give the account that sent the code, which closes the pairing, or None.

        Only a message in the sender's own private chat counts. Your own
        messages are never a wrong code: you may chat while a pairing is
        open. A message the channel did not keep the text of reads as "".
        """
        pairing = self.now()
        if pairing is None or inbound.kind != "message":
            return None
        if inbound.conversation != f"chat:{inbound.sender.id}":
            return None
        if inbound.text == pairing.code:
            self._open = None
            return int(inbound.sender.id)
        if not inbound.sender.verified:
            self._wrong += 1
            if self._wrong >= MOST_WRONG:
                self._open = None
        return None
