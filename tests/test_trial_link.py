"""The trial script's chat client on the owner link, against a made-up service.

The made-up service is in memory. A test gives its answer to each act,
shows a reply into the watch, or ends the connection as a kill would. The
store the client reads is a made-up one that the test moves on.
"""

import asyncio
import dataclasses

from lamplighter.ports import (
    Event,
    Outbound,
    event_id_for,
    inbound_event_id,
    out_id_for,
    session_id_for,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, connection_ended, refusal
from scripts.trial.link_client import (
    CHANNEL,
    MOST_SENDS,
    RESEND_S,
    TRY_S,
    Line,
    Talk,
    line_done,
    say,
)
from tests.fake_clock import FakeClock
from tests.footer_kit import passed
from tests.invariants import OutboxRow, Saved
from tests.made_up_link import MadeUpConnection, MadeUpLink

LINE = Line("m1", "A made-up line.")
SESSION = session_id_for(CHANNEL, "m1")
REPLY = "A made-up reply."
REPLY_OUT = out_id_for(SESSION, 4)
CHILD = "c" + "1" * 24
AT = "2026-11-26T07:30:00.000Z"
# Far more real time than any test here takes.
REAL_BOUND_S = 30.0


class QuickClock(FakeClock):
    """A fake clock whose sleep also waits for real, a thousand times shorter."""

    async def sleep(self, seconds: float) -> None:
        await super().sleep(seconds)
        await asyncio.sleep(seconds / 1000)


def _event(seq: int, kind: str, cause: str | None = None) -> Event:
    return Event(
        session_id=SESSION,
        seq=seq,
        pos=seq,
        event_id=event_id_for(SESSION, seq),
        type=kind,
        v=1,
        payload={},
        at=AT,
        run_id=None if kind == "session_started" else "run-1",
        step=None,
        duration_ms=None,
        cause=cause,
    )


def _store(ended: bool = True, state: str = "pending") -> Saved:
    # The line's run, ended or not, and its reply's row in `state`.
    m1 = inbound_event_id(CHANNEL, "m1")
    events = [_event(1, "session_started"), _event(2, "run_started", m1)]
    if ended:
        events.append(_event(3, "run_end"))
    reply = Outbound(out_id=REPLY_OUT, session_id=SESSION, kind="reply", text=REPLY)
    return Saved(events={SESSION: tuple(events)}, outbox=(OutboxRow(reply, state),))


class Service:
    """The made-up service and its store: a reply goes to sent at its receipt."""

    def __init__(self) -> None:
        self.link = MadeUpLink(answer=self._answer)
        self.saved = _store(state="pending")
        # Each act's answer in turn, by the test: "cut" ends the connection
        # before the act is saved, "kill" once it is, "show" shows the
        # reply once it is.
        self.tries: list[str] = []

    def read(self) -> Saved:
        return self.saved

    def _answer(
        self, connection: MadeUpConnection, call: str, params: JsonObject
    ) -> JsonObject | Refusal | None:
        if call == "delivery.shown":
            if params["out_id"] == REPLY_OUT:
                self.saved = _store(state="sent")
            return None
        what = self.tries.pop(0) if self.tries else "show"
        if what == "cut":
            connection.end()
            return connection_ended()
        if what == "kill":
            connection.end()
        if what == "show":
            self.link.show(SESSION, REPLY, REPLY_OUT)
        return {"kept": False}


def _say(service: Service, clock: FakeClock, talk: Talk) -> bool:
    chat = say(service.link.connect, clock, service.read, talk, LINE)
    # A client that never gives up fails here rather than hanging.
    return asyncio.run(asyncio.wait_for(chat, REAL_BOUND_S))


def _noted(maybe_duplicate: bool = False) -> Outbound:
    return Outbound(
        out_id=REPLY_OUT,
        session_id=SESSION,
        kind="reply",
        text=REPLY,
        maybe_duplicate=maybe_duplicate,
    )


def test_a_line_whose_run_ends_is_taken_once_and_its_reply_noted_and_marked() -> None:
    service, clock, talk = Service(), QuickClock(), Talk()
    assert _say(service, clock, talk)
    assert (talk.session_id, talk.taken, talk.shown) == (SESSION, ["m1"], [_noted()])
    assert service.link.acts == [
        ("session.start", "m1"),
        ("delivery.shown", f"shown-{REPLY_OUT}"),
    ]
    assert service.link.receipts == [REPLY_OUT]
    assert RESEND_S not in clock.slept


def test_a_start_cut_off_before_it_was_saved_is_sent_again_with_the_same_id() -> None:
    service, clock, talk = Service(), QuickClock(), Talk()
    service.tries = ["cut"]
    assert _say(service, clock, talk)
    starts = [("session.start", "m1")] * 2
    assert [act for act in service.link.acts if act[0] != "delivery.shown"] == starts
    assert talk.taken == ["m1"]
    assert talk.shown == [_noted()]
    assert clock.slept.count(RESEND_S) == 1


def test_a_line_taken_before_a_kill_is_not_sent_again_and_its_reply_is_not_lost() -> (
    None
):
    # The service saves the line and is killed; the reply comes while the
    # script waits, and its next watch replays it from the place it had.
    service, clock, talk = Service(), QuickClock(), Talk()
    service.tries = ["kill"]
    connect = service.link.connect

    def reply_comes_after_the_kill() -> MadeUpConnection:
        if service.link.hellos == 1:
            service.link.show(SESSION, REPLY, REPLY_OUT)
        return connect()

    chat = say(reply_comes_after_the_kill, clock, service.read, talk, LINE)
    assert asyncio.run(asyncio.wait_for(chat, REAL_BOUND_S))
    assert service.link.lines() == ["m1"]
    assert talk.shown == [_noted()]
    assert service.link.watched_from == [None, 0]
    # The killed try ended with its connection, not at its bound.
    assert sum(clock.slept) < TRY_S


def test_a_receipt_cut_off_is_sent_again_first_at_the_next_try() -> None:
    service, clock, talk = Service(), QuickClock(), Talk()
    answer = service.link.answer

    def receipt_cut_once(
        connection: MadeUpConnection, call: str, params: JsonObject
    ) -> JsonObject | Refusal | None:
        if call == "delivery.shown" and service.link.hellos == 1:
            connection.end()
            return connection_ended()
        return answer(connection, call, params)

    service.link.answer = receipt_cut_once
    assert _say(service, clock, talk)
    shown = ("delivery.shown", f"shown-{REPLY_OUT}")
    assert service.link.acts == [("session.start", "m1"), shown, shown]
    assert service.link.receipts == [REPLY_OUT]
    assert talk.shown == [_noted()]


def test_a_refused_hello_is_tried_again_ten_seconds_later() -> None:
    service, clock, talk = Service(), QuickClock(), Talk()
    service.link.refuse_hellos = 2
    assert _say(service, clock, talk)
    assert clock.slept.count(RESEND_S) == 2
    assert service.link.hellos == 3


def test_a_line_is_sent_at_most_thirty_times() -> None:
    service, clock, talk = Service(), QuickClock(), Talk()
    service.link.refuse_hellos = MOST_SENDS + 1
    assert not _say(service, clock, talk)
    assert service.link.hellos == MOST_SENDS
    assert clock.slept.count(RESEND_S) == MOST_SENDS - 1


def test_a_line_the_store_has_done_is_not_done_until_the_service_takes_it() -> None:
    # The store says the line's run ended, but its act was cut off: the
    # next try sends it again, and only that one is done.
    service, clock, talk = Service(), QuickClock(), Talk()
    service.saved = _store(state="sent")
    service.tries = ["cut", "taken"]
    assert _say(service, clock, talk)
    assert talk.taken == ["m1"]
    assert service.link.hellos == 2


def test_a_refused_line_is_not_taken() -> None:
    service, clock, talk = Service(), QuickClock(), Talk()
    service.link.answer = lambda connection, call, params: refusal("bad_request", "No.")
    assert not _say(service, clock, talk)
    assert talk.taken == []


def test_a_second_showing_is_noted_as_one() -> None:
    service, clock, talk = Service(), QuickClock(), Talk()
    service.tries = ["taken"]
    service.link.show(SESSION, REPLY, REPLY_OUT, maybe_repeat=True)
    # The talk's watch starts from the stream's start, so it brings the showing.
    talk.after_pos = 0
    assert _say(service, clock, talk)
    assert talk.shown == [_noted(maybe_duplicate=True)]


def test_a_reply_brought_twice_is_noted_and_marked_once() -> None:
    service, clock, talk = Service(), QuickClock(), Talk()
    service.tries = ["taken"]
    service.link.show(SESSION, REPLY, REPLY_OUT)
    service.link.show(SESSION, REPLY, REPLY_OUT)
    talk.after_pos = 0
    assert _say(service, clock, talk)
    assert talk.shown == [_noted()]
    assert service.link.receipts == [REPLY_OUT]


def test_a_reply_is_noted_with_its_footer_under_it() -> None:
    service, clock, talk = Service(), QuickClock(), Talk()
    service.tries = ["taken"]
    service.link.show(SESSION, passed(REPLY), REPLY_OUT)
    talk.after_pos = 0
    assert _say(service, clock, talk)
    assert talk.shown == [dataclasses.replace(_noted(), text=passed(REPLY))]


def test_only_the_chat_s_replies_and_its_childs_are_noted() -> None:
    service, clock, talk = Service(), QuickClock(), Talk()
    service.tries = ["taken"]
    service.link.parents = {CHILD: SESSION, "sess-other": None}
    child_out = out_id_for(CHILD, 2)
    service.link.show("sess-other", "Not yours.", out_id_for("sess-other", 2))
    service.link.show("sess-gone", "Gone.", out_id_for("sess-gone", 2))
    service.link.show(SESSION, "Held.", out_id_for(SESSION, 9), held=True)
    service.link.show(CHILD, "The child's.", child_out, kind="notice")
    service.link.show(SESSION, REPLY, REPLY_OUT)
    talk.after_pos = 0
    assert _say(service, clock, talk)
    child = Outbound(
        out_id=child_out, session_id=CHILD, kind="notice", text="The child's."
    )
    assert talk.shown == [child, _noted()]
    assert service.link.receipts == [child_out, REPLY_OUT]


def test_a_line_is_done_once_its_run_ended_and_its_session_has_nothing_to_send() -> (
    None
):
    assert line_done(_store(state="sent"), SESSION, "m1")
    assert not line_done(_store(state="pending"), SESSION, "m1")
    assert not line_done(_store(state="sending"), SESSION, "m1")


def test_a_line_with_no_run_of_its_own_is_not_done() -> None:
    assert not line_done(_store(state="sent"), SESSION, "m2")
    assert not line_done(_store(state="sent"), "sess-other", "m1")


def test_a_line_whose_run_has_not_ended_is_not_done() -> None:
    assert not line_done(_store(ended=False, state="sent"), SESSION, "m1")


def test_a_run_end_before_the_line_s_run_started_does_not_end_it() -> None:
    saved = _store(ended=False, state="sent")
    m1 = inbound_event_id(CHANNEL, "m1")
    # An earlier run's end, then the line's run start, which has not ended.
    events = (
        _event(1, "session_started"),
        _event(2, "run_end"),
        _event(3, "run_started", m1),
    )
    assert not line_done(
        dataclasses.replace(saved, events={SESSION: events}), SESSION, "m1"
    )


def test_a_row_of_another_session_left_to_send_does_not_hold_a_line() -> None:
    # A job's result waits for a chat on its own session.
    saved = _store(state="sent")
    waiting = dataclasses.replace(saved.outbox[0].out, session_id="sess-job")
    rows = (*saved.outbox, OutboxRow(waiting, "pending"))
    assert line_done(dataclasses.replace(saved, outbox=rows), SESSION, "m1")
