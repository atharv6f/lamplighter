"""The outbox's newer promises, on every outbox: questions and stamps, rows given
up, and the lookups by native id, by approval id and by session."""

import dataclasses
from datetime import timedelta
from typing import Any, cast

import pytest

from lamplighter.ports import (
    ApprovalAsk,
    DeliveryReceipt,
    Failure,
    Outbound,
    Outbox,
    OutboxRow,
    Stamp,
    out_id_for,
    utc_text,
)
from tests.contract.stores import Stores
from tests.contract.test_outbox import (
    CLEAN,
    RECEIPT,
    due,
    failure_of,
    ok,
    reply,
    run,
)
from tests.fake_clock import FakeClock

ASK = ApprovalAsk(
    approval_id="appr-1",
    summary="Delete the made-up file notes.txt.",
    code_reason="cannot_undo",
    expires_at="2026-11-26T08:35:13.000Z",
)
STAMP = Stamp(
    sent_at="2026-11-26T07:30:00.000Z",
    seen_at="2026-11-26T07:30:01.000Z",
    job_id=None,
    catch_up=False,
)
SHOWN = DeliveryReceipt(
    at="2026-11-26T07:35:13.000Z", channel="telegram", native_ids=("m:1:7", "m:1:8")
)


@pytest.fixture
def outbox(stores: Stores) -> Outbox:
    return stores.outbox()


def question(
    seq: int, approval: ApprovalAsk = ASK, session: str = "sess-a"
) -> Outbound:
    return Outbound(
        out_id=out_id_for(session, seq),
        session_id=session,
        kind="approval_request",
        text="May I delete the made-up file notes.txt?",
        approval=approval,
    )


def sending(outbox: Outbox, out: Outbound) -> str:
    ok(run(outbox.enqueue(out)))
    ok(run(outbox.start_send(out.out_id)))
    return out.out_id


def test_a_question_and_a_stamped_reply_are_due_with_every_field(
    outbox: Outbox,
) -> None:
    stamped = dataclasses.replace(reply(5), stamp=STAMP)
    ok(run(outbox.enqueue(question(3))))
    ok(run(outbox.enqueue(stamped)))
    assert due(outbox) == (question(3), stamped)


@pytest.mark.parametrize(
    "out",
    [
        dataclasses.replace(question(3), approval=None),
        dataclasses.replace(reply(3), approval=ASK),
        dataclasses.replace(question(3), stamp=STAMP),
        dataclasses.replace(reply(3), kind="notice", stamp=STAMP),
        question(3, dataclasses.replace(ASK, approval_id="not an id")),
        question(3, dataclasses.replace(ASK, summary="")),
        question(3, dataclasses.replace(ASK, expires_at="tomorrow")),
        dataclasses.replace(reply(3), stamp=dataclasses.replace(STAMP, seen_at="")),
        dataclasses.replace(reply(3), place=cast(Any, "desk")),
    ],
    ids=[
        "question without its approval",
        "reply with an approval",
        "question with a stamp",
        "notice with a stamp",
        "approval id breaks the rule",
        "empty summary",
        "expiry not a saved time",
        "stamp time not a saved time",
        "place neither Mac nor phone",
    ],
)
def test_a_message_that_breaks_the_rules_of_its_kind_is_refused(
    outbox: Outbox, out: Outbound
) -> None:
    assert failure_of(run(outbox.enqueue(out))).kind == "invalid_input"
    assert due(outbox) == ()


def test_a_row_given_up_is_never_due_again(outbox: Outbox) -> None:
    out_id = sending(outbox, reply(3))
    ok(run(outbox.give_up(out_id, "The channel refused the message.")))
    assert due(outbox) == ()
    ok(run(outbox.give_up(out_id, "The channel refused the message.")))


def test_a_row_given_up_cannot_be_sent_failed_or_given_up_for_another_reason(
    outbox: Outbox,
) -> None:
    out_id = sending(outbox, reply(3))
    ok(run(outbox.give_up(out_id, "The channel refused the message.")))
    for result in (
        run(outbox.start_send(out_id)),
        run(outbox.mark_sent(out_id, RECEIPT)),
        run(outbox.mark_failed(out_id, CLEAN)),
        run(outbox.give_up(out_id, "Another reason.")),
    ):
        assert failure_of(result).kind == "conflict"
    assert due(outbox) == ()


