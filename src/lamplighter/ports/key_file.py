"""The port that keeps the keys you enrolled, in the service's own file."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.owner_records import KeyAnchor


@dataclass(frozen=True, slots=True)
class EnrolledKey:
    """One key that proved it can sign, and was taken into use.

    `id` is the key's id, `public_key` its base64, and `anchor` the anchor
    it was read from when it enrolled. `enrolled_at` is when it signed its
    try. `last_used_at` and `uses` say when it last signed a confirmation
    and how many it has signed.
    """

    id: str
    public_key: str
    anchor: KeyAnchor
    enrolled_at: str
    last_used_at: str | None = None
    uses: int = 0


class KeyFile(Protocol):
    """The keys you enrolled, kept whole in one place.

    Callers can rely on this:
    - `read` gives what the last `write` gave, in the same order. Before
      the first write it gives no keys.
    - `write` replaces every key at once. A kill during it leaves the keys
      as they were before it, or as it wrote them, never a mix.
    - A failure is a value. `unavailable` means the keys could not be read
      or written, or what was read is not keys this code wrote.
    - The keys are yours to change, since the file is in your store's
      folder. So this list alone never decides whether a signature is
      needed: the anchor does.
    """

    async def read(self) -> tuple[EnrolledKey, ...] | Failure:
        """Give every enrolled key."""
        ...

    async def write(self, keys: tuple[EnrolledKey, ...]) -> Failure | None:
        """Keep exactly `keys` from now on."""
        ...
