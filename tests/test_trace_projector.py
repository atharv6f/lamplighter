"""One pass of the projector, on logs made up by hand."""

import asyncio
from collections.abc import Coroutine
from typing import Any

import pytest

from lamplighter.adapters.in_memory import InMemoryBlobStore, InMemoryTraceCursor
from lamplighter.core.run_spans import spans_of_run
from lamplighter.core.trace_projector import PassDone, TraceProjector
from lamplighter.ports import (
    SESSION_ATTRIBUTE,
    CursorMark,
    Failure,
    JsonObject,
    JsonValue,
    Span,
    service_session_id,
    side_log_id,
)
from tests.projector_kit import BUSY, DOWN, ListedLog, TroubledSink
from tests.span_kit import MadeUpRun, plain_run
from tests.trace_place_kit import ListedFolders


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


class RecordedCursor:
    """The in-memory cursor, with each call written down."""

    def __init__(self, calls: list[str]) -> None:
        self.inner = InMemoryTraceCursor()
        self.calls = calls

    async def read(self) -> CursorMark | Failure:
        self.calls.append("cursor.read")
        return await self.inner.read()

    async def move(self, seen: CursorMark, to: int) -> bool | Failure:
        self.calls.append(f"cursor.move {seen.pos} {seen.resets} {to}")
        return await self.inner.move(seen, to)

    async def reset(self) -> Failure | None:
        self.calls.append("cursor.reset")
        return await self.inner.reset()


class Setup:
    """A log, a recording sink and cursor, and a projector on them."""

    def __init__(self, run_of: MadeUpRun, per_pass: int = 200) -> None:
        self.calls: list[str] = []
        self.events = run_of.log.events
        self.log = ListedLog(self.events, self.calls)
        self.sink = TroubledSink(self.calls)
        self.folders = ListedFolders()
        self.cursor = RecordedCursor(self.calls)
        self.projector = TraceProjector(
            self.log,
            InMemoryBlobStore(1_000_000),
            self.folders,
            self.sink,
            self.cursor,
            per_pass,
        )

    def run_pass(self) -> PassDone | Failure:
        return run(self.projector.run_pass())

    def mark(self) -> CursorMark:
        found = run(self.cursor.inner.read())
        assert isinstance(found, CursorMark)
        return found

    def truth(self) -> dict[str, Span]:
        return {m.span.span_id: m.span for m in spans_of_run(self.events)}

    def held(self) -> dict[str, Span]:
        return {span.span_id: span for span in self.sink.store.held}


def open_run() -> MadeUpRun:
    """A run whose first step is done and whose second is under way."""
    run_of = plain_run()
    log = run_of.log
    other = log.run(session="sess-b")
    other.start()
    other.answered()
    other.end()
    return run_of


def test_a_pass_reads_the_cursor_the_log_exports_once_and_moves() -> None:
    made = Setup(plain_run())

    assert made.run_pass() == PassDone(events=11, spans=6, pos=11)
    assert made.calls == [
        "cursor.read",
        "log.tail 0 200",
        # The chat began in this batch: which chat its spans are of, its
        # opening, its name, and all of it.
        "log.read sess-a 0",
        "log.read sess-a 0",
        f"log.read {side_log_id('sess-a')} 0",
        "log.read sess-a 0",
        "sink.clear_other_places 1",
        "sink.export 6",
        "cursor.move 0 0 11",
    ]


def test_a_pass_with_nothing_to_do_reads_the_cursor_and_the_log_only() -> None:
    made = Setup(plain_run())
    made.run_pass()
    made.calls.clear()

    assert made.run_pass() == PassDone(events=0, spans=0, pos=11)
    assert made.calls == ["cursor.read", "log.tail 11 200"]


def test_a_pass_with_events_and_no_whole_span_exports_nothing_and_moves() -> None:
    made = Setup(plain_run(), per_pass=3)

    assert made.run_pass() == PassDone(events=3, spans=0, pos=3)
    assert "sink.export 0" not in made.calls
    assert made.sink.sent == []
    assert made.calls[-1] == "cursor.move 0 0 3"


def test_an_event_with_no_run_is_read_and_counted_and_gives_no_span() -> None:
    made = Setup(plain_run(), per_pass=1)

    assert made.run_pass() == PassDone(events=1, spans=0, pos=1)
    assert made.events[0].run_id is None


def fail_cursor_read(made: Setup) -> None:
    made.cursor.inner.fail_next(BUSY)


def fail_tail(made: Setup) -> None:
    made.log.fail_next_tail(BUSY)


