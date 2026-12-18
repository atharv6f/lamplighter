"""`record.trace`: a run's trace address in the viewer, or why there is none."""

import dataclasses
from pathlib import Path

from lamplighter.adapters.in_memory import (
    InMemoryEventLog,
    InMemoryJobLedger,
    InMemoryMemoryStore,
    InMemoryTraceCursor,
)
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.record_trace import (
    CURSOR_UNREAD,
    NOT_SENT,
    TRACES_OFF,
    VIEWER_DOWN,
    record_trace,
)
from lamplighter.app.link.wire_developer import (
    DeveloperParts,
    TraceParts,
    TraceView,
    reader_address,
)
from lamplighter.core import SPAN_LAYOUT
from lamplighter.ports import CursorMark, Event, Failure, HealthCheck, trace_id_for
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.link.feeds import save_made
from tests.link.made_events import SESSION, Log
from tests.link.test_notices import context_of
from tests.link.test_session_reads import run

VIEWER = "http://127.0.0.1:6006"
OTHER = "o" * 64


class Viewer:
    """A made-up trace viewer that is up or down. Satisfies HealthCheck."""

    def __init__(self, down: Failure | None = None) -> None:
        self.down = down
        self.asked: list[str] = []

    def at(self, address: str) -> HealthCheck:
        self.asked.append(address)
        return self

    async def health(self) -> Failure | None:
        return self.down


def _runs() -> list[Event]:
    # A run in one session at places 2, and one of the same id in another at 4.
    one, other = Log(), Log(session=OTHER)
    other.pos = 2
    return [one.started(), one.run("run-1"), other.started(), other.run("run-1")]


def _sent_to(pos: int) -> InMemoryTraceCursor:
    cursor = InMemoryTraceCursor()
    assert run(cursor.move(CursorMark(0, 0), pos)) is True
    return cursor


def _context(
    address: str = VIEWER,
    cursor: InMemoryTraceCursor | None = None,
    viewer: Viewer | None = None,
    traces_given: bool = True,
) -> LinkContext:
    log = InMemoryEventLog({}, 200_000)
    run(save_made(log, *_runs()))
    found = viewer or Viewer()
    parts = TraceParts(cursor or _sent_to(4), found.at)
    traces = TraceView(lambda: address, parts) if traces_given else None
    developer = DeveloperParts(
        memory=InMemoryMemoryStore(),
        jobs=InMemoryJobLedger(),
        bench=None,
        traces=traces,
    )
    return dataclasses.replace(context_of(log), own=OwnParts([developer]))


def _trace(
    context: LinkContext, run_id: str = "run-1"
) -> records.RecordTraceReturns | Refusal | Failure:
    return run(record_trace(context, records.RecordTraceParams(run=run_id)))


def _why(context: LinkContext) -> str:
    found = _trace(context)
    assert isinstance(found, records.RecordTraceReturns), found
    assert found.address is None and found.why_not is not None
    assert found.why_not.source == "harness"
    return found.why_not.text


def test_a_sent_run_has_the_viewers_redirect_to_its_trace() -> None:
    found = _trace(_context())
    assert isinstance(found, records.RecordTraceReturns), found
    trace_id = trace_id_for(SPAN_LAYOUT, SESSION, "run-1")
    assert found.address == f"{VIEWER}/redirects/traces/{trace_id}"
    assert found.why_not is None and found.at_pos == 4


def test_the_trace_is_the_one_of_the_session_the_run_began_in() -> None:
    # The first session's run-1 is the one the log names, as it began first.
    found = _trace(_context())
    assert isinstance(found, records.RecordTraceReturns) and found.address
    assert trace_id_for(SPAN_LAYOUT, OTHER, "run-1") not in found.address


def test_the_viewer_is_asked_at_the_address_spans_go_to() -> None:
    viewer = Viewer()
    found = _trace(_context(address="http://127.0.0.1:7007/", viewer=viewer))
    assert isinstance(found, records.RecordTraceReturns) and found.address
    assert found.address.startswith("http://127.0.0.1:7007/redirects/traces/")
    assert viewer.asked == ["http://127.0.0.1:7007"]


def test_a_trace_store_off_this_mac_means_traces_are_off() -> None:
    viewer = Viewer()
    assert _why(_context(address="https://traces.example.com", viewer=viewer)) == (
        TRACES_OFF
    )
    assert viewer.asked == []


def test_a_process_given_no_trace_parts_has_traces_off() -> None:
    assert _why(_context(traces_given=False)) == TRACES_OFF


def test_a_run_whose_start_was_not_sent_has_no_trace_yet() -> None:
    assert _why(_context(cursor=_sent_to(1))) == NOT_SENT
    found = _trace(_context(cursor=_sent_to(2)))
    assert isinstance(found, records.RecordTraceReturns) and found.address


def test_a_viewer_that_does_not_answer_is_said() -> None:
    down = Failure("unavailable", "none", "Phoenix did not answer.", "made-up")
    assert _why(_context(viewer=Viewer(down))) == VIEWER_DOWN.format(
        why="Phoenix did not answer."
    )


def test_a_cursor_that_cannot_be_read_is_said_and_is_no_fault() -> None:
    cursor = _sent_to(4)
    cursor.fail_next(Failure("unavailable", "none", "made-up cursor fault", "made-up"))
    assert _why(_context(cursor=cursor)) == CURSOR_UNREAD.format(
        why="made-up cursor fault"
    )


def test_a_run_never_saved_is_no_such() -> None:
    found = _trace(_context(), "run-none")
    assert isinstance(found, Refusal) and found.reason == "no_such"


def test_the_reader_reads_your_trace_port_at_each_use(tmp_path: Path) -> None:
    address = reader_address("http://127.0.0.1:6006", tmp_path)
    assert address() == "http://127.0.0.1:6006"
    (tmp_path / "owner.toml").write_text("v = 2\ntrace_port = 7007\n")
    assert address() == "http://127.0.0.1:7007"
    (tmp_path / "owner.toml").write_text("v = 2\ntrace_port = 0\n")
    assert address() == "http://127.0.0.1:6006"
