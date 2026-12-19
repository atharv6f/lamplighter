"""`record.events`: the log's events as saved, a page at a time, narrowed or not."""

from typing import Any

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app.link import LinkContext
from lamplighter.app.link.record_events import (
    BAD_AFTER,
    BAD_LIMIT,
    PAGE_BYTES,
    record_events,
)
from lamplighter.core.event_types import MODEL_REQUEST
from lamplighter.ports import RUN_END, Event, Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.link.feeds import save_made
from tests.link.made_events import SIDE, Log
from tests.link.run_record_kit import HeldHead
from tests.link.test_notices import context_of
from tests.link.test_session_reads import run, saved

OTHER = "o" * 64
_DONE: JsonObject = {"reason": "done", "detail": "", "second_look": []}


def _events(context: LinkContext, **asked: Any) -> records.RecordEventsReturns:
    found = _asked(context, **asked)
    assert isinstance(found, records.RecordEventsReturns), found
    return found


def _asked(
    context: LinkContext, **asked: Any
) -> records.RecordEventsReturns | Refusal | Failure:
    return run(record_events(context, records.RecordEventsParams(**asked)))


def _two_sessions() -> list[Event]:
    # A session with two runs and a mark in its side log, and another session.
    one, other = Log(), Log(session=OTHER)
    other.pos = 100
    return [
        one.started(),
        one.run("run-1"),
        one.in_run(MODEL_REQUEST, {"model_name": "made-up"}, run_id="run-1"),
        one.in_run(RUN_END, _DONE, run_id="run-1"),
        one.mode("ask", None),
        one.run("run-2"),
        other.started(),
        other.run("run-other"),
    ]


def _roomy(*events: Event) -> LinkContext:
    # A log whose events may be as large as the store allows.
    log = InMemoryEventLog({}, 4 * PAGE_BYTES)
    run(save_made(log, *events))
    return context_of(log)


def _places(found: records.RecordEventsReturns) -> list[tuple[str, int]]:
    return [(event.session, event.seq) for event in found.events]


def test_every_event_is_given_in_pos_order_as_saved() -> None:
    made = _two_sessions()
    found = _events(saved(*made))
    assert [event.pos for event in found.events] == list(range(1, len(made) + 1))
    first = found.events[1]
    assert (first.event_type, first.v, first.at) == (
        made[1].type,
        made[1].v,
        made[1].at,
    )
    assert first.payload == made[1].payload
    assert not found.more and found.at_pos == len(made)


def test_a_page_ends_at_the_limit_and_the_next_starts_after_it() -> None:
    context = saved(*_two_sessions())
    first = _events(context, limit=3)
    assert [event.pos for event in first.events] == [1, 2, 3] and first.more
    second = _events(context, after=3, limit=10)
    assert [event.pos for event in second.events] == [4, 5, 6, 7, 8]
    assert not second.more


def test_a_session_gives_only_its_own_stream() -> None:
    context = saved(*_two_sessions())
    found = _events(context, session="s" * 64)
    assert _places(found) == [("s" * 64, n) for n in range(1, 6)]
    # The owner's acts on it are under its side log's own id.
    assert _places(_events(context, session=SIDE)) == [(SIDE, 1)]


def test_a_run_gives_only_its_own_events() -> None:
    context = saved(*_two_sessions())
    found = _events(context, run="run-1")
    assert [event.event_type for event in found.events] == [
        "run_started",
        MODEL_REQUEST,
        RUN_END,
    ]
    assert _places(_events(context, run="run-1", session="s" * 64)) == _places(found)


def test_a_run_and_another_session_have_no_event_in_common() -> None:
    found = _events(saved(*_two_sessions()), run="run-1", session=OTHER)
    assert found.events == () and not found.more


def test_an_id_that_names_nothing_gives_no_events() -> None:
    context = saved(*_two_sessions())
    for asked in ({"run": "run-none"}, {"session": "n" * 64}, {"session": "not an id"}):
        found = _events(context, **asked)
        assert found.events == () and not found.more, asked
    assert _events(context, run="not an id").events == ()


def test_a_run_page_starts_after_the_place_given() -> None:
    found = _events(saved(*_two_sessions()), run="run-1", after=2, limit=1)
    assert [event.pos for event in found.events] == [3] and found.more


def test_an_event_saved_after_the_head_was_read_waits_for_the_next_page() -> None:
    made = _two_sessions()
    log = HeldHead(4)
    run(save_made(log, *made))
    context = context_of(log)
    assert [event.pos for event in _events(context).events] == [1, 2, 3, 4]
    assert [event.pos for event in _events(context, session=OTHER).events] == []


def test_payloads_too_large_for_one_line_together_are_split_over_pages() -> None:
    log = Log()
    # Two of these and the session's start fit a page; a third does not.
    near_half = "x" * (PAGE_BYTES // 2 - 100)
    started = log.started()
    big = [log.own("made_up", {"text": near_half}) for _ in range(4)]
    context = _roomy(started, *big)
    first = _events(context)
    assert [event.pos for event in first.events] == [1, 2, 3] and first.more
    second = _events(context, after=3)
    assert [event.pos for event in second.events] == [4, 5] and not second.more


def test_a_payload_over_half_a_line_is_shown_as_its_size() -> None:
    log = Log()
    made = [log.started(), log.own("made_up", {"text": "x" * PAGE_BYTES})]
    found = _events(_roomy(*made), after=1)
    (event,) = found.events
    size = f"{PAGE_BYTES + 11:,}"
    assert event.payload == {
        "not_shown": f"This payload is {size} bytes, too large to show here."
    }


def test_a_limit_below_one_or_a_place_below_zero_is_a_bad_request() -> None:
    context = saved(*_two_sessions())
    for asked, message in (({"limit": 0}, BAD_LIMIT), ({"after": -1}, BAD_AFTER)):
        found = _asked(context, **asked)
        assert isinstance(found, Refusal), asked
        assert (found.reason, found.message.text) == ("bad_request", message)
