"""Made-up signing keys, an anchor a test fills, and the service's keys on them."""

import base64
import hashlib
from dataclasses import dataclass, field

from lamplighter.adapters import FakeProofs
from lamplighter.adapters.in_memory import InMemoryKeyFile
from lamplighter.app.signing_keys import KeySources, SigningKeys
from lamplighter.ports import AnchoredKeys, EnrolledKey, Failure
from lamplighter.ports.owner_records import KeyAnchor

# Two made-up keys in the anchor's form: the form byte, then 64 made-up
# bytes. The made-up check takes signatures by KEY only.
KEY = base64.b64encode(b"\x04" + bytes(range(64))).decode("ascii")
OTHER_KEY = base64.b64encode(b"\x04" + bytes(range(1, 65))).decode("ascii")
AT = "2026-12-18T10:00:00.000Z"
LATER = "2026-12-18T11:00:00.000Z"
BROKEN = Failure(kind="unavailable", effect="none", message="made up", source="t")


def key_id(key: str) -> str:
    """Give a made-up key's id: the hex SHA-256 of its bytes."""
    return hashlib.sha256(base64.b64decode(key)).hexdigest()


def enrolled(key: str, at: str = AT) -> EnrolledKey:
    """Give the made-up key as enrolled at `at` from the `store` anchor."""
    return EnrolledKey(id=key_id(key), public_key=key, anchor="store", enrolled_at=at)


@dataclass
class MadeUpAnchor:
    """An anchor that holds what a test put in it. An Anchor."""

    held: AnchoredKeys = field(default_factory=lambda: AnchoredKeys(()))
    kind: KeyAnchor = "store"

    async def read(self) -> AnchoredKeys:
        """Give what the test put in it."""
        return self.held


@dataclass
class Keys:
    """The anchor and key file a test moves, and the service's keys on them."""

    anchor: MadeUpAnchor
    key_file: InMemoryKeyFile
    signing: SigningKeys


def keys_of(anchored: tuple[str, ...], kept: tuple[str, ...]) -> Keys:
    """Give keys whose anchor holds `anchored` and whose file holds `kept`, enrolled."""
    anchor = MadeUpAnchor(AnchoredKeys(anchored))
    key_file = InMemoryKeyFile(tuple(enrolled(key) for key in kept))
    sources = KeySources(anchor, key_file, FakeProofs(KEY))
    return Keys(anchor, key_file, SigningKeys(sources))
