"""The keys a signature is taken from: the anchor and the key file, as last taken.

What the anchor held when it was last taken decides what a strong yes is
taken with: only a signature once it holds a key. A signature then counts
only from a key in both the anchor and the key file, since only an
enrolled key has signed its own try.

A look reads both and changes nothing. The service takes what a look
found at its start, at each key enrolled, and when you say the anchor
changed.
"""

from dataclasses import dataclass, replace

from lamplighter.core import ProofsNow
from lamplighter.ports import (
    Anchor,
    EnrolledKey,
    Failure,
    KeyFile,
    ProofCheck,
)
from lamplighter.ports.owner_records import KeyAnchor


@dataclass(frozen=True)
class KeySources:
    """Where the service's signing keys come from, which `app/main.py` builds.

    `anchor` is the one anchor this service takes, `key_file` keeps the
    keys that enrolled, and `check` checks a signature.
    """

    anchor: Anchor
    key_file: KeyFile
    check: ProofCheck


@dataclass(frozen=True)
class KeysRead:
    """One look at the anchor and the key file.

    `anchored` holds the public key of each key the anchor holds, and
    `problems` says what it did not take. `kept` holds the key file's keys,
    or why it could not be read.
    """

    anchored: tuple[str, ...]
    kept: tuple[EnrolledKey, ...] | Failure
    problems: tuple[str, ...] = ()

    @property
    def enrolled(self) -> tuple[EnrolledKey, ...]:
        """Give the kept keys still in the anchor, or none when the file failed."""
        if isinstance(self.kept, Failure):
            return ()
        return tuple(key for key in self.kept if key.public_key in self.anchored)

    @property
    def gone(self) -> tuple[EnrolledKey, ...]:
        """Give the kept keys no longer in the anchor, which are to be dropped."""
        if isinstance(self.kept, Failure):
            return ()
        return tuple(key for key in self.kept if key.public_key not in self.anchored)


class SigningKeys:
    """Holds what a strong yes is taken with now, and looks at and keeps the keys.

    Its writes are made under the act lock, as every write of the
    service's own files is, so two never meet.
    """

    def __init__(self, sources: KeySources) -> None:
        """Take no key until the first look is taken."""
        self._sources = sources
        self._anchored: tuple[str, ...] = ()
        self._enrolled: tuple[EnrolledKey, ...] = ()
        self._now = ProofsNow(check=sources.check)

    @property
    def anchor(self) -> KeyAnchor:
        """Name the anchor this service takes keys from."""
        return self._sources.anchor.kind

    @property
    def check(self) -> ProofCheck:
        """Give the check of a signature, for a key's own try."""
        return self._sources.check

    @property
    def anchored(self) -> tuple[str, ...]:
        """Give the public keys the anchor held when it was last taken."""
        return self._anchored

    @property
    def enrolled(self) -> tuple[EnrolledKey, ...]:
        """Give the enrolled keys taken now, with their uses."""
        return self._enrolled

    def proofs(self) -> ProofsNow:
        """Give what a strong yes is taken with, as the last look taken left it."""
        return self._now

    async def look(self) -> KeysRead:
        """Read the anchor and the key file, and change nothing."""
        anchored = await self._sources.anchor.read()
        kept = await self._sources.key_file.read()
        return KeysRead(anchored.keys, kept, anchored.problems)

    def take(self, read: KeysRead, enrolled: tuple[EnrolledKey, ...]) -> None:
        """Take what `read` found in the anchor, and `enrolled` as the enrolled keys.

        Each key in `enrolled` must be in `read`'s anchor. A look whose key
        file failed is taken with no enrolled keys, so while the anchor
        holds a key no signature is taken at all: it fails closed, never
        back to the weaker proofs.
        """
        self._anchored = read.anchored
        self._enrolled = enrolled
        self._now = ProofsNow(
            anchored=bool(read.anchored),
            keys={key.id: key.public_key for key in enrolled},
            check=self._sources.check,
        )

    async def keep(
        self, read: KeysRead, enrolled: tuple[EnrolledKey, ...]
    ) -> Failure | None:
        """Write `enrolled` as the whole key file, then take it with `read`.

        A write that fails takes nothing.
        """
        failed = await self._sources.key_file.write(enrolled)
        if failed is not None:
            return failed
        self.take(read, enrolled)
        return None

    async def used(self, key_id: str, at: str) -> Failure | None:
        """Count one confirmation the key signed, at `at`, and write the key file.

        Called once the signature is checked and before the yes is saved:
        a kill between the two leaves one more use counted than saved.
        """
        counted = tuple(
            replace(key, last_used_at=at, uses=key.uses + 1)
            if key.id == key_id
            else key
            for key in self._enrolled
        )
        failed = await self._sources.key_file.write(counted)
        if failed is not None:
            return failed
        self._enrolled = counted
        return None
