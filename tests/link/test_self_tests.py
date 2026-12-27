"""`self_tests`: the connection points, and the product's tests run from the app."""

import dataclasses
import sys
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app.config import load_config
from lamplighter.app.connection_points import POINTS, count_tests, point_named
from lamplighter.app.link import (
    LinkContext,
    LinkStores,
    LongWork,
    OwnParts,
    Plan,
    Progress,
    SignalHub,
    Started,
    WireSources,
)
from lamplighter.app.link.self_tests import (
    selftest_kill,
    selftest_part,
    selftest_points,
)
from lamplighter.app.link.wire_self_tests import (
    SelfTestParts,
    SelfTestPlace,
    wire_self_tests,
)
from lamplighter.app.self_test_runs import SelfTestRuns
from lamplighter.ports import Failure, owner_wire
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal
from tests.fake_clock import FakeClock
from tests.link.no_operations import NoOperations
from tests.link.test_notices import context_of
from tests.link.test_session_reads import run
from tests.link.test_wire_protections import SETTINGS
from tests.service_kit import REVISION
from tests.test_self_test_runs import runs_in, slow_kill

ROOT = Path(__file__).parents[2]
KILL = records.SelftestKillParams(request_id="r-kill")


def _context(parts: SelfTestParts) -> LinkContext:
    context = context_of(InMemoryEventLog({}, 200_000))
    return dataclasses.replace(context, own=OwnParts([parts]))


def _part(point: str, part: str) -> records.SelftestPartParams:
    return records.SelftestPartParams(point=point, part=part, request_id="r-part")


def _worked(plan: Plan | Refusal | Failure) -> JsonValue | Refusal | Failure:
    assert isinstance(plan, Plan) and isinstance(plan.way, Started), plan
    work = LongWork(NoOperations(), FakeClock(), SignalHub())
    started = plan.way.work

    async def carried() -> JsonValue | Refusal | Failure:
        return await started(Progress("op-tests", work))

    return run(carried())


def _test_run(given: JsonValue | Refusal | Failure) -> records.TestRun:
    assert not isinstance(given, Refusal | Failure), given
    found = owner_wire.read_result(records.TestRun, given)
    assert isinstance(found, records.TestRun), given
    return found


def _refused(found: object, reason: str) -> None:
    assert isinstance(found, Refusal) and found.reason == reason, found


def test_the_points_name_each_port_its_part_and_its_tests() -> None:
    contract = ROOT / "tests" / "contract"
    found = run(selftest_points(_context(SelfTestParts(contract)), None))  # type: ignore[arg-type]
    assert isinstance(found, records.SelftestPointsReturns)
    assert [p.name for p in found.points] == [p.name for p in POINTS]
    log = next(p for p in found.points if p.name == "EventLog")
    assert log.part == "SqliteEventLog"
    assert log.line.text.startswith("The record of what happened")
    assert log.line.source == "harness"
    point = point_named("EventLog")
    assert point is not None
    assert log.tests == count_tests(point, contract) > 0
    tools = next(p for p in found.points if p.name == "ToolProvider")
    assert tools.part == "BuiltinTools, BrowserTools, CodingTools, McpToolProvider"


def test_with_no_clone_every_point_counts_no_test() -> None:
    found = run(selftest_points(_context(SelfTestParts()), None))  # type: ignore[arg-type]
    assert isinstance(found, records.SelftestPointsReturns)
    assert {p.tests for p in found.points} == {0}


def test_a_kill_run_runs_as_long_work_and_gives_its_test_run(tmp_path: Path) -> None:
    context = _context(SelfTestParts(runs=runs_in(tmp_path)))
    found = _test_run(_worked(run(selftest_kill(context, KILL, "app"))))
    assert (found.ran, found.passed) == (2, 2)


def test_runs_are_refused_where_the_service_has_none() -> None:
    context = _context(SelfTestParts())
    _refused(run(selftest_kill(context, KILL, "app")), "not_offered")
    part = _part("ExperimentLedger", str(Path(__file__)))
    _refused(run(selftest_part(context, part, "app")), "not_offered")


def test_runs_are_refused_at_once_with_no_trial_copy(tmp_path: Path) -> None:
    runs = runs_in(tmp_path)
    gone = SelfTestRuns(runs.clone, runs.python, lambda: None, runs.clock)
    context = _context(SelfTestParts(runs=gone))
    _refused(run(selftest_kill(context, KILL, "app")), "no_trial_copy")
    part = _part("ExperimentLedger", str(Path(__file__)))
    _refused(run(selftest_part(context, part, "app")), "no_trial_copy")