def test_only_a_row_being_sent_can_be_given_up(outbox: Outbox) -> None:
    ok(run(outbox.enqueue(reply(3))))
    ok(run(outbox.enqueue(reply(5))))
    sent = sending(outbox, reply(5))
    ok(run(outbox.mark_sent(sent, RECEIPT)))
    for out_id in (out_id_for("sess-a", 3), sent):
        assert failure_of(run(outbox.give_up(out_id, "Refused."))).kind == "conflict"
    assert [out.out_id for out in due(outbox)] == [out_id_for("sess-a", 3)]


def test_giving_up_an_unknown_row_or_without_a_reason_is_invalid_input(
    outbox: Outbox,
) -> None:
    out_id = sending(outbox, reply(3))
    unknown = out_id_for("sess-a", 99)
    assert failure_of(run(outbox.give_up(unknown, "Refused."))).kind == "invalid_input"
    for reason in ("", "x" * 501):
        assert failure_of(run(outbox.give_up(out_id, reason))).kind == "invalid_input"
    assert [out.maybe_duplicate for out in due(outbox)] == [True]


def test_each_native_id_of_a_receipt_finds_its_session(outbox: Outbox) -> None:
    out_id = sending(outbox, reply(3, session="sess-b"))
    ok(run(outbox.mark_sent(out_id, SHOWN)))
    assert run(outbox.session_of("telegram", "m:1:7")) == "sess-b"
    assert run(outbox.session_of("telegram", "m:1:8")) == "sess-b"
    assert run(outbox.session_of("telegram", "m:1:9")) is None
    assert run(outbox.session_of("terminal", "m:1:7")) is None


def test_a_native_id_already_in_another_receipt_is_a_conflict(outbox: Outbox) -> None:
    first = sending(outbox, reply(3, session="sess-b"))
    ok(run(outbox.mark_sent(first, SHOWN)))
    second = sending(outbox, reply(5))
    found = run(
        outbox.mark_sent(
            second, dataclasses.replace(SHOWN, native_ids=("m:1:8", "m:1:9"))
        )
    )
    assert failure_of(found).kind == "conflict"
    assert [out.out_id for out in due(outbox)] == [second]
    assert run(outbox.session_of("telegram", "m:1:9")) is None
    assert run(outbox.session_of("telegram", "m:1:8")) == "sess-b"


@pytest.mark.parametrize(
    "receipt",
    [
        dataclasses.replace(SHOWN, channel=None),
        dataclasses.replace(SHOWN, channel="Not A Channel"),
        dataclasses.replace(SHOWN, native_ids=("m:1:7", "m:1:7")),
        dataclasses.replace(SHOWN, native_ids=("",)),
    ],
    ids=["ids with no channel", "channel breaks the rule", "an id twice", "empty id"],
)
def test_a_receipt_that_breaks_the_rules_of_its_ids_is_refused(
    outbox: Outbox, receipt: DeliveryReceipt
) -> None:
    out_id = sending(outbox, reply(3))
    assert failure_of(run(outbox.mark_sent(out_id, receipt))).kind == "invalid_input"
    assert [out.out_id for out in due(outbox)] == [out_id]


def test_a_second_mark_with_the_same_receipt_writes_nothing_more(
    outbox: Outbox,
) -> None:
    out_id = sending(outbox, reply(3))
    ok(run(outbox.mark_sent(out_id, SHOWN)))
    ok(run(outbox.mark_sent(out_id, SHOWN)))
    assert run(outbox.session_of("telegram", "m:1:7")) == "sess-a"


def test_an_approval_id_finds_the_session_of_its_question(outbox: Outbox) -> None:
    ok(run(outbox.enqueue(question(3, session="sess-b"))))
    other = dataclasses.replace(ASK, approval_id="appr-2")
    ok(run(outbox.enqueue(question(4, other))))
    assert run(outbox.session_of_approval("appr-1")) == "sess-b"
    assert run(outbox.session_of_approval("appr-2")) == "sess-a"
    assert run(outbox.session_of_approval("appr-3")) is None


