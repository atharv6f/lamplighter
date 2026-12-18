"""A strong yes is taken with what the anchor holds, and an enrolled key signs."""

import asyncio

from lamplighter.adapters import made_up_signature
from lamplighter.app.signing_keys import KeysRead
from lamplighter.ports import AnchoredKeys, Failure
from tests.made_up_keys import (
    AT,
    BROKEN,
    KEY,
    LATER,
    OTHER_KEY,
    Keys,
    enrolled,
    key_id,
    keys_of,
)

TEXT = "Lamplighter confirmation\nmade-up"


def _look(keys: Keys) -> KeysRead:
    return asyncio.run(keys.signing.look())


def _taken(keys: Keys) -> KeysRead:
    read = _look(keys)
    keys.signing.take(read, read.enrolled)
    return read


def _signs(keys: Keys, key: str) -> bool:
    signature = made_up_signature(key, TEXT)
    return keys.signing.proofs().signed(key_id(key), signature, TEXT)


def test_before_the_first_look_is_taken_no_signature_is_taken() -> None:
    keys = keys_of((KEY,), (KEY,))
    _look(keys)
    assert keys.signing.proofs().for_questions == ("presence", "code")
    assert not _signs(keys, KEY)


def test_an_anchored_and_enrolled_key_signs_and_only_a_signature_is_taken() -> None:
    keys = keys_of((KEY,), (KEY,))
    read = _taken(keys)
    assert (read.anchored, read.enrolled, read.gone) == ((KEY,), (enrolled(KEY),), ())
    proofs = keys.signing.proofs()
    assert (proofs.for_questions, proofs.for_acts) == (("signature",), ("signature",))
    assert keys.signing.enrolled == (enrolled(KEY),)
    assert keys.signing.anchored == (KEY,)
    assert _signs(keys, KEY)


def test_a_kept_key_no_longer_anchored_is_gone_and_signs_nothing() -> None:
    keys = keys_of((), (KEY,))
    read = _taken(keys)
    assert (read.enrolled, read.gone) == ((), (enrolled(KEY),))
    assert keys.signing.proofs().for_questions == ("presence", "code")
    assert keys.signing.proofs().for_acts == ("presence",)
    assert not _signs(keys, KEY)


def test_an_anchored_key_never_enrolled_takes_away_the_weaker_proofs() -> None:
    # The anchor decides, not the key file in your store's folder: a
    # program that deleted that file gets no presence back.
    keys = keys_of((KEY,), ())
    read = _taken(keys)
    assert (read.anchored, read.enrolled) == ((KEY,), ())
    proofs = keys.signing.proofs()
    assert (proofs.for_questions, proofs.for_acts) == (("signature",), ("signature",))
    assert not _signs(keys, KEY)


def test_a_key_file_that_cannot_be_read_takes_no_proof_while_a_key_is_anchored() -> (
    None
):
    keys = keys_of((KEY,), (KEY,))
    _taken(keys)
    keys.key_file.fail = BROKEN
    read = _look(keys)
    assert read.kept == BROKEN and read.enrolled == () and read.gone == ()
    keys.signing.take(read, read.enrolled)
    assert keys.signing.proofs().for_questions == ("signature",)
    assert not _signs(keys, KEY)


def test_a_look_changes_nothing_taken() -> None:
    keys = keys_of((KEY,), (KEY,))
    _taken(keys)
    keys.anchor.held = AnchoredKeys(())
    _look(keys)
    assert _signs(keys, KEY)


def test_what_the_anchor_did_not_take_is_given_back() -> None:
    keys = keys_of((KEY,), (KEY,))
    keys.anchor.held = AnchoredKeys((KEY,), ("A stray file.",))
    assert _look(keys).problems == ("A stray file.",)


def test_keys_kept_are_written_and_taken_at_once() -> None:
    keys = keys_of((KEY, OTHER_KEY), ())
    read = _look(keys)
    assert asyncio.run(keys.signing.keep(read, (enrolled(KEY),))) is None
    assert keys.key_file.keys == (enrolled(KEY),)
    assert _signs(keys, KEY)
    keys.key_file.fail = BROKEN
    assert asyncio.run(keys.signing.keep(read, ())) == BROKEN
    # A key file not written changes nothing taken.
    assert _signs(keys, KEY)


def test_a_use_is_counted_on_its_own_key_only() -> None:
    keys = keys_of((KEY, OTHER_KEY), (KEY, OTHER_KEY))
    _taken(keys)
    assert asyncio.run(keys.signing.used(key_id(KEY), AT)) is None
    assert asyncio.run(keys.signing.used(key_id(KEY), LATER)) is None
    counted, other = keys.key_file.keys
    assert (counted.uses, counted.last_used_at) == (2, LATER)
    assert (other.uses, other.last_used_at) == (0, None)
    assert keys.signing.enrolled == keys.key_file.keys
    keys.key_file.fail = BROKEN
    assert asyncio.run(keys.signing.used(key_id(KEY), AT)) == BROKEN
    # A count not written is not held either.
    assert keys.signing.enrolled[0].uses == 2


def test_a_key_file_that_fails_is_given_in_the_look() -> None:
    keys = keys_of((KEY,), (KEY,))
    keys.key_file.fail = BROKEN
    assert isinstance(_look(keys).kept, Failure)


UNCHECKED = AnchoredKeys((), ("The folder can be written by others.",), checked=False)


def test_an_unchecked_anchor_keeps_the_keys_and_takes_a_signature_alone() -> None:
    # Taken with KEY first; then the folder could not be trusted for a read.
    keys = keys_of((KEY,), (KEY,))
    _taken(keys)
    keys.anchor.held = UNCHECKED
    read = _taken(keys)
    # Nothing is enrolled or gone in a read that knows nothing.
    assert (read.enrolled, read.gone, read.checked) == ((), (), False)
    assert keys.signing.proofs().for_questions == ("signature",)
    assert keys.signing.enrolled == (enrolled(KEY),)
    assert keys.signing.anchored == (KEY,)
    assert _signs(keys, KEY)


def test_a_first_look_at_an_anchor_that_cannot_be_checked_takes_no_weaker_proof() -> (
    None
):
    keys = keys_of((), (KEY,))
    keys.anchor.held = UNCHECKED
    _taken(keys)
    assert keys.signing.proofs().for_questions == ("signature",)
    assert not _signs(keys, KEY)


def test_a_look_that_finds_a_key_new_to_the_anchor_takes_a_signature_at_once() -> None:
    keys = keys_of((), ())
    _taken(keys)
    keys.anchor.held = AnchoredKeys((OTHER_KEY,))
    keys.signing.tighten(_look(keys))
    assert keys.signing.proofs().for_questions == ("signature",)
    assert keys.signing.anchored == (OTHER_KEY,)


def test_tightening_drops_no_key_taken() -> None:
    # KEY left the anchor: only a take, with its notice, drops it.
    keys = keys_of((KEY,), (KEY,))
    _taken(keys)
    keys.anchor.held = AnchoredKeys(())
    keys.signing.tighten(_look(keys))
    assert keys.signing.anchored == (KEY,)
    assert _signs(keys, KEY)
    keys.anchor.held = UNCHECKED
    keys.signing.tighten(_look(keys))
    assert keys.signing.proofs().for_questions == ("signature",)
