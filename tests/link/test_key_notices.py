"""Each key enrolled or dropped is told once; a start tells what a kill left owed."""

import asyncio

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app.link.key_notices import (
    enrolled_told,
    keys_settled,
    newest_key_notices,
    notices_change,
    owed,
    removed_told,
)
from lamplighter.app.link.tell import Told, notice_change
from lamplighter.app.signing_keys import KeysRead
from lamplighter.ports import AnchoredKeys, Event, Failure, service_session_id
from tests.fake_telling import FakeTelling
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


def _log(*told: Told) -> InMemoryEventLog:
    # The service's session, holding these notices, as acts saved them.
    log = InMemoryEventLog({}, 100_000)
    for index, each in enumerate(told):
        change = notice_change(each, f"n-{index}", AT, False)
        assert change.service is not None
        events = (change.service.started, *change.service.events)
        held = asyncio.run(log.read(service_session_id(), 0))
        assert not isinstance(held, Failure)
        new = events if not held else change.service.events
        assert not isinstance(
            asyncio.run(log.append(service_session_id(), new, len(held))), Failure
        )
    return log


def _events(log: InMemoryEventLog) -> tuple[Event, ...]:
    found = asyncio.run(log.read(service_session_id(), 0))
    assert not isinstance(found, Failure)
    return found


def _settled(keys: Keys, log: InMemoryEventLog) -> list[Told]:
    teller = FakeTelling()
    assert asyncio.run(keys_settled(keys.signing, teller, log)) is None
    return [told for _, told in teller.asked]


def test_the_newest_key_notice_of_each_key_is_found() -> None:
    log = _log(
        enrolled_told(enrolled(KEY)),
        removed_told(key_id(KEY), AT),
        enrolled_told(enrolled(OTHER_KEY)),
    )
    assert newest_key_notices(_events(log)) == {
        key_id(KEY): ("key_removed", AT),
        key_id(OTHER_KEY): ("key_enrolled", AT),
    }


def test_other_notices_are_not_key_notices() -> None:
    other = Told(kind="phone", text="made up", needs_you=False, about={"key": "k"})
    assert newest_key_notices(_events(_log(other))) == {}


def test_a_key_enrolled_and_not_told_is_owed_its_notice() -> None:
    read = KeysRead((KEY,), (enrolled(KEY),))
    assert owed(read, {}) == [enrolled_told(enrolled(KEY))]
    told = {key_id(KEY): ("key_enrolled", AT)}
    assert owed(read, told) == []


def test_a_key_told_enrolled_and_gone_is_owed_its_drop() -> None:
    told = {key_id(KEY): ("key_enrolled", AT)}
    # Gone from the anchor, or gone from the key file too.
    for read in (KeysRead((), (enrolled(KEY),)), KeysRead((), ())):
        assert owed(read, told) == [removed_told(key_id(KEY), AT)]
    assert owed(KeysRead((), ()), {key_id(KEY): ("key_removed", AT)}) == []


def test_a_key_enrolled_again_is_owed_both_its_drop_and_its_enrolment() -> None:
    read = KeysRead((KEY,), (enrolled(KEY, LATER),))
    assert owed(read, {key_id(KEY): ("key_enrolled", AT)}) == [
        removed_told(key_id(KEY), AT),
        enrolled_told(enrolled(KEY, LATER)),
    ]


def test_notices_are_saved_in_one_change_with_one_start_of_the_session() -> None:
    change = notices_change(
        [enrolled_told(enrolled(KEY)), removed_told(key_id(OTHER_KEY), None)],
        iter(("n-1", "n-2")).__next__,
        AT,
    )
    assert change.service is not None
    kinds = [event.payload["notice_kind"] for event in change.service.events]
    assert kinds == ["key_enrolled", "key_removed"]
    assert [row.place for row in change.enqueue] == ["mac", "mac"]
    assert notices_change([], iter(()).__next__, AT).service is None


def test_a_start_takes_the_keys_tells_what_is_owed_then_drops_what_left() -> None:
    # A kill after the key file was written and before the notice was
    # saved: KEY enrolled with no notice. OTHER_KEY left the anchor.
    keys = keys_of((KEY,), (KEY, OTHER_KEY))
    log = _log(enrolled_told(enrolled(OTHER_KEY)))
    told = _settled(keys, log)
    assert told == [
        removed_told(key_id(OTHER_KEY), AT),
        enrolled_told(enrolled(KEY)),
    ]
    assert keys.key_file.keys == (enrolled(KEY),)
    assert keys.signing.proofs().keys == {key_id(KEY): KEY}


def test_a_start_with_nothing_owed_tells_and_writes_nothing() -> None:
    keys = keys_of((KEY,), (KEY,))
    keys.key_file.keys = (enrolled(KEY),)
    told = _settled(keys, _log(enrolled_told(enrolled(KEY))))
    assert told == []
    assert keys.signing.proofs().for_questions == ("signature",)


def test_a_start_whose_key_file_fails_takes_no_signature_and_tells_nothing() -> None:
    keys = keys_of((KEY,), (KEY,))
    keys.key_file.fail = BROKEN
    assert _settled(keys, _log()) == []
    proofs = keys.signing.proofs()
    assert (proofs.for_questions, proofs.keys) == (("signature",), {})


def test_a_start_whose_anchor_cannot_be_checked_tells_and_drops_nothing() -> None:
    # The key was told enrolled; the anchor's folder cannot be trusted now.
    keys = keys_of((), (KEY,))
    keys.anchor.held = AnchoredKeys((), ("Others can write it.",), checked=False)
    assert _settled(keys, _log(enrolled_told(enrolled(KEY)))) == []
    assert keys.key_file.keys == (enrolled(KEY),)
    assert keys.signing.proofs().for_questions == ("signature",)


def test_a_start_whose_notice_fails_drops_nothing() -> None:
    # Told first, dropped after: the next start tells it again.
    keys = keys_of((), (KEY,))
    teller = FakeTelling(failure=BROKEN)
    log = _log(enrolled_told(enrolled(KEY)))
    assert asyncio.run(keys_settled(keys.signing, teller, log)) == BROKEN
    assert keys.key_file.keys == (enrolled(KEY),)


def test_a_start_that_cannot_drop_a_gone_key_from_the_file_logs_it_and_goes_on(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # The anchor decides: the key file still naming the gone key changes
    # nothing taken, so the start goes on and the next one drops it.
    keys = keys_of((KEY,), (KEY, OTHER_KEY))
    log = _log(enrolled_told(enrolled(OTHER_KEY)))

    class FileBreaksOnTelling(FakeTelling):
        async def tell(self, told: Told) -> Failure | None:
            keys.key_file.fail = BROKEN
            return await super().tell(told)

    assert asyncio.run(keys_settled(keys.signing, FileBreaksOnTelling(), log)) is None
    assert BROKEN.message in caplog.text
    assert keys.signing.proofs().keys == {key_id(KEY): KEY}


def test_a_start_logs_what_the_anchor_did_not_take(
    caplog: pytest.LogCaptureFixture,
) -> None:
    keys = keys_of((KEY,), ())
    keys.anchor.held = AnchoredKeys((KEY,), ("A stray file.",))
    _settled(keys, _log())
    assert "A stray file." in str(caplog.text)