def test_the_rows_of_a_session_say_where_each_stands_oldest_first(
    outbox: Outbox, clock: FakeClock
) -> None:
    enqueued_at = "2026-11-26T07:35:12.345Z"
    ok(run(outbox.enqueue(reply(3))))
    ok(run(outbox.enqueue(reply(4, session="sess-b"))))
    ok(run(outbox.enqueue(reply(5))))
    ok(run(outbox.enqueue(reply(7))))
    run(clock.sleep(2))
    ok(run(outbox.start_send(out_id_for("sess-a", 5))))
    ok(run(outbox.give_up(out_id_for("sess-a", 5), "Refused.")))
    ok(run(outbox.start_send(out_id_for("sess-a", 7))))
    ok(run(outbox.mark_sent(out_id_for("sess-a", 7), RECEIPT)))
    assert run(outbox.rows_of("sess-a")) == (
        OutboxRow(
            out_id_for("sess-a", 3), "sess-a", "pending", None, enqueued_at, None
        ),
        OutboxRow(
            out_id_for("sess-a", 5), "sess-a", "given_up", "Refused.", enqueued_at, None
        ),
        OutboxRow(
            out_id_for("sess-a", 7),
            "sess-a",
            "sent",
            None,
            enqueued_at,
            "2026-11-26T07:35:14.345Z",
        ),
    )
    assert run(outbox.rows_of("sess-c")) == ()


def test_a_row_never_enqueued_is_none(outbox: Outbox) -> None:
    assert run(outbox.row(out_id_for("sess-a", 1))) is None
    ok(run(outbox.enqueue(reply(1))))
    assert run(outbox.row(out_id_for("sess-a", 2))) is None


def test_a_row_is_found_pending_then_sent_beside_another(outbox: Outbox) -> None:
    other = reply(1, session="sess-b")
    first = reply(1)
    ok(run(outbox.enqueue(other)))
    ok(run(outbox.enqueue(first)))
    found = run(outbox.row(first.out_id))
    assert isinstance(found, OutboxRow), found
    assert (found.state, found.sent_at) == ("pending", None)
    ok(run(outbox.start_send(first.out_id)))
    ok(run(outbox.mark_sent(first.out_id, RECEIPT)))
    sent = run(outbox.row(first.out_id))
    assert isinstance(sent, OutboxRow), sent
    assert sent.state == "sent" and sent.sent_at is not None
    assert run(outbox.rows_of("sess-a")) == (sent,)


@pytest.mark.parametrize("place", ["mac", "phone"])
def test_a_row_keeps_the_place_it_names(outbox: Outbox, place: str) -> None:
    placed = dataclasses.replace(reply(1), kind="notice", place=place)
    ok(run(outbox.enqueue(placed)))
    assert [out.place for out in due(outbox)] == [place]
    found = run(outbox.row(placed.out_id))
    assert isinstance(found, OutboxRow), found
    assert (found.session_id, found.place) == ("sess-a", place)
    assert run(outbox.rows_of("sess-a")) == (found,)


def test_a_row_that_names_no_place_says_so(outbox: Outbox) -> None:
    ok(run(outbox.enqueue(reply(1, session="sess-b"))))
    found = run(outbox.row(out_id_for("sess-b", 1)))
    assert isinstance(found, OutboxRow), found
    assert (found.session_id, found.place) == ("sess-b", None)


def sent_at(
    stores: Stores, outbox: Outbox, out: Outbound, receipt: DeliveryReceipt
) -> str:
    """Send `out` one minute after the last, and give when it was marked sent."""
    stores.clock.wall += timedelta(minutes=1)
    ok(run(outbox.enqueue(out)))
    ok(run(outbox.start_send(out.out_id)))
    ok(run(outbox.mark_sent(out.out_id, receipt)))
    return utc_text(stores.clock.wall)


def test_the_rows_sent_in_a_period_come_in_the_order_sent_with_their_channel(
    stores: Stores, outbox: Outbox
) -> None:
    def by_phone(native_id: str) -> DeliveryReceipt:
        return DeliveryReceipt(
            at=RECEIPT.at, channel="telegram", native_ids=(native_id,)
        )

    first = sent_at(stores, outbox, reply(1), by_phone("41"))
    sent_at(stores, outbox, reply(2), RECEIPT)
    last = sent_at(stores, outbox, reply(1, session="sess-b"), by_phone("42"))
    ok(run(outbox.enqueue(reply(3))))
    found = run(outbox.sent_between(first, last))
    assert not isinstance(found, Failure), found
    assert [(sent.row.out_id, sent.channel) for sent in found] == [
        (out_id_for("sess-a", 1), "telegram"),
        (out_id_for("sess-a", 2), None),
    ]
    assert all(sent.row.state == "sent" for sent in found)
    everything = run(outbox.sent_between(first, "9999-12-31T00:00:00.000Z"))
    assert not isinstance(everything, Failure), everything
    assert len(everything) == 3