def test_a_part_run_gives_the_first_promise_your_part_breaks(tmp_path: Path) -> None:
    context = _context(SelfTestParts(runs=runs_in(tmp_path)))
    module = tmp_path / "book.py"
    module.write_text("def make_part(folder): ...\n")
    plan = run(selftest_part(context, _part("ExperimentLedger", str(module)), "app"))
    found = _test_run(_worked(plan))
    assert (found.ran, found.passed) == (2, 1)
    assert found.first_failure is not None
    assert found.first_failure.text.startswith("a row breaking a rule is refused")


def test_a_part_names_a_point_that_takes_one_and_a_module(tmp_path: Path) -> None:
    context = _context(SelfTestParts(runs=runs_in(tmp_path)))
    module = tmp_path / "book.py"
    module.write_text("def make_part(folder): ...\n")
    (tmp_path / "book.txt").write_text("def make_part(folder): ...\n")
    # A path that is not whole, though a file is there from where tests run.
    here = str(Path(__file__).relative_to(ROOT))
    asked = {
        ("NotAPort", str(module)): "no_such",
        ("EventLog", str(module)): "not_offered",
        ("ExperimentLedger", here): "bad_request",
        ("ExperimentLedger", str(tmp_path / "book.txt")): "bad_request",
        ("ExperimentLedger", str(tmp_path / "gone.py")): "bad_request",
        ("ExperimentLedger", str(tmp_path)): "bad_request",
    }
    for (point, part), reason in asked.items():
        _refused(run(selftest_part(context, _part(point, part), "app")), reason)


def _running() -> object:
    # The wire reads nothing of the service: only that there is one.
    return object()


def _sources(folder: Path, service: object, instance: str = "main") -> WireSources:
    config = load_config(SETTINGS)
    config = dataclasses.replace(
        config, service=dataclasses.replace(config.service, instance=instance)
    )
    unused = InMemoryEventLog({}, 200_000)
    return WireSources(
        config=config,
        settings_file=SETTINGS,
        folder=folder,
        clock=SystemClock(),
        code_revision=REVISION,
        stores=LinkStores(unused, None, None, None, None, None, None),  # type: ignore[arg-type]
        configs=None,  # type: ignore[arg-type]
        rollout=None,  # type: ignore[arg-type]
        service=service,  # type: ignore[arg-type]
        built=OwnParts([SelfTestPlace(ROOT, Path(sys.executable), folder / "home")]),
    )


def test_the_service_runs_the_tests_and_the_reader_only_counts_them(
    tmp_path: Path,
) -> None:
    service = wire_self_tests(_sources(tmp_path, _running()))
    assert service.contract == ROOT / "tests" / "contract"
    assert service.runs is not None and service.runs.clone == ROOT
    # Your service finds no trial copy in a home with no trial plist.
    assert service.runs.trial() is None
    reader = wire_self_tests(_sources(tmp_path, None))
    assert reader == SelfTestParts(ROOT / "tests" / "contract")


def test_the_trial_copy_runs_its_tests_in_its_own_store(tmp_path: Path) -> None:
    parts = wire_self_tests(_sources(tmp_path, _running(), "trial"))
    assert parts.runs is not None and parts.runs.trial() == tmp_path


def test_a_process_given_no_place_counts_no_test_and_runs_none(
    tmp_path: Path,
) -> None:
    sources = dataclasses.replace(_sources(tmp_path, _running()), built=OwnParts())
    assert wire_self_tests(sources) == SelfTestParts()


def test_a_run_you_cancel_stops_and_gives_nothing(tmp_path: Path) -> None:
    runs = runs_in(tmp_path)
    slow_kill(runs, tmp_path / "pid")
    plan = run(selftest_kill(_context(SelfTestParts(runs=runs)), KILL, "app"))
    assert isinstance(plan, Plan) and isinstance(plan.way, Started), plan
    work = LongWork(NoOperations(), FakeClock(), SignalHub())
    progress = Progress("op-tests", work)
    progress.ask_cancel()
    started = plan.way.work

    async def carried() -> JsonValue | Refusal | Failure:
        return await started(progress)

    assert run(carried()) is None