def fail_log_read(made: Setup) -> None:
    made.log.fail_next_read(BUSY)


def fail_export(made: Setup) -> None:
    made.sink.fail_on = {made.sink.exports + 1}


def fail_move(made: Setup) -> None:
    async def fail(export: int) -> None:
        made.cursor.inner.fail_next(BUSY)
        made.sink.after = None

    made.sink.after = fail


@pytest.mark.parametrize(
    "trouble",
    [fail_cursor_read, fail_tail, fail_log_read, fail_export, fail_move],
    ids=["cursor read", "tail", "log read", "export", "cursor move"],
)
def test_a_failure_ends_the_pass_and_the_next_pass_gives_the_right_spans(
    trouble: Any,
) -> None:
    made = Setup(plain_run(), per_pass=5)
    # Start inside the run, so the pass has a session to read.
    run(made.cursor.inner.move(CursorMark(0, 0), 4))
    trouble(made)

    failed = made.run_pass()
    assert failed in (BUSY, DOWN)
    assert made.mark() == CursorMark(4, 0)

    assert made.run_pass() == PassDone(events=5, spans=4, pos=9)
    assert made.run_pass() == PassDone(events=2, spans=2, pos=11)
    assert made.held() == made.truth()
    # Only a failed move sends a batch again, and the copy is the same.
    assert all(made.truth()[span.span_id] == span for span in made.sink.sent)


def test_a_move_that_says_no_leaves_the_memory_and_the_next_pass_empties_it() -> None:
    made = Setup(plain_run(), per_pass=5)
    run(made.cursor.inner.move(CursorMark(0, 0), 4))

    async def reset_inside(export: int) -> None:
        if export == 1:
            await made.cursor.inner.reset()

    made.sink.after = reset_inside
    assert made.run_pass() == PassDone(events=5, spans=4, pos=4)
    assert made.mark() == CursorMark(0, 1)

    made.sink.after = None
    while (done := made.run_pass()) != PassDone(0, 0, 11):
        assert not isinstance(done, Failure)
    assert made.held() == made.truth()


def test_a_cancel_inside_export_leaves_the_cursor_and_the_next_pass_goes_on() -> None:
    made = Setup(plain_run(), per_pass=5)
    run(made.cursor.inner.move(CursorMark(0, 0), 4))

    async def cancelled_pass() -> None:
        hold = asyncio.Event()

        async def stuck(export: int) -> None:
            await hold.wait()

        made.sink.before = stuck
        task = asyncio.create_task(made.projector.run_pass())
        while not made.sink.exports:
            await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    run(cancelled_pass())
    made.sink.before = None
    assert made.mark() == CursorMark(4, 0)
    first = session_reads(made)
    assert made.run_pass() == PassDone(events=5, spans=4, pos=9)
    assert session_reads(made) == first


def session_reads(made: Setup) -> int:
    """Say how often the chat's own events were read, its side log's not counted."""
    return made.calls.count("log.read sess-a 0")


def test_a_process_that_starts_inside_a_run_reads_its_session_in_one_pass() -> None:
    made = Setup(open_run(), per_pass=2)
    run(made.cursor.inner.move(CursorMark(0, 0), 4))
    made.sink.down = True
    assert made.run_pass() == DOWN
    first = session_reads(made)
    for _ in range(4):
        assert made.run_pass() == DOWN
    made.sink.down = False
    while (done := made.run_pass()) != PassDone(0, 0, len(made.events)):
        assert not isinstance(done, Failure)

    assert session_reads(made) == first


def test_a_run_that_began_before_the_cursor_has_bounds_that_hold_every_child() -> None:
    made = Setup(plain_run(), per_pass=3)
    run(made.cursor.inner.move(CursorMark(0, 0), 6))
    while (done := made.run_pass()) != PassDone(0, 0, 11):
        assert not isinstance(done, Failure)
    whole_at = {m.span.span_id: m.pos for m in spans_of_run(made.events)}

    # Step 1 and the run hold the model call of step 1, which was whole
    # before the cursor and so never sent by this projector.
    assert made.held() == {
        key: span for key, span in made.truth().items() if whole_at[key] > 6
    }


