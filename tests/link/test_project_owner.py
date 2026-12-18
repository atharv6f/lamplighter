"""The fold's cases for your acts on a session: names, folders, moves, deletes."""

from typing import Any

import pytest

from lamplighter.core import harness_texts
from lamplighter.core.event_types import (
    MESSAGE_TAKEN_BACK,
    SESSION_DELETED,
    SESSION_MOVED,
    SESSION_NAMED,
)
from lamplighter.core.link import (
    Folded,
    Outside,
    SessionFold,
    fold,
    new_fold,
    waiting_session,
)
from lamplighter.ports import (
    Event,
    Inbound,
    Sender,
    deleted_notice_id,
    service_session_id,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from tests.link.made_events import SESSION, Log, at

FOLDER = "folder-1"
EXPORTED_TO = "/Users/someone/Exports/ssssssss-req00001"


def _fold_all(state: SessionFold, *events: Event) -> Folded:
    folded = Folded(state, (), True)
    for event in events:
        folded = fold(folded.fold, event)
        assert folded.placed, event
    return folded


NOTHING_OUTSIDE = Outside()


def _new(outside: Outside = NOTHING_OUTSIDE) -> SessionFold:
    return new_fold(SESSION, outside)


def _named(log: Log, **payload: Any) -> Event:
    return log.side(SESSION_NAMED, {"session": SESSION, **payload})


def _moved(log: Log, to: str, was: str = "mac", by: str = "you") -> Event:
    payload: JsonObject = {"session": SESSION, "to": to, "was": was, "by": by}
    return log.side(SESSION_MOVED, payload)


def _session(folded: Folded) -> records.Session:
    assert folded.fold.session is not None
    return folded.fold.session


def test_a_name_sets_the_session_s_name_and_sends_the_session() -> None:
    log = Log()
    started = _fold_all(_new(), log.started())
    folded = fold(started.fold, _named(log, name="Trip plans"))
    session = _session(folded)
    assert session.name == "Trip plans"
    assert session.folder is None
    assert folded.changes == (records.SessionChange(session=session),)


def test_a_key_left_out_is_not_touched_and_a_null_one_takes_it_away() -> None:
    log = Log()
    filed = _fold_all(
        _new(), log.started(), _named(log, name="Trip plans", folder=FOLDER)
    )
    renamed = fold(filed.fold, _named(log, name="Lisbon"))
    assert (_session(renamed).name, _session(renamed).folder) == ("Lisbon", FOLDER)
    unfiled = fold(renamed.fold, _named(log, folder=None))
    assert (_session(unfiled).name, _session(unfiled).folder) == ("Lisbon", None)
    unnamed = fold(unfiled.fold, _named(log, name=None))
    assert _session(unnamed).name is None


def test_a_name_that_changes_nothing_sends_nothing() -> None:
    log = Log()
    named = _fold_all(_new(), log.started(), _named(log, name="Lisbon"))
    again = fold(named.fold, _named(log, name="Lisbon"))
    assert (again.placed, again.changes) == (True, ())


@pytest.mark.parametrize("unfit", [{"name": 7}, {"folder": ["a"]}])
def test_a_name_or_a_folder_of_the_wrong_kind_is_not_placed(
    unfit: dict[str, Any],
) -> None:
    log = Log()
    started = _fold_all(_new(), log.started())
    assert fold(started.fold, _named(log, **unfit)) == Folded(started.fold, (), False)


def test_a_session_named_and_filed_before_its_start_begins_with_both() -> None:
    log = Log()
    early = _fold_all(_new(), _named(log, name="Lisbon", folder=FOLDER))
    assert early.fold.session is None and early.changes == ()
    session = _session(fold(early.fold, log.started(channel="mac")))
    assert (session.name, session.folder) == ("Lisbon", FOLDER)


def test_a_move_sets_the_reply_place_and_marks_the_timeline() -> None:
    log = Log()
    started = _fold_all(_new(), log.started(channel="mac"))
    move = _moved(log, "phone")
    folded = fold(started.fold, move)
    session = _session(folded)
    assert (session.began_on, session.reply_place) == ("mac", "phone")
    marker = records.MarkerItem(
        id=move.event_id,
        at=move.at,
        marker="moved",
        line=records.MarkedText(
            text=harness_texts.moved_to("phone"), source="harness", unseen=(), cut=False
        ),
    )
    assert folded.changes == (
        records.SessionChange(session=session),
        records.ItemChange(session=SESSION, item=marker),
    )


def test_a_move_when_the_phone_was_unpaired_says_why() -> None:
    log = Log()
    started = _fold_all(_new(), log.started())
    folded = fold(started.fold, _moved(log, "mac", was="phone", by="unpaired"))
    marker = folded.changes[-1]
    assert isinstance(marker, records.ItemChange)
    assert isinstance(marker.item, records.MarkerItem)
    assert marker.item.line.text == harness_texts.MOVED_WHEN_UNPAIRED


@pytest.mark.parametrize(("to", "by"), [("desk", "you"), ("mac", "someone")])
def test_a_move_to_no_place_it_knows_is_not_placed(to: str, by: str) -> None:
    log = Log()
    started = _fold_all(_new(), log.started())
    unfit = _moved(log, to, by=by)
    assert fold(started.fold, unfit) == Folded(started.fold, (), False)


def test_a_session_moved_before_its_start_begins_at_its_new_place() -> None:
    log = Log()
    early = _fold_all(_new(), _moved(log, "phone"))
    assert early.fold.session is None and early.changes == ()
    session = _session(fold(early.fold, log.started(channel="mac")))
    assert (session.began_on, session.reply_place) == ("mac", "phone")


def test_a_chat_folded_after_a_move_still_began_where_its_first_message_came() -> None:
    # The place looked up outside is where a session sends now, so after a
    # move to the phone it is the phone's. A chat still began on the Mac.
    log = Log()
    session = _session(
        _fold_all(_new(Outside(place="phone")), log.started(channel="mac"))
    )
    assert (session.began_on, session.reply_place) == ("mac", "phone")


def test_a_job_s_session_began_at_its_job_s_place() -> None:
    log = Log()
    job = records.JobName(job="digest", private=False, rehearsal=False)
    session = _session(
        _fold_all(_new(Outside(job=job, place="phone")), log.started(channel="jobs"))
    )
    assert (session.began_on, session.reply_place) == ("phone", "phone")


def test_a_waiting_session_takes_its_name_folder_and_place_from_its_side_log() -> None:
    log = Log()
    side = _fold_all(
        _new(), _named(log, name="Lisbon", folder=FOLDER), _moved(log, "phone")
    ).fold
    row = Inbound(
        channel="mac",
        conversation=SESSION,
        native_id="m-1",
        sender=Sender(id="owner", verified=True),
        kind="message",
        text="Plan the trip.",
        sent_at=at(1),
        received_at=at(1),
    )
    session = waiting_session(row, side, "auto")
    assert (session.name, session.folder) == ("Lisbon", FOLDER)
    assert (session.began_on, session.reply_place) == ("mac", "phone")


def test_a_message_taken_back_is_shown_taken_back_with_no_text() -> None:
    log = Log()
    started = _fold_all(_new(), log.started(channel="mac"))
    payload: JsonObject = {
        "session": SESSION,
        "message": "item-1",
        "channel": "telegram",
        "native_id": "41",
        "sent_at": at(30),
        "text_hash": "h" * 64,
    }
    folded = fold(started.fold, log.side(MESSAGE_TAKEN_BACK, payload))
    item = records.MessageItem(
        id="item-1",
        at=at(30),
        text=records.MarkedText(text="", source="you", unseen=(), cut=False),
        sent_from="phone",
        kept=False,
        taken_back=True,
    )
    assert folded.changes == (records.ItemChange(session=SESSION, item=item),)
    assert folded.fold == started.fold


def test_a_message_taken_back_before_its_session_began_is_still_shown() -> None:
    log = Log()
    payload: JsonObject = {
        "session": SESSION,
        "message": "item-1",
        "channel": "mac",
        "native_id": "req-1",
        "sent_at": at(3),
        "text_hash": "h" * 64,
    }
    folded = fold(_new(), log.side(MESSAGE_TAKEN_BACK, payload))
    [change] = folded.changes
    assert isinstance(change, records.ItemChange)
    assert isinstance(change.item, records.MessageItem)
    assert change.item.taken_back and change.item.sent_from == "mac"


@pytest.mark.parametrize("missing", ["message", "channel", "sent_at"])
def test_a_take_back_missing_a_field_is_not_placed(missing: str) -> None:
    log = Log()
    payload: JsonObject = {
        "session": SESSION,
        "message": "item-1",
        "channel": "mac",
        "sent_at": at(3),
    }
    del payload[missing]
    state = _new()
    assert fold(state, log.side(MESSAGE_TAKEN_BACK, payload)) == Folded(
        state, (), False
    )


def _service_fold() -> tuple[Log, SessionFold]:
    log = Log(session=service_session_id())
    return log, _fold_all(
        new_fold(service_session_id(), Outside()), log.started(channel="service")
    ).fold


def _deleted(log: Log, **more: Any) -> Event:
    payload: JsonObject = {
        "session": SESSION,
        "events": 12,
        "exported_to": EXPORTED_TO,
        "out_id": "o" * 64,
        **more,
    }
    return log.own(SESSION_DELETED, payload)


def test_a_delete_says_the_session_went_and_is_its_own_notice() -> None:
    log, state = _service_fold()
    deleted = _deleted(log)
    folded = fold(state, deleted)
    notice = records.Notice(
        id=deleted_notice_id(SESSION, EXPORTED_TO),
        at=deleted.at,
        notice_kind="session_deleted",
        text=records.MarkedText(
            text=harness_texts.session_deleted(EXPORTED_TO),
            source="harness",
            unseen=(),
            cut=False,
        ),
        needs_you=False,
        out_id="o" * 64,
        to_phone=False,
    )
    assert folded.changes == (
        records.SessionDeleted(session=SESSION),
        records.NoticeChange(notice=notice),
    )


@pytest.mark.parametrize(
    "unfit", [{"session": None}, {"exported_to": 3}, {"out_id": None}]
)
def test_a_delete_that_does_not_fit_is_not_placed(unfit: dict[str, Any]) -> None:
    log, state = _service_fold()
    assert fold(state, _deleted(log, **unfit)) == Folded(state, (), False)


def test_a_delete_in_any_other_session_is_not_placed() -> None:
    log = Log()
    started = _fold_all(_new(), log.started())
    assert fold(started.fold, _deleted(log)) == Folded(started.fold, (), False)
