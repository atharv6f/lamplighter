"""Your keys over the link: offered, enrolled once it signs its try, and taken out."""

import dataclasses
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters import CountingIds, made_up_signature
from lamplighter.app.link import OwnParts
from lamplighter.app.link.enrolments import ENROLMENT_LIFE
from lamplighter.app.link.key_notices import ENROLLED_TEXT, REMOVED_TEXT
from lamplighter.app.link.signed_confirmation import ACTS, key_list
from lamplighter.app.link.wire_signed_confirmation import KeyParts
from lamplighter.core.event_types import NOTICE_SAVED
from lamplighter.core.signed_texts import enrolment_text
from lamplighter.ports import AnchoredKeys, Failure, JsonObject, service_session_id
from lamplighter.ports import owner_records as records
from lamplighter.ports.clock import utc_text
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_wire import read_result
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.made_up_keys import (
    BROKEN,
    KEY,
    OTHER_KEY,
    Keys,
    enrolled,
    key_id,
    keys_of,
)


@dataclasses.dataclass
class KeyBench:
    """The chat bench's stores, with your keys on its link."""

    bench: ChatBench
    keys: Keys

    def act(self, call: str, **params: Any) -> object:
        params.setdefault("request_id", f"req-{call}-{self.bench.requests()}")
        record = CALL_PARAMS[call](**params)
        return run(self.bench.runner(ACTS).run(call, record, CLIENT))

    def offer(self, key: str = KEY) -> records.Enrolment:
        found = self.act("key.offer", public_key=key)
        assert isinstance(found, dict), found
        returns = read_result(records.KeyOfferReturns, cast(JsonObject, found))
        assert isinstance(returns, records.KeyOfferReturns), returns
        return returns.enrolment

    def enroll(self, enrolment: records.Enrolment, key: str = KEY) -> object:
        signature = made_up_signature(key, enrolment.sign)
        return self.act("key.enroll", enrolment=enrolment.id, signature=signature)

    def notices(self) -> list[JsonObject]:
        events = self.bench.events(service_session_id())
        return [event.payload for event in events if event.type == NOTICE_SAVED]


CALL_PARAMS: dict[str, Any] = {
    "key.offer": records.KeyOfferParams,
    "key.enroll": records.KeyEnrollParams,
    "key.took": records.KeyTookParams,
}


# A read of an anchor whose folder could not be trusted.
UNCHECKED = AnchoredKeys((), ("The folder can be written by others.",), checked=False)


def _bench(tmp_path: Path, keys: Keys) -> KeyBench:
    bench = chat_bench(tmp_path)
    read = run(keys.signing.look())
    keys.signing.take(read, read.enrolled)
    parts = KeyParts(signing=keys.signing, new_id=CountingIds("try").new_id)
    bench.context = dataclasses.replace(
        bench.context,
        own=OwnParts([parts]),
        proofs=keys.signing.proofs,
    )
    return KeyBench(bench, keys)


@pytest.fixture
def anchored(tmp_path: Path) -> KeyBench:
    # The anchor holds the key, and nothing is enrolled yet.
    return _bench(tmp_path, keys_of((KEY,), ()))


