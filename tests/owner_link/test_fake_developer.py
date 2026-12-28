"""The fake's developer pages: the record, the book, the protections, the tests."""

from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    DrillResult,
    ExperimentGetParams,
    ExperimentGetReturns,
    ExperimentListParams,
    ExperimentListReturns,
    MachineryGetParams,
    MachineryGetReturns,
    ProtectionDrillParams,
    ProtectionDrillReturns,
    ProtectionListParams,
    ProtectionListReturns,
    RecordCompareParams,
    RecordCompareReturns,
    RecordEventsParams,
    RecordEventsReturns,
    RecordFirstFailureParams,
    RecordFirstFailureReturns,
    RecordSentParams,
    RecordSentReturns,
    RecordTraceParams,
    RecordTraceReturns,
    SelftestKillParams,
    SelftestKillReturns,
    SelftestPartParams,
    SelftestPartReturns,
    SelftestPointsParams,
    SelftestPointsReturns,
    SessionTraceParams,
    SessionTraceReturns,
)
from lamplighter.ports.owner_wire import read_result
from tests.owner_link.fake import FakeService
from tests.owner_link.fake_developer import RUN, SESSION
from tests.owner_link.fake_reruns import JOB, PASSED_UNDER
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
    whole = answer(
        service.handlers["session.trace"], SessionTraceParams(session=SESSION)
    )
    assert isinstance(whole, SessionTraceReturns) and whole.address is None
    none = answer(service.handlers["session.trace"], SessionTraceParams(session="x"))
    assert isinstance(none, Refusal) and none.reason == "no_such"


def test_the_machinery_names_a_program_that_runs_and_one_that_does_not() -> None:
    service = FakeService()
    found = answer(service.handlers["machinery.get"], MachineryGetParams())
    assert isinstance(found, MachineryGetReturns)
    assert {agent.running for agent in found.agents} == {True, False}


def test_the_book_lists_two_experiments_and_finds_each_by_id() -> None:
    service = FakeService()
    listed = answer(service.handlers["experiment.list"], ExperimentListParams())
    assert isinstance(listed, ExperimentListReturns)
    assert [e.id for e in listed.experiments] == ["made-up-newer", "made-up-older"]
    got = answer(
        service.handlers["experiment.get"],
        ExperimentGetParams(experiment="made-up-older"),
    )
    assert isinstance(got, ExperimentGetReturns) and got.changed_tasks
    missing = answer(
        service.handlers["experiment.get"], ExperimentGetParams(experiment="x")
    )
    assert isinstance(missing, Refusal) and missing.reason == "no_such"


def test_the_protections_list_walls_first_and_a_drill_is_done_at_once() -> None:
    service = FakeService()
    found = answer(service.handlers["protection.list"], ProtectionListParams())
    assert isinstance(found, ProtectionListReturns)
    walls = [p.wall for p in found.protections]
    assert walls == sorted(walls, reverse=True) and walls[0] and not walls[-1]
    params = ProtectionDrillParams(request_id="r-1")
    drilled = answer(service.handlers["protection.drill"], params)
    assert isinstance(drilled, ProtectionDrillReturns)
    result = read_result(DrillResult, drilled.operation.result)
    assert isinstance(result, DrillResult) and result.stopped == result.attempts


def test_the_points_are_the_service_s_and_the_runs_are_done_at_once() -> None:
    service = FakeService()
    found = answer(service.handlers["selftest.points"], SelftestPointsParams())
    assert isinstance(found, SelftestPointsReturns)
    assert "EventLog" in [point.name for point in found.points]
    killed = answer(
        service.handlers["selftest.kill"], SelftestKillParams(request_id="r-1")
    )
    assert isinstance(killed, SelftestKillReturns)
    run = read_result(records.TestRun, killed.operation.result)
    assert isinstance(run, records.TestRun) and run.passed == run.ran
    params = SelftestPartParams(
        point="ExperimentLedger", part="/made/up/book.py", request_id="r-2"
    )
    parted = answer(service.handlers["selftest.part"], params)
    assert isinstance(parted, SelftestPartReturns)
    run = read_result(records.TestRun, parted.operation.result)
    assert isinstance(run, records.TestRun) and run.first_failure is not None


def test_a_run_compared_with_itself_differs_nowhere_and_a_job_began_failing() -> None:
    service = FakeService()
    same = answer(
        service.handlers["record.compare"], RecordCompareParams(first=RUN, second=RUN)
    )
    assert isinstance(same, RecordCompareReturns)
    assert same.difference.first_step is None
    missing = RecordCompareParams(first=RUN, second="made-up-other-run")
    assert isinstance(answer(service.handlers["record.compare"], missing), Refusal)
    found = answer(
        service.handlers["record.first_failure"], RecordFirstFailureParams(job=JOB)
    )
    assert isinstance(found, RecordFirstFailureReturns)
    assert found.before == PASSED_UNDER
    other = RecordFirstFailureParams(job="made-up-other-job")
    never = answer(service.handlers["record.first_failure"], other)
    assert isinstance(never, RecordFirstFailureReturns) and never.config is None


def test_asking_again_is_done_at_once_with_the_same_answer() -> None:
    service = FakeService()
    params = records.RerunAskAgainParams(run=RUN, step=1, request_id="r-1")
    found = answer(service.handlers["rerun.ask_again"], params)
    assert isinstance(found, records.RerunAskAgainReturns)
    asked = read_result(records.AskedAgain, found.operation.result)
    assert isinstance(asked, records.AskedAgain) and asked.same
    other = records.RerunAskAgainParams(run="made-up-other", step=1, request_id="r-2")
    assert isinstance(answer(service.handlers["rerun.ask_again"], other), Refusal)
