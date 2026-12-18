"""A strong yes is taken with what the anchor holds, and an enrolled key signs."""

import asyncio
import base64
import hashlib
from dataclasses import dataclass, field

from lamplighter.adapters import FakeProofs, made_up_signature
from lamplighter.adapters.in_memory import InMemoryKeyFile
from lamplighter.app.signing_keys import KeySources, KeysRead, SigningKeys
from lamplighter.ports import AnchoredKeys, EnrolledKey, Failure
from lamplighter.ports.owner_records import KeyAnchor

# Two made-up keys in the anchor's form: the form byte, then 64 made-up bytes.
KEY = base64.b64encode(b"\x04" + bytes(range(64))).decode("ascii")
OTHER_KEY = base64.b64encode(b"\x04" + bytes(range(1, 65))).decode("ascii")
TEXT = "Lamplighter confirmation\nmade-up"
AT = "2026-12-18T10:00:00.000Z"
LATER = "2026-12-18T11:00:00.000Z"
BROKEN = Failure(kind="unavailable", effect="none", message="made up", source="t")


def _id(key: str) -> str:
    return hashlib.sha256(base64.b64decode(key)).hexdigest()


def _enrolled(key: str) -> EnrolledKey:
    return EnrolledKey(id=_id(key), public_key=key, anchor="store", enrolled_at=AT)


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
    anchor: MadeUpAnchor
    key_file: InMemoryKeyFile
    signing: SigningKeys


def _keys(anchored: tuple[str, ...], kept: tuple[str, ...]) -> Keys:
    anchor = MadeUpAnchor(AnchoredKeys(anchored))
    key_file = InMemoryKeyFile(tuple(_enrolled(key) for key in kept))
    # The made-up check takes only signatures by KEY.
    sources = KeySources(anchor, key_file, FakeProofs(KEY))
    return Keys(anchor, key_file, SigningKeys(sources))


def _read(keys: Keys) -> KeysRead:
    read = asyncio.run(keys.signing.read())
    assert not isinstance(read, Failure), read
    return read


def _signs(keys: Keys, key: str) -> bool:
    signature = made_up_signature(key, TEXT)
    return keys.signing.proofs().signed(_id(key), signature, TEXT)


def test_before_the_first_read_no_signature_is_taken() -> None:
    keys = _keys((KEY,), (KEY,))
    assert keys.signing.proofs().for_questions == ("presence", "code")
    assert not _signs(keys, KEY)


def test_an_anchored_and_enrolled_key_signs_and_only_a_signature_is_taken() -> None:
    keys = _keys((KEY,), (KEY,))
    read = _read(keys)
    assert (read.anchored, read.enrolled, read.gone) == ((KEY,), (_enrolled(KEY),), ())
    proofs = keys.signing.proofs()
    assert (proofs.for_questions, proofs.for_acts) == (("signature",), ("signature",))
    assert _signs(keys, KEY)


def test_a_kept_key_no_longer_anchored_is_gone_and_signs_nothing() -> None:
    keys = _keys((), (KEY,))
    read = _read(keys)
    assert (read.enrolled, read.gone) == ((), (_enrolled(KEY),))
    assert keys.signing.proofs().for_questions == ("presence", "code")
    assert keys.signing.proofs().for_acts == ("presence",)
    assert not _signs(keys, KEY)


def test_an_anchored_key_never_enrolled_takes_away_the_weaker_proofs() -> None:
    # The anchor decides, not the key file in your store's folder: a
    # program that deleted that file gets no presence back.
    keys = _keys((KEY,), ())
    read = _read(keys)
    assert (read.anchored, read.enrolled) == ((KEY,), ())
    proofs = keys.signing.proofs()
    assert (proofs.for_questions, proofs.for_acts) == (("signature",), ("signature",))
    assert not _signs(keys, KEY)


def test_a_key_file_that_cannot_be_read_takes_no_proof_while_a_key_is_anchored() -> (
    None
):
    keys = _keys((KEY,), (KEY,))
    _read(keys)
    keys.key_file.fail = BROKEN
    assert asyncio.run(keys.signing.read()) == BROKEN
    assert keys.signing.proofs().for_questions == ("signature",)
    assert not _signs(keys, KEY)


def test_what_the_anchor_did_not_take_is_given_back() -> None:
    keys = _keys((KEY,), (KEY,))
    keys.anchor.held = AnchoredKeys((KEY,), ("A stray file.",))
    assert _read(keys).problems == ("A stray file.",)


def test_keys_kept_are_written_and_taken_at_once() -> None:
    keys = _keys((KEY, OTHER_KEY), ())
    _read(keys)
    assert asyncio.run(keys.signing.keep((_enrolled(KEY),))) is None
    assert keys.key_file.keys == (_enrolled(KEY),)
    assert _signs(keys, KEY)
    keys.key_file.fail = BROKEN
    assert asyncio.run(keys.signing.keep(())) == BROKEN
    # A key file not written changes nothing taken.
    assert _signs(keys, KEY)


def test_a_use_is_counted_on_its_own_key_only() -> None:
    keys = _keys((KEY, OTHER_KEY), (KEY, OTHER_KEY))
    _read(keys)
    assert asyncio.run(keys.signing.used(_id(KEY), AT)) is None
    assert asyncio.run(keys.signing.used(_id(KEY), LATER)) is None
    counted, other = keys.key_file.keys
    assert (counted.uses, counted.last_used_at) == (2, LATER)
    assert (other.uses, other.last_used_at) == (0, None)
    keys.key_file.fail = BROKEN
    assert asyncio.run(keys.signing.used(_id(KEY), LATER)) == BROKEN
