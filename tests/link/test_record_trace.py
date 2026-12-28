"""`record.trace` and `session.trace`: a page in the viewer, or why there is none."""

import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryEventLog,
    InMemoryJobLedger,
    InMemoryMemoryStore,
    InMemoryTraceCursor,
    InMemoryTraceViewer,
)
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.record_trace import (
    GONE,
    NO_CALL,
    NO_SESSION,
    NOT_CHECKED,
    NOT_SENT,
    ONE_CALL,
    TRACES_OFF,
    VIEWER_DOWN,
    VIEWER_SLOW,
    record_trace,
    session_trace,
)
from lamplighter.app.link.wire_developer import (
    DeveloperParts,
    TraceParts,
    TraceView,
    reader_address,
)
from lamplighter.core import SPAN_LAYOUT, spans_of_run
from lamplighter.ports import CursorMark, Failure, TextPart, trace_id_for
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.link.feeds import save_made
from tests.link.test_notices import context_of
from tests.link.test_session_reads import run
from tests.span_kit import MadeUpLog, MadeUpRun, tool_call

VIEWER = "http://127.0.0.1:6006"
SESSION, OTHER = "s" * 64, "o" * 64
# The places of what the made-up run saves, for how far spans were sent.
START, FIRST_REPLY, FIRST_RESULT, END = 2, 5, 7, 13


def _made_up_run() -> MadeUpRun:
    """Two tool calls in the first step, and the answer in the second."""
    made = MadeUpLog().run(SESSION)
    made.start()
    one, two = tool_call("c1", "read_file"), tool_call("c2", "note")
    made.request()
    made.reply(one, two, reason="tool_calls")
    made.ran(one)
    made.ran(two)
    made.request()
    made.reply(TextPart(text="All done."))
    made.ready()
    made.end()
    return made


def _span(kind: str, place: int = 0) -> str:
    """Give the id of the run's `place`th span of a kind, in the order of its log."""
    spans = [made.span for made in spans_of_run(_made_up_run().events)]
    return [span.span_id for span in spans if span.kind == kind][place]


class Viewers:
    """Gives one made-up viewer at every address, and notes each address."""

    def __init__(self, *held: str, down: Failure | None = None) -> None:
        self.viewer = InMemoryTraceViewer()
        self.viewer.held = set(held)
        self.viewer.down = down
        self.asked: list[str] = []

    def at(self, address: str) -> InMemoryTraceViewer:
        self.asked.append(address)
        return self.viewer


def _all_held() -> Viewers:
    return Viewers(*(made.span.span_id for made in spans_of_run(_made_up_run().events)))


def _sent_to(pos: int) -> InMemoryTraceCursor:
    cursor = InMemoryTraceCursor()
    assert run(cursor.move(CursorMark(0, 0), pos)) is True
    return cursor


def _context(
    address: str = VIEWER,
    cursor: InMemoryTraceCursor | None = None,
    viewers: Viewers | None = None,
    traces_given: bool = True,
) -> LinkContext:
    log = InMemoryEventLog({}, 200_000)
    made = _made_up_run()
    # Another session's run was given the same id later.
    made.log.run(OTHER).start()
    run(save_made(log, *made.log.events))
    parts = TraceParts(cursor or _sent_to(END), (viewers or _all_held()).at)
    traces = TraceView(lambda: address, parts) if traces_given else None
    developer = DeveloperParts(
        memory=InMemoryMemoryStore(),
        jobs=InMemoryJobLedger(),
        bench=None,
        traces=traces,
    )
    return dataclasses.replace(context_of(log), own=OwnParts([developer]))


def _trace(
    context: LinkContext,
    run_id: str = "run-1",
    step: int | None = None,
    item: str | None = None,
) -> records.RecordTraceReturns | Refusal | Failure:
    params = records.RecordTraceParams(run=run_id, step=step, item=item)
    return run(record_trace(context, params))


def _address(
    context: LinkContext, step: int | None = None, item: str | None = None
) -> str:
    found = _trace(context, step=step, item=item)
    assert isinstance(found, records.RecordTraceReturns), found
    assert found.address is not None and found.why_not is None, found
    return found.address


