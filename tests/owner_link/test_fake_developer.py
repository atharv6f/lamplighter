"""The fake's developer record: what the app sees of a run, a step and a day."""

from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    MachineryGetParams,
    MachineryGetReturns,
    RecordEventsParams,
    RecordEventsReturns,
    RecordSentParams,
    RecordSentReturns,
    RecordTraceParams,
    RecordTraceReturns,
)
from tests.owner_link.fake import FakeService
from tests.owner_link.fake_developer import RUN
from tests.owner_link.test_fake_repos import answer


def test_the_record_reads_a_page_at_a_time() -> None:
    service = FakeService()
    events = service.handlers["record.events"]
    first = answer(
        events, RecordEventsParams(session=None, run=None, after=None, limit=2)
    )
    assert isinstance(first, RecordEventsReturns) and first.more
    rest = answer(
        events,
        RecordEventsParams(
            session=None, run=None, after=first.events[-1].pos, limit=None
        ),
    )
    assert isinstance(rest, RecordEventsReturns) and not rest.more
    assert [e.pos for e in (*first.events, *rest.events)] == [1, 2, 3, 4, 5, 6]


def test_a_step_and_a_trace_are_found_for_the_run_alone() -> None:
    service = FakeService()
    sent = answer(service.handlers["record.sent"], RecordSentParams(run=RUN, step=1))
    assert isinstance(sent, RecordSentReturns)
    assert [part.text.source for part in sent.parts] == ["harness", "you"]
    other = answer(service.handlers["record.sent"], RecordSentParams(run="x", step=1))
    assert isinstance(other, Refusal) and other.reason == "no_such"
    trace = answer(service.handlers["record.trace"], RecordTraceParams(run=RUN))
    assert isinstance(trace, RecordTraceReturns) and trace.address is None
    assert trace.why_not is not None and trace.why_not.source == "harness"


def test_the_machinery_names_a_program_that_runs_and_one_that_does_not() -> None:
    service = FakeService()
    found = answer(service.handlers["machinery.get"], MachineryGetParams())
    assert isinstance(found, MachineryGetReturns)
    assert {agent.running for agent in found.agents} == {True, False}