def test_a_pass_gives_back_last_after_a_move_and_after_otherwise() -> None:
    made = Setup(plain_run(), per_pass=4)

    assert made.run_pass() == PassDone(events=4, spans=0, pos=4)
    assert made.run_pass() == PassDone(events=4, spans=3, pos=8)
    run(made.cursor.inner.reset())
    assert made.run_pass() == PassDone(events=4, spans=0, pos=4)

    async def reset_inside(export: int) -> None:
        await made.cursor.inner.reset()

    made.sink.after = reset_inside
    assert made.run_pass() == PassDone(events=4, spans=3, pos=4)


def empty_session(
    made: Setup, run_of: MadeUpRun, kind: str = "session_emptied", **more: JsonValue
) -> None:
    """Take the run's session out of the log and save that it is gone for good."""
    payload: JsonObject = {"session": run_of.session, **more}
    run_of.log.add(service_session_id(), None, kind, payload)
    made.log.events = [e for e in run_of.log.events if e.session_id != run_of.session]
    made.log.shown = len(made.log.events)


def held_of(made: Setup, attribute: str) -> set[str]:
    return {str(span.attributes[attribute]) for span in made.sink.store.held}


@pytest.mark.parametrize(
    ("kind", "more"),
    [
        ("session_emptied", {}),
        ("session_deleted", {"events": 11}),
    ],
)
def test_a_deleted_or_emptied_session_is_forgotten_before_the_cursor_moves_past_it(
    kind: str, more: JsonObject
) -> None:
    run_of = open_run()
    made = Setup(run_of)
    made.run_pass()
    assert held_of(made, SESSION_ATTRIBUTE) == {"sess-a", "sess-b"}
    last = made.mark().pos
    empty_session(made, run_of, kind, **more)
    made.calls.clear()

    assert made.run_pass() == PassDone(events=1, spans=0, pos=last + 1)
    assert made.calls == [
        "cursor.read",
        f"log.tail {last} 200",
        "log.read sess-a 0",
        "sink.forget sess-a",
        f"cursor.move {last} 0 {last + 1}",
    ]
    assert held_of(made, SESSION_ATTRIBUTE) == {"sess-b"}


def test_a_session_the_store_did_not_forget_is_asked_for_again() -> None:
    run_of = open_run()
    made = Setup(run_of)
    made.run_pass()
    before = made.mark()
    empty_session(made, run_of)

    made.sink.down = True
    assert made.run_pass() == DOWN
    assert made.mark() == before
    assert held_of(made, SESSION_ATTRIBUTE) == {"sess-a", "sess-b"}

    made.sink.down = False
    made.run_pass()
    assert held_of(made, SESSION_ATTRIBUTE) == {"sess-b"}


def test_a_chat_brought_back_before_its_delete_was_read_keeps_its_spans() -> None:
    run_of = open_run()
    made = Setup(run_of)
    made.run_pass()
    gone = {"session": run_of.session, "events": 11}
    run_of.log.add(service_session_id(), None, "session_deleted", gone)
    # Its events are in the log again, and its return comes in a later pass.
    made.log.events = list(run_of.log.events)
    made.log.shown = len(made.log.events)
    made.run_pass()
    assert "sink.forget sess-a" not in made.calls
    assert held_of(made, SESSION_ATTRIBUTE) == {"sess-a", "sess-b"}


def test_a_deleted_chat_is_taken_out_and_sent_again_when_it_comes_back() -> None:
    run_of = open_run()
    made = Setup(run_of)
    made.run_pass()
    before = made.held()
    empty_session(made, run_of, "session_deleted", events=11)
    made.run_pass()
    assert held_of(made, SESSION_ATTRIBUTE) == {"sess-b"}

    back = {"session": run_of.session}
    run_of.log.add(service_session_id(), None, "session_brought_back", back)
    made.log.events = list(run_of.log.events)
    made.log.shown = len(made.log.events)
    made.run_pass()
    assert made.held() == before


def test_a_session_brought_back_sends_what_a_pass_never_read() -> None:
    run_of = plain_run()
    made = Setup(run_of)
    own = list(run_of.log.events)
    gone = {"session": run_of.session, "events": len(own)}
    run_of.log.add(service_session_id(), None, "session_deleted", gone)
    # Deleted before a pass came by: the log holds none of its events.
    made.log.events = [e for e in run_of.log.events if e.session_id != run_of.session]
    made.log.shown = len(made.log.events)
    made.run_pass()
    assert made.held() == {}

    back = {"session": run_of.session}
    run_of.log.add(service_session_id(), None, "session_brought_back", back)
    made.log.events = list(run_of.log.events)
    made.log.shown = len(made.log.events)
    made.run_pass()
    assert made.held() == {m.span.span_id: m.span for m in spans_of_run(own)} != {}