def _why(context: LinkContext, step: int | None = None, item: str | None = None) -> str:
    found = _trace(context, step=step, item=item)
    assert isinstance(found, records.RecordTraceReturns), found
    assert found.address is None and found.why_not is not None
    assert found.why_not.source == "harness"
    return found.why_not.text


def test_a_sent_run_has_the_viewers_redirect_to_its_trace() -> None:
    # The first session's run-1 is the one the log names, as it began first.
    trace_id = trace_id_for(SPAN_LAYOUT, SESSION, "run-1")
    assert _address(_context()) == f"{VIEWER}/redirects/traces/{trace_id}"


def test_a_step_opens_that_model_call_and_an_item_that_tool_call() -> None:
    context = _context()
    spans = f"{VIEWER}/redirects/spans"

    assert _address(context, step=1) == f"{spans}/{_span('model', 0)}"
    assert _address(context, step=2) == f"{spans}/{_span('model', 1)}"
    first, second = (f"{SESSION}/{FIRST_REPLY}/{place}" for place in (0, 1))
    assert _address(context, item=first) == f"{spans}/{_span('tool', 0)}"
    assert _address(context, item=second) == f"{spans}/{_span('tool', 1)}"


def test_a_step_and_an_item_together_are_refused() -> None:
    found = _trace(_context(), step=1, item=f"{SESSION}/{FIRST_REPLY}/0")
    assert isinstance(found, Refusal)
    assert (found.reason, found.message.text) == ("bad_request", ONE_CALL)


@pytest.mark.parametrize(
    ("step", "item"),
    [
        (0, None),
        (3, None),
        (None, "not an item"),
        (None, f"{SESSION}/{FIRST_REPLY}/2"),
        (None, f"{SESSION}/{FIRST_RESULT}/0"),
        (None, f"{OTHER}/{FIRST_REPLY}/0"),
    ],
)
def test_a_call_the_run_never_made_is_no_such(
    step: int | None, item: str | None
) -> None:
    found = _trace(_context(), step=step, item=item)
    assert isinstance(found, Refusal)
    assert (found.reason, found.message.text) == ("no_such", NO_CALL)


def test_the_viewer_is_asked_at_the_address_spans_go_to() -> None:
    viewers = _all_held()
    context = _context(address="http://127.0.0.1:7007/", viewers=viewers)
    assert _address(context).startswith("http://127.0.0.1:7007/redirects/traces/")
    assert viewers.asked == ["http://127.0.0.1:7007"]


def test_a_trace_store_off_this_mac_means_traces_are_off() -> None:
    viewers = _all_held()
    context = _context(address="https://traces.example.com", viewers=viewers)
    assert _why(context) == TRACES_OFF
    assert viewers.asked == []


def test_a_process_given_no_trace_parts_has_traces_off() -> None:
    assert _why(_context(traces_given=False)) == TRACES_OFF


def test_a_run_has_no_trace_until_its_first_span_was_sent() -> None:
    # Its start is sent, but the first span is whole only at the first reply.
    assert _why(_context(cursor=_sent_to(START))) == NOT_SENT
    assert _address(_context(cursor=_sent_to(FIRST_REPLY)))


def test_a_call_has_no_page_until_its_own_span_was_sent() -> None:
    context = _context(cursor=_sent_to(FIRST_RESULT))

    assert _address(context, step=1)
    assert _why(context, step=2) == NOT_SENT
    assert _address(context, item=f"{SESSION}/{FIRST_REPLY}/0")
    assert _why(context, item=f"{SESSION}/{FIRST_REPLY}/1") == NOT_SENT


def test_what_was_deleted_in_the_viewer_is_said_to_be_gone() -> None:
    context = _context(viewers=Viewers(_span("run")))

    assert _address(context)
    assert _why(context, step=1) == GONE
    assert _why(_context(viewers=Viewers())) == GONE


def test_a_viewer_that_is_not_running_is_said_and_the_reason_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    down = Failure("unavailable", "none", "made-up reason", "made-up")
    assert _why(_context(viewers=Viewers(down=down))) == VIEWER_DOWN
    assert "made-up reason" in caplog.text


