"""The keys a signature is taken from: the anchor and the key file, as last taken.

What the anchor held when it was last taken decides what a strong yes is
taken with: only a signature once it holds a key. A signature then counts
only from a key in both the anchor and the key file, since only an
enrolled key has signed its own try.

A look reads both and changes nothing. The service takes what a look
found at its start, at each key enrolled, and when you say the anchor
changed. A look that finds a key new to the anchor makes the service
take a signature alone at once, even before the key enrols.

An anchor that could not be checked fails closed: a signature alone is
taken, and the keys taken stay as they were, so a moment's failure to
read it never drops a key or brings the weaker proofs back.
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
    `problems` says what it did not take. `checked` is False when what the
    anchor holds is not known. `kept` holds the key file's keys, or why it
    could not be read.
    """

    anchored: tuple[str, ...]
    kept: tuple[EnrolledKey, ...] | Failure
    problems: tuple[str, ...] = ()
    checked: bool = True

    @property
    def enrolled(self) -> tuple[EnrolledKey, ...]:
        """Give the kept keys still in the anchor, or none when the file failed."""
        if isinstance(self.kept, Failure):
            return ()
        return tuple(key for key in self.kept if key.public_key in self.anchored)

    @property
    def gone(self) -> tuple[EnrolledKey, ...]:
        """Give the kept keys gone from the anchor, or none when either read failed."""
        if isinstance(self.kept, Failure) or not self.checked:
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
        return KeysRead(anchored.keys, kept, anchored.problems, anchored.checked)

    def take(self, read: KeysRead, enrolled: tuple[EnrolledKey, ...]) -> None:
        """Take what `read` found in the anchor, and `enrolled` as the enrolled keys.

        Each key in `enrolled` must be in `read`'s anchor. A look whose key
        file failed is taken with no enrolled keys, so while the anchor
        holds a key no signature is taken at all. A look whose anchor could
        not be checked changes no key, and takes a signature alone. Either
        way it fails closed, never back to the weaker proofs.
        """
        if not read.checked:
            self._closed()
            return
        self._anchored = read.anchored
        self._enrolled = enrolled
        self._now = self._proofs(bool(read.anchored))

    def tighten(self, read: KeysRead) -> None:
        """Take a signature alone if `read` found a key new to the anchor, or no anchor.

        It only ever takes the stronger proof, so it needs no notice of a
        key dropped, and any look may call it.
        """
        if not read.checked:
            self._closed()
            return
        new = tuple(key for key in read.anchored if key not in self._anchored)
        if new:
            self._anchored = (*self._anchored, *new)
            self._now = self._proofs(True)

    def _closed(self) -> None:
        # The anchor could not be checked: the keys stay, a signature alone.
        self._now = self._proofs(True)

    def _proofs(self, anchored: bool) -> ProofsNow:
        keys = {key.id: key.public_key for key in self._enrolled}
        return ProofsNow(anchored=anchored, keys=keys, check=self._sources.check)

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
