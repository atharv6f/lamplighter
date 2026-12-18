"""The keys a signature is taken from: the anchor and the key file, as last read.

The service reads them at its start. What the anchor held at the last
read decides what a strong yes is taken with: only a signature once it
holds a key. A signature then counts only from a key in both the anchor
and the key file, since only an enrolled key has signed its own try.
"""

import logging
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

_log = logging.getLogger(__name__)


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
    """One read of the anchor and the key file.

    `anchored` holds the anchor's keys. `enrolled` holds the key file's
    keys that are still anchored, and `gone` those that are not, which
    the caller drops. `problems` says what the anchor did not take.
    """

    anchored: tuple[str, ...]
    enrolled: tuple[EnrolledKey, ...]
    gone: tuple[EnrolledKey, ...]
    problems: tuple[str, ...]


class SigningKeys:
    """Holds what a strong yes is taken with now, and reads and keeps the keys.

    Its writes are made under the act lock, as every write of the
    service's own files is, so two never meet.
    """

    def __init__(self, sources: KeySources) -> None:
        """Take no key until the first read."""
        self._sources = sources
        self._now = ProofsNow(check=sources.check)

    @property
    def anchor(self) -> KeyAnchor:
        """Name the anchor this service takes keys from."""
        return self._sources.anchor.kind

    def proofs(self) -> ProofsNow:
        """Give what a strong yes is taken with, as the last read left it."""
        return self._now

    async def read(self) -> KeysRead | Failure:
        """Read the anchor and the key file, and take what they hold from now on.

        A key file that cannot be read gives its failure, and leaves the
        service taking no signature at all while the anchor holds a key:
        it fails closed, never back to the weaker proofs.
        """
        anchored = await self._sources.anchor.read()
        for problem in anchored.problems:
            _log.warning("The key anchor did not take a file: %s", problem)
        self._now = ProofsNow(anchored=bool(anchored.keys), check=self._sources.check)
        kept = await self._sources.key_file.read()
        if isinstance(kept, Failure):
            return kept
        enrolled = tuple(key for key in kept if key.public_key in anchored.keys)
        gone = tuple(key for key in kept if key not in enrolled)
        self._now = replace(self._now, keys=_by_id(enrolled))
        return KeysRead(anchored.keys, enrolled, gone, anchored.problems)

    async def keep(self, keys: tuple[EnrolledKey, ...]) -> Failure | None:
        """Write `keys` as the enrolled keys, all of them anchored, and take them."""
        failed = await self._sources.key_file.write(keys)
        if failed is not None:
            return failed
        self._now = replace(self._now, keys=_by_id(keys))
        return None

    async def used(self, key_id: str, at: str) -> Failure | None:
        """Count one confirmation the key signed, at `at`.

        Called once the signature is checked and before the yes is saved:
        a kill between the two leaves one more use counted than saved.
        """
        kept = await self._sources.key_file.read()
        if isinstance(kept, Failure):
            return kept
        counted = tuple(
            replace(key, last_used_at=at, uses=key.uses + 1)
            if key.id == key_id
            else key
            for key in kept
        )
        return await self._sources.key_file.write(counted)


def _by_id(keys: tuple[EnrolledKey, ...]) -> dict[str, str]:
    return {key.id: key.public_key for key in keys}
