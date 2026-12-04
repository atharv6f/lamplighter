"""The trial script's socket client against a made-up service on a real socket.

The made-up service speaks the frames of `chat`: it attaches each hello to
one session, acks each line, and, as told, shows a reply and marks it
sent in a made-up store, or ends the connection as a kill would. Time
runs a thousand times faster than the client's seconds.
"""

import asyncio
import dataclasses
import json
from collections.abc import Awaitable, Callable
from pathlib import Path

from lamplighter.app.socket_client import read_frame, write_frame
from lamplighter.ports import Outbound, inbound_event_id, out_id_for
from scripts.trial.socket_client import (
    MOST_SENDS,
    RESEND_S,
    TRY_S,
    Line,
    Talk,
    line_done,
    say,
)
from tests.fake_clock import FakeClock
from tests.invariants import OutboxRow, Saved
from tests.service_table.scripted_terminal import Connect, Frame, at_socket
from tests.test_invariants import REPLY_SEQ, SESSION, clean

LINE = Line("m1", "A made-up line.")
REPLY = "A made-up reply."


class QuickClock(FakeClock):
    """A fake clock whose sleep also waits for real, a thousand times shorter."""

    async def sleep(self, seconds: float) -> None:
        await super().sleep(seconds)
        await asyncio.sleep(seconds / 1000)


class MadeUpService:
    """One session's service. `tries` lists what each connection does in turn.

    A try is "reply": ack the line, show the reply, then mark it sent;
    "odd": the same, with a frame of a kind no message has first; "kill":
    ack the line, then end the connection; "silent": ack nothing and wait;
    "late": ack the line, and write the reply only as the client next reads
    the store, so the store says sent before the client has read it;
    "refuse": refuse the hello. Once the list runs out, each further
    connection replies. `saved` is the store the client reads.
    """

    def __init__(self, tries: list[str]) -> None:
        self.tries = tries
        self.connections = 0
        self.lines: list[Frame] = []
        self.saved = _store(done=False)
        self._late: asyncio.StreamWriter | None = None

    def read(self) -> Saved:
        if self._late is not None:
            # Written without waiting, as the client reads the store.
            self._late.write(json.dumps(_show(REPLY)).encode() + b"\n")
            self._late = None
            self.saved = _store(done=True)
        return self.saved

    async def serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self.connections += 1
        what = self.tries.pop(0) if self.tries else "reply"
        await read_frame(reader)
        if what == "refuse":
            await write_frame(writer, {"type": "refused", "text": "No."})
            writer.close()
            return
        await write_frame(writer, {"type": "attached", "session": SESSION, "lines": []})
        line = await read_frame(reader)
        assert line is not None
        self.lines.append(line)
        if what != "silent":
            await write_frame(writer, {"type": "ack", "id": line["id"]})
        if what == "kill":
            writer.close()
            return
        if what == "odd":
            await write_frame(writer, {**_show("Odd."), "kind": "banner"})
        if what in ("reply", "odd"):
            await self._reply(writer)
        if what == "late":
            self._late = writer
        await reader.read()

    async def _reply(self, writer: asyncio.StreamWriter) -> None:
        # As the sender does: the frame is written before the row is marked.
        await write_frame(writer, _show(REPLY))
        await write_frame(writer, {"type": "prompt"})
        self.saved = _store(done=True)


def _show(text: str, again: bool = False) -> Frame:
    return {"type": "show", "kind": "reply", "text": text, "maybe_duplicate": again}


def _store(done: bool) -> Saved:
    # The checker's clean run, whose first line is m1: its run has ended,
    # and its reply's row is sent once `done`.
    saved, _ = clean()
    question, reply = saved.outbox
    state = "sent" if done else "pending"
    return dataclasses.replace(saved, outbox=(question, OutboxRow(reply.out, state)))


async def _with_service(
    folder: Path,
    service: MadeUpService,
    use: Callable[[Connect], Awaitable[bool]],
) -> bool:
    path = folder / "s.sock"
    server = await asyncio.start_unix_server(service.serve, path)
    try:
        return await use(at_socket(path))
    finally:
        server.close()


def _say(folder: Path, service: MadeUpService, clock: FakeClock, talk: Talk) -> bool:
    return asyncio.run(
        _with_service(
            folder,
            service,
            lambda connect: say(connect, clock, service.read, talk, LINE),
        )
    )


def _shown_reply() -> Outbound:
    return Outbound(out_id="", session_id=SESSION, kind="reply", text=REPLY)


def test_a_line_whose_run_ends_is_taken_once_and_its_reply_shown(
    short_tmp: Path,
) -> None:
    service, clock, talk = MadeUpService([]), QuickClock(), Talk()
    assert _say(short_tmp, service, clock, talk)
    assert talk == Talk(SESSION, ["m1"], [_shown_reply()])
    assert service.lines == [{"type": "line", "id": "m1", "text": LINE.text}]
    assert RESEND_S not in clock.slept