def test_a_viewer_that_is_only_slow_is_not_said_to_be_off() -> None:
    slow = Failure("timeout", "none", "made-up reason", "made-up")
    assert _why(_context(viewers=Viewers(down=slow))) == VIEWER_SLOW


def test_a_viewer_whose_answer_cannot_be_read_is_not_said_to_be_down() -> None:
    odd = Failure("fatal", "none", "made-up reason", "made-up")
    assert _why(_context(viewers=Viewers(down=odd))) == NOT_CHECKED


def test_a_cursor_that_cannot_be_read_is_said_and_is_no_fault(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cursor = _sent_to(END)
    cursor.fail_next(Failure("unavailable", "none", "made-up cursor fault", "made-up"))
    assert _why(_context(cursor=cursor)) == NOT_CHECKED
    assert "made-up cursor fault" in caplog.text


def test_a_run_never_saved_is_no_such() -> None:
    found = _trace(_context(), "run-none")
    assert isinstance(found, Refusal) and found.reason == "no_such"


def _chat(
    context: LinkContext, session: str = SESSION
) -> records.SessionTraceReturns | Refusal | Failure:
    params = records.SessionTraceParams(session=session)
    return run(session_trace(context, params))


def _chat_why(context: LinkContext) -> str:
    found = _chat(context)
    assert isinstance(found, records.SessionTraceReturns), found
    assert found.address is None and found.why_not is not None
    assert found.why_not.source == "harness"
    return found.why_not.text


def test_a_chat_opens_at_the_page_that_holds_its_newest_sent_span() -> None:
    # The viewer holds nothing but what became whole last, at the run's end.
    whole = spans_of_run(_made_up_run().events)
    viewers = Viewers(*(made.span.span_id for made in whole if made.pos == END))
    found = _chat(_context(viewers=viewers))

    assert isinstance(found, records.SessionTraceReturns), found
    assert found.why_not is None
    assert found.address == f"{VIEWER}{viewers.viewer.page}"


def test_while_a_chat_s_run_works_its_page_is_that_of_what_was_sent() -> None:
    viewers = Viewers(_span("model"))
    found = _chat(_context(cursor=_sent_to(FIRST_REPLY), viewers=viewers))

    assert isinstance(found, records.SessionTraceReturns), found
    assert found.address == f"{VIEWER}{viewers.viewer.page}"


def test_a_chat_says_why_it_has_no_page() -> None:
    down = Failure("unavailable", "none", "made-up reason", "made-up")
    slow = Failure("timeout", "none", "made-up reason", "made-up")
    odd = Failure("fatal", "none", "made-up reason", "made-up")

    assert _chat_why(_context(traces_given=False)) == TRACES_OFF
    assert _chat_why(_context(cursor=_sent_to(START))) == NOT_SENT
    assert _chat_why(_context(viewers=Viewers())) == GONE
    assert _chat_why(_context(viewers=Viewers(down=down))) == VIEWER_DOWN
    assert _chat_why(_context(viewers=Viewers(down=slow))) == VIEWER_SLOW
    assert _chat_why(_context(viewers=Viewers(down=odd))) == NOT_CHECKED


@pytest.mark.parametrize("session", ["none-has-this", "breaks the rule!"])
def test_a_chat_that_never_was_is_no_such(session: str) -> None:
    found = _chat(_context(), session)
    assert isinstance(found, Refusal)
    assert (found.reason, found.message.text) == ("no_such", NO_SESSION)


def test_the_reader_reads_your_trace_port_at_each_use(tmp_path: Path) -> None:
    address = reader_address("http://127.0.0.1:6006", tmp_path)
    assert address() == "http://127.0.0.1:6006"
    (tmp_path / "owner.toml").write_text("v = 2\ntrace_port = 7007\n")
    assert address() == "http://127.0.0.1:7007"
    (tmp_path / "owner.toml").write_text("v = 2\ntrace_port = 0\n")
    assert address() == "http://127.0.0.1:6006"