def _refused(found: object, reason: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found
    return found


def _enrolled_key(found: object) -> records.SigningKey:
    assert isinstance(found, dict), found
    returns = read_result(records.KeyEnrollReturns, cast(JsonObject, found))
    assert isinstance(returns, records.KeyEnrollReturns), returns
    return returns.key


def _took(found: object) -> records.KeyTookReturns:
    assert isinstance(found, dict), found
    returns = read_result(records.KeyTookReturns, cast(JsonObject, found))
    assert isinstance(returns, records.KeyTookReturns), returns
    return returns


# key.offer


def test_an_offer_gives_a_try_to_sign_and_saves_only_its_request(
    anchored: KeyBench,
) -> None:
    now = anchored.bench.clock.now()
    enrolment = anchored.offer()
    expires_at = utc_text(now + ENROLMENT_LIFE)
    assert enrolment.key == key_id(KEY)
    assert enrolment.expires_at == expires_at
    assert enrolment.sign == enrolment_text(enrolment.id, key_id(KEY), expires_at)
    assert anchored.notices() == [] and anchored.bench.requests() == 1
    assert anchored.keys.key_file.keys == ()


@pytest.mark.parametrize(
    "public_key",
    [
        "not base64!",
        # A compressed point: the chip gives only the uncompressed form.
        "Ag" + "A" * 42,
        KEY.rstrip("=") + "A=",
    ],
)
def test_an_offer_of_what_is_not_a_chip_s_key_is_a_bad_request(
    anchored: KeyBench, public_key: str
) -> None:
    _refused(anchored.act("key.offer", public_key=public_key), "bad_request")
    assert anchored.bench.requests() == 0


# key.enroll


def test_an_anchored_key_that_signs_its_try_is_enrolled_and_told(
    anchored: KeyBench,
) -> None:
    at = utc_text(anchored.bench.clock.now())
    key = _enrolled_key(anchored.enroll(anchored.offer()))
    assert key == records.SigningKey(
        id=key_id(KEY),
        public_key=KEY,
        algorithm="p256_sha256",
        anchor="store",
        enrolled_at=at,
        uses=0,
    )
    assert anchored.keys.key_file.keys == (enrolled(KEY, at),)
    (notice,) = anchored.notices()
    assert (notice["notice_kind"], notice["text"]) == ("key_enrolled", ENROLLED_TEXT)
    assert (notice["about"], notice["episode"]) == ({"key": key_id(KEY)}, at)
    assert notice["to_phone"] is False
    proofs = anchored.keys.signing.proofs()
    assert proofs.for_questions == ("signature",)
    assert proofs.keys == {key_id(KEY): KEY}


def test_a_try_never_made_ended_or_replaced_is_gone(anchored: KeyBench) -> None:
    never = records.Enrolment(id="try-9", key=key_id(KEY), sign="x", expires_at="x")
    _refused(anchored.enroll(never), "challenge_gone")
    first = anchored.offer()
    second = anchored.offer()
    _refused(anchored.enroll(first), "challenge_gone")
    anchored.bench.clock.wall += ENROLMENT_LIFE
    _refused(anchored.enroll(second), "challenge_gone")
    assert anchored.keys.key_file.keys == () and anchored.notices() == []


def test_a_key_not_in_the_anchor_is_not_anchored_and_its_try_stays_open(
    tmp_path: Path,
) -> None:
    keys = keys_of((), ())
    keys.anchor.held = AnchoredKeys((), ("A stray file.",))
    bench = _bench(tmp_path, keys)
    enrolment = bench.offer()
    refused = _refused(bench.enroll(enrolment), "not_anchored")
    # What the anchor did not take is said, so you can fix it.
    assert "A stray file." in refused.message.text
    assert keys.signing.proofs().for_questions == ("presence", "code")
    # You put the key in the anchor; the same try enrols it.
    keys.anchor.held = AnchoredKeys((KEY,))
    _enrolled_key(bench.enroll(enrolment))


def test_a_key_put_in_the_anchor_is_taken_even_when_its_enrolment_is_refused(
    tmp_path: Path,
) -> None:
    # The anchor took a key while the app's try was signed by another: the
    # service takes a signature alone from that look on, enrolled or not.
    keys = keys_of((), ())
    bench = _bench(tmp_path, keys)
    enrolment = bench.offer()
    keys.anchor.held = AnchoredKeys((KEY,))
    signature = made_up_signature(OTHER_KEY, enrolment.sign)
    found = bench.act("key.enroll", enrolment=enrolment.id, signature=signature)
    _refused(found, "proof_refused")
    assert keys.signing.proofs().for_questions == ("signature",)
    assert bench.notices() == []


def test_an_anchor_that_cannot_be_checked_refuses_an_enrolment_and_drops_nothing(
    tmp_path: Path,
) -> None:
    # OTHER_KEY is enrolled; its file could not be read this time, while
    # KEY's could. Enrolling KEY from that read would drop OTHER_KEY.
    keys = keys_of((OTHER_KEY,), (OTHER_KEY,))
    bench = _bench(tmp_path, keys)
    unreadable = f"{key_id(OTHER_KEY)} cannot be read."
    keys.anchor.held = AnchoredKeys((KEY,), (unreadable,), checked=False)
    refused = _refused(bench.enroll(bench.offer()), "not_anchored")
    assert unreadable in refused.message.text
    assert keys.key_file.keys == (enrolled(OTHER_KEY),)
    assert keys.signing.enrolled == (enrolled(OTHER_KEY),)
    assert bench.notices() == []


def test_a_signature_that_is_not_the_key_s_over_its_try_is_refused(
    anchored: KeyBench,
) -> None:
    enrolment = anchored.offer()
    wrong = [
        made_up_signature(KEY, "another text"),
        made_up_signature(OTHER_KEY, enrolment.sign),
    ]
    for signature in wrong:
        found = anchored.act("key.enroll", enrolment=enrolment.id, signature=signature)
        _refused(found, "proof_refused")
    assert anchored.keys.key_file.keys == () and anchored.notices() == []
    assert anchored.keys.signing.proofs().keys == {}
    # A refused signature leaves the try open.
    _enrolled_key(anchored.enroll(enrolment))


def test_a_try_signs_for_one_enrolment_only(anchored: KeyBench) -> None:
    enrolment = anchored.offer()
    _enrolled_key(anchored.enroll(enrolment))
    _refused(anchored.enroll(enrolment), "challenge_gone")
    assert len(anchored.notices()) == 1


def test_a_key_enrolled_again_keeps_its_enrolment_and_is_not_told_again(
    anchored: KeyBench,
) -> None:
    first = _enrolled_key(anchored.enroll(anchored.offer()))
    run(anchored.keys.signing.used(key_id(KEY), "2026-12-18T10:30:00.000Z"))
    anchored.bench.clock.wall += timedelta(seconds=60)
    again = _enrolled_key(anchored.enroll(anchored.offer()))
    assert again == dataclasses.replace(
        first, uses=1, last_used_at="2026-12-18T10:30:00.000Z"
    )
    assert len(anchored.notices()) == 1


def test_an_enrolment_drops_and_tells_each_kept_key_that_left_the_anchor(
    tmp_path: Path,
) -> None:
    keys = keys_of((KEY, OTHER_KEY), (OTHER_KEY,))
    bench = _bench(tmp_path, keys)
    keys.anchor.held = AnchoredKeys((KEY,))
    _enrolled_key(bench.enroll(bench.offer()))
    assert [key.public_key for key in keys.key_file.keys] == [KEY]
    kinds = [(n["notice_kind"], n["about"]) for n in bench.notices()]
    assert kinds == [
        ("key_removed", {"key": key_id(OTHER_KEY)}),
        ("key_enrolled", {"key": key_id(KEY)}),
    ]


def test_an_enrolment_whose_key_file_fails_is_a_failure(anchored: KeyBench) -> None:
    enrolment = anchored.offer()
    anchored.keys.key_file.fail = BROKEN
    assert anchored.enroll(enrolment) == BROKEN
    assert anchored.notices() == []
    # Nothing new is taken: the anchor's key still enrols no signature.
    assert anchored.keys.signing.proofs().keys == {}


def test_a_repeat_of_an_enrolment_gives_the_first_result(anchored: KeyBench) -> None:
    enrolment = anchored.offer()
    signature = made_up_signature(KEY, enrolment.sign)
    first = anchored.act(
        "key.enroll", enrolment=enrolment.id, signature=signature, request_id="r-1"
    )
    again = anchored.act(
        "key.enroll", enrolment=enrolment.id, signature=signature, request_id="r-1"
    )
    assert _enrolled_key(first) == _enrolled_key(again)
    assert len(anchored.notices()) == 1


# key.took


def test_a_key_taken_out_of_the_anchor_is_dropped_and_presence_is_taken_again(
    tmp_path: Path,
) -> None:
    keys = keys_of((KEY,), (KEY,))
    bench = _bench(tmp_path, keys)
    keys.anchor.held = AnchoredKeys(())
    took = _took(bench.act("key.took"))
    assert (took.keys, took.proofs) == ((), ("presence", "code"))
    assert keys.key_file.keys == ()
    (notice,) = bench.notices()
    assert (notice["notice_kind"], notice["text"]) == ("key_removed", REMOVED_TEXT)
    assert (notice["about"], notice["episode"]) == (
        {"key": key_id(KEY)},
        enrolled(KEY).enrolled_at,
    )


def test_a_key_that_left_the_anchor_unenrolled_is_told_too(tmp_path: Path) -> None:
    # It made the service take only a signature, so its leaving gives the
    # weaker proofs back, and every open strong question must hear of it.
    keys = keys_of((KEY,), ())
    bench = _bench(tmp_path, keys)
    assert keys.signing.proofs().for_questions == ("signature",)
    keys.anchor.held = AnchoredKeys(())
    took = _took(bench.act("key.took"))
    assert took.proofs == ("presence", "code")
    (notice,) = bench.notices()
    assert (notice["notice_kind"], notice["about"], notice["episode"]) == (
        "key_removed",
        {"key": key_id(KEY)},
        None,
    )


def test_an_anchor_that_did_not_change_tells_nothing(tmp_path: Path) -> None:
    keys = keys_of((KEY,), (KEY,))
    bench = _bench(tmp_path, keys)
    took = _took(bench.act("key.took"))
    assert took.keys == (
        records.SigningKey(
            id=key_id(KEY),
            public_key=KEY,
            algorithm="p256_sha256",
            anchor="store",
            enrolled_at=enrolled(KEY).enrolled_at,
            uses=0,
        ),
    )
    assert took.proofs == ("signature",)
    assert bench.notices() == []


def test_an_anchor_that_cannot_be_checked_drops_nothing_and_takes_a_signature(
    tmp_path: Path,
) -> None:
    # A moment's failure to read the anchor is no key taken out: the
    # keys stay, and nothing weaker than a signature is taken.
    keys = keys_of((KEY,), (KEY,))
    bench = _bench(tmp_path, keys)
    keys.anchor.held = UNCHECKED
    took = _took(bench.act("key.took"))
    assert ([key.id for key in took.keys], took.proofs) == (
        [key_id(KEY)],
        ("signature",),
    )
    assert keys.key_file.keys == (enrolled(KEY),)
    assert bench.notices() == []


def test_a_look_whose_key_file_fails_is_a_failure(tmp_path: Path) -> None:
    keys = keys_of((KEY,), (KEY,))
    bench = _bench(tmp_path, keys)
    keys.key_file.fail = BROKEN
    assert bench.act("key.took") == BROKEN


# key.list


def test_the_list_gives_the_keys_taken_the_anchor_and_the_proofs(
    tmp_path: Path,
) -> None:
    keys = keys_of((KEY,), (KEY,))
    bench = _bench(tmp_path, keys)
    found = run(_list(bench.bench))
    assert isinstance(found, records.KeyListReturns), found
    assert [key.id for key in found.keys] == [key_id(KEY)]
    assert (found.anchors, found.proofs) == (("store",), ("signature",))


def test_with_no_keys_of_its_own_the_list_is_empty(tmp_path: Path) -> None:
    # As in the reader, which takes no key.
    bench = chat_bench(tmp_path)
    found = run(_list(bench))
    assert isinstance(found, records.KeyListReturns), found
    assert (found.keys, found.anchors, found.proofs) == ((), (), ("presence", "code"))


async def _list(bench: ChatBench) -> records.KeyListReturns | Failure:
    return await key_list(bench.context, records.KeyListParams())


def test_the_enrolment_s_life_spans_a_touch_id_prompt() -> None:
    assert timedelta(minutes=5) == ENROLMENT_LIFE