def test_a_line_killed_before_its_reply_is_sent_again_with_the_same_id(
    short_tmp: Path,
) -> None:
    service, clock, talk = MadeUpService(["kill"]), QuickClock(), Talk()
    assert _say(short_tmp, service, clock, talk)
    assert talk.taken == ["m1"]
    assert talk.shown == [_shown_reply()]
    assert [line["id"] for line in service.lines] == ["m1", "m1"]
    assert clock.slept.count(RESEND_S) == 1
    # The killed try ended with its connection, not at its bound.
    assert sum(clock.slept) < TRY_S


def test_a_service_that_is_down_is_tried_again_ten_seconds_later(
    short_tmp: Path,
) -> None:
    service, clock, talk = MadeUpService(["refuse", "refuse"]), QuickClock(), Talk()
    assert _say(short_tmp, service, clock, talk)
    assert clock.slept.count(RESEND_S) == 2
    assert service.connections == 3


def test_a_line_is_sent_at_most_thirty_times(short_tmp: Path) -> None:
    service = MadeUpService(["refuse"] * (MOST_SENDS + 1))
    clock, talk = QuickClock(), Talk()
    assert not _say(short_tmp, service, clock, talk)
    assert service.connections == MOST_SENDS
    assert clock.slept.count(RESEND_S) == MOST_SENDS - 1


def test_no_socket_at_all_is_tried_thirty_times(short_tmp: Path) -> None:
    clock, talk = QuickClock(), Talk()
    missing = at_socket(short_tmp / "none.sock")
    store = _store(done=True)
    assert not asyncio.run(say(missing, clock, lambda: store, talk, LINE))
    assert clock.slept == [RESEND_S] * (MOST_SENDS - 1)


def test_a_line_the_store_has_done_is_not_done_until_this_try_is_acked(
    short_tmp: Path,
) -> None:
    # An earlier try saved the line and its run ended, but this try's ack
    # never came: the try waits it out, and the next is acked.
    service, clock, talk = MadeUpService(["silent"]), QuickClock(), Talk()
    service.saved = _store(done=True)
    assert _say(short_tmp, service, clock, talk)
    assert talk.taken == ["m1"]
    assert service.connections == 2


def test_frames_written_before_the_store_said_done_are_still_read(
    short_tmp: Path,
) -> None:
    service, clock, talk = MadeUpService(["late"]), QuickClock(), Talk()
    assert _say(short_tmp, service, clock, talk)
    assert talk.shown == [_shown_reply()]


def test_a_show_frame_of_a_kind_no_message_has_is_not_noted(short_tmp: Path) -> None:
    service, clock, talk = MadeUpService(["odd"]), QuickClock(), Talk()
    assert _say(short_tmp, service, clock, talk)
    assert talk.shown == [_shown_reply()]


def test_a_line_is_done_once_its_run_ended_and_its_session_has_nothing_to_send() -> (
    None
):
    assert line_done(_store(done=True), SESSION, "m1")
    assert not line_done(_store(done=False), SESSION, "m1")


def test_a_line_with_no_run_of_its_own_is_not_done() -> None:
    assert not line_done(_store(done=True), SESSION, "m2")
    assert not line_done(_store(done=True), "sess-other", "m1")


def test_a_line_whose_run_has_not_ended_is_not_done() -> None:
    saved = _store(done=True)
    events = saved.events[SESSION]
    assert events[-1].type == "run_end"
    open_run = dataclasses.replace(saved, events={SESSION: events[:-1]})
    assert not line_done(open_run, SESSION, "m1")


def test_a_run_end_before_the_line_s_run_started_does_not_end_it() -> None:
    saved = _store(done=True)
    events = list(saved.events[SESSION])
    m1 = inbound_event_id("terminal", "m1")
    started = next(e for e in events if e.cause == m1)
    # The line's run starts after an earlier run's end, and has not ended.
    earlier_end = dataclasses.replace(events[-1], seq=started.seq)
    later_start = dataclasses.replace(started, seq=len(events) + 1)
    moved = [earlier_end if e is started else e for e in events[:-1]] + [later_start]
    assert not line_done(
        dataclasses.replace(saved, events={SESSION: tuple(moved)}), SESSION, "m1"
    )


def test_a_row_being_sent_is_not_yet_sent() -> None:
    saved = _store(done=True)
    question, reply = saved.outbox
    sending = dataclasses.replace(
        saved, outbox=(question, OutboxRow(reply.out, "sending"))
    )
    assert reply.out.out_id == out_id_for(SESSION, REPLY_SEQ)
    assert not line_done(sending, SESSION, "m1")
