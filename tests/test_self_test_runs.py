"""The product's own tests run from the app, on a made-up clone with its own tests."""

import asyncio
import os
import plistlib
import sys
import time
from pathlib import Path

import pytest

from lamplighter.adapters import SystemClock
from lamplighter.app.connection_points import point_named
from lamplighter.app.launchd import plist_path, unit
from lamplighter.app.self_test_runs import (
    KILL_PARTS,
    LOCK,
    OWNER_PART,
    OWNER_POINT,
    SCRATCH,
    SelfTestRuns,
    installed_trial_store,
    kill_part,
    run_kill_tests,
    run_part_tests,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.fake_clock import FakeClock

# The made-up clone's options and markers, as the real clone's conftest has.
CONFTEST = """
def pytest_addoption(parser):
    parser.addoption("--part", default="0/1")

def pytest_configure(config):
    config.addinivalue_line("markers", "sim: a kill test")
"""
KILLS = """
import pytest

@pytest.mark.sim
def test_a_kill_keeps_the_rows(request):
    assert request.config.getoption("--part") == "{part}"

@pytest.mark.sim
def test_a_second_kill_keeps_the_rows():
    assert 1 + 1 == 2

@pytest.mark.sim
def test_a_kill_this_mac_cannot_play():
    pytest.skip("made up: needs another Mac")

def test_not_a_kill_test():
    raise AssertionError("only the kill tests run")
"""
CONTRACT = """
import os, pytest

@pytest.mark.parametrize("kind", ["yours", "other"])
def test_a_row_is_kept(kind):
    assert kind == "yours", "only your part runs"
    assert os.environ["LAMPLIGHTER_OWNER_POINT"] == "ExperimentLedger"
    assert os.environ["LAMPLIGHTER_OWNER_PART"].endswith("book.py")
    # Nothing of the service's own settings reaches the tests.
    assert "MADE_UP_SERVICE_SETTING" not in os.environ

@pytest.mark.parametrize("kind", ["yours"])
def test_a_row_breaking_a_rule_is_refused(kind):
    assert None is not None, "made up: the row was kept"
"""


def made_up_clone(root: Path) -> Path:
    clone = root / "clone"
    (clone / "tests" / "service_table").mkdir(parents=True)
    (clone / "tests" / "contract").mkdir(parents=True)
    (clone / "conftest.py").write_text(CONFTEST)
    kills = KILLS.replace("{part}", kill_part(SystemClock()))
    (clone / "tests" / "service_table" / "test_kills.py").write_text(kills)
    (clone / "tests" / "contract" / "test_experiment_ledger.py").write_text(CONTRACT)
    return clone


def runs_in(root: Path, kill_seconds: float = 60.0) -> SelfTestRuns:
    store = root / "trial-store"
    store.mkdir(exist_ok=True)
    clone = made_up_clone(root)
    python = Path(sys.executable)
    return SelfTestRuns(
        clone, python, lambda: store, SystemClock(), kill_seconds=kill_seconds
    )


def slow_kill(runs: SelfTestRuns, pid_file: Path) -> None:
    # A kill test that says where it runs, then outlasts any test's wait.
    slow = f"""
import os, time, pytest
@pytest.mark.sim
def test_a_slow_kill():
    open({str(pid_file)!r}, "w").write(str(os.getpid()))
    time.sleep(60)
"""
    (runs.clone / "tests" / "service_table" / "test_kills.py").write_text(slow)


def go_on() -> bool:
    # You never ask to stop the run.
    return False


def run_of(found: records.TestRun | Refusal | None) -> records.TestRun:
    assert isinstance(found, records.TestRun), found
    return found


def test_a_kill_run_plays_today_s_part_of_the_kill_tests_alone(tmp_path: Path) -> None:
    runs = runs_in(tmp_path)
    found = run_of(asyncio.run(run_kill_tests(runs, go_on)))
    assert (found.ran, found.passed, found.first_failure) == (2, 2, None)
    assert found.seconds >= 0
    # Its folders were in the trial copy's store, and are gone. The lock
    # file stays, as any lock file does.
    assert [p.name for p in (tmp_path / "trial-store").iterdir()] == [LOCK]
    assert not list(runs.clone.rglob("__pycache__"))


def test_the_part_moves_on_each_day_through_every_part() -> None:
    clock = FakeClock()
    parts = set[str]()
    for _ in range(KILL_PARTS):
        parts.add(kill_part(clock))
        asyncio.run(clock.sleep(24 * 60 * 60))
    assert parts == {f"{i}/{KILL_PARTS}" for i in range(KILL_PARTS)}


def test_a_part_run_runs_the_point_s_tests_on_your_part_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MADE_UP_SERVICE_SETTING", "1")
    runs = runs_in(tmp_path)
    point = point_named("ExperimentLedger")
    assert point is not None
    found = run_of(
        asyncio.run(run_part_tests(runs, point, tmp_path / "book.py", go_on))
    )
    assert (found.ran, found.passed) == (2, 1)
    assert found.first_failure is not None
    assert found.first_failure.text == (
        "a row breaking a rule is refused (yours):"
        " AssertionError: made up: the row was kept"
    )
    assert found.first_failure.source == "harness"
    assert OWNER_POINT not in os.environ and OWNER_PART not in os.environ


def test_no_trial_copy_is_refused_and_nothing_runs(tmp_path: Path) -> None:
    runs = runs_in(tmp_path)
    gone = SelfTestRuns(runs.clone, runs.python, lambda: None, runs.clock)
    refused = asyncio.run(run_kill_tests(gone, go_on))
    assert isinstance(refused, Refusal) and refused.reason == "no_trial_copy"


def test_a_run_past_its_time_is_stopped_with_its_group(tmp_path: Path) -> None:
    pid_file = tmp_path / "pid"
    runs = runs_in(tmp_path, kill_seconds=3)
    slow_kill(runs, pid_file)
    refused = asyncio.run(run_kill_tests(runs, go_on))
    assert isinstance(refused, Refusal) and refused.reason == "service_fault"
    assert refused.message.text.startswith("The tests ran past ")
    assert not _alive(int(pid_file.read_text()))
    assert not (tmp_path / "trial-store" / SCRATCH).exists()


def test_a_run_stopped_part_way_kills_its_group(tmp_path: Path) -> None:
    pid_file = tmp_path / "pid"
    runs = runs_in(tmp_path)
    slow_kill(runs, pid_file)

    async def stopped() -> None:
        task = asyncio.ensure_future(run_kill_tests(runs, go_on))
        for _ in range(200):
            if pid_file.exists():
                break
            await asyncio.sleep(0.05)
        assert pid_file.exists(), await task
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(stopped())
    assert not _alive(int(pid_file.read_text()))
    assert not (tmp_path / "trial-store" / SCRATCH).exists()


def test_a_run_that_could_not_start_its_tests_says_why(tmp_path: Path) -> None:
    runs = runs_in(tmp_path)
    (runs.clone / "tests" / "service_table" / "test_kills.py").unlink()
    (runs.clone / "tests" / "service_table").rmdir()
    refused = asyncio.run(run_kill_tests(runs, go_on))
    assert isinstance(refused, Refusal) and refused.reason == "service_fault"
    assert refused.message.text.startswith("The tests did not run: ")
    assert "tests/service_table" in refused.message.text


def test_tests_that_do_not_load_count_as_failed(tmp_path: Path) -> None:
    runs = runs_in(tmp_path)
    broken = runs.clone / "tests" / "service_table" / "test_kills.py"
    broken.write_text("import made_up_missing_module\n")
    found = run_of(asyncio.run(run_kill_tests(runs, go_on)))
    assert found.passed < found.ran
    assert found.first_failure is not None


def test_runs_of_two_services_on_one_trial_copy_take_turns(tmp_path: Path) -> None:
    # Your service and the trial copy each hold their own runs, and both
    # run in the trial copy's store: one waits for the other's lock.
    mine = runs_in(tmp_path)
    store = tmp_path / "trial-store"
    trials = SelfTestRuns(mine.clone, mine.python, lambda: store, SystemClock())
    point = point_named("ExperimentLedger")
    assert point is not None

    async def both() -> list[records.TestRun | Refusal | None]:
        part = tmp_path / "book.py"
        return list(
            await asyncio.gather(
                run_part_tests(mine, point, part, go_on),
                run_part_tests(trials, point, part, go_on),
            )
        )

    first, second = asyncio.run(both())
    assert run_of(first).ran == run_of(second).ran == 2
    assert [path.name for path in store.iterdir()] == [LOCK]


def test_a_run_you_stop_is_killed_with_its_group(tmp_path: Path) -> None:
    pid_file = tmp_path / "pid"
    runs = runs_in(tmp_path)
    slow_kill(runs, pid_file)
    found = asyncio.run(run_kill_tests(runs, pid_file.exists))
    assert found is None
    assert not _alive(int(pid_file.read_text()))
    assert not (tmp_path / "trial-store" / SCRATCH).exists()


def test_what_the_tests_left_running_ends_with_the_run(tmp_path: Path) -> None:
    pid_file = tmp_path / "pid"
    runs = runs_in(tmp_path)
    left = f"""
import subprocess, pytest
@pytest.mark.sim
def test_a_kill_that_starts_a_helper():
    helper = subprocess.Popen(["sleep", "60"])
    open({str(pid_file)!r}, "w").write(str(helper.pid))
"""
    (runs.clone / "tests" / "service_table" / "test_kills.py").write_text(left)
    found = run_of(asyncio.run(run_kill_tests(runs, go_on)))
    assert (found.ran, found.passed) == (1, 1)
    helper = int(pid_file.read_text())
    # The helper is no child of this process, so it is reaped by another.
    for _ in range(50):
        if not _alive(helper):
            break
        time.sleep(0.1)
    assert not _alive(helper)


def test_a_run_in_which_no_test_ran_is_no_result(tmp_path: Path) -> None:
    runs = runs_in(tmp_path)
    point = point_named("ExperimentLedger")
    assert point is not None
    (runs.clone / "tests" / "contract" / "test_experiment_ledger.py").write_text(
        "def test_of_another_part():\n    pass\n"
    )
    found = asyncio.run(run_part_tests(runs, point, tmp_path / "book.py", go_on))
    assert isinstance(found, Refusal) and found.reason == "service_fault"
    assert found.message.text.startswith("The tests did not run: ")


def test_a_clone_whose_python_is_gone_could_not_start(tmp_path: Path) -> None:
    runs = runs_in(tmp_path)
    gone = SelfTestRuns(runs.clone, tmp_path / "no-python", runs.trial, runs.clock)
    found = asyncio.run(run_kill_tests(gone, go_on))
    assert isinstance(found, Refusal) and found.reason == "service_fault"
    assert found.message.text.startswith("The tests could not start: ")


def _plist(home: Path, program: list[str]) -> None:
    path = plist_path(home, unit("trial", "service"))
    path.parent.mkdir(parents=True)
    path.write_bytes(plistlib.dumps({"ProgramArguments": program}))


def test_the_trial_store_is_the_one_its_plist_s_settings_name(tmp_path: Path) -> None:
    settings = tmp_path / "service" / "trial.toml"
    settings.parent.mkdir()
    settings.write_text('[store]\ndir = "~/trial-store"\n')
    (tmp_path / "trial-store").mkdir()
    _plist(tmp_path, ["lamplighter", "--config", str(settings), "service", "run"])
    assert installed_trial_store(tmp_path) == tmp_path / "trial-store"


def test_no_trial_plist_or_settings_is_no_trial_copy(tmp_path: Path) -> None:
    assert installed_trial_store(tmp_path) is None
    _plist(tmp_path, ["lamplighter", "service", "run"])
    assert installed_trial_store(tmp_path) is None


def test_a_plist_whose_store_is_gone_is_no_trial_copy(tmp_path: Path) -> None:
    settings = tmp_path / "trial.toml"
    settings.write_text('[store]\ndir = "~/trial-store"\n')
    _plist(tmp_path, ["lamplighter", "--config", str(settings), "service", "run"])
    assert installed_trial_store(tmp_path) is None


def test_a_plist_naming_settings_that_are_gone_is_no_trial_copy(
    tmp_path: Path,
) -> None:
    gone = str(tmp_path / "gone.toml")
    _plist(tmp_path, ["lamplighter", "--config", gone, "service", "run"])
    assert installed_trial_store(tmp_path) is None


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


GOOD_BOOK = """
from lamplighter.adapters import FileLedger

def make_part(folder):
    return FileLedger(folder / "my-book.jsonl")
"""
# A book that keeps every row, even one that breaks the book's rules.
CARELESS_BOOK = """
from lamplighter.adapters.in_memory import InMemoryLedger

class CarelessBook(InMemoryLedger):
    async def append(self, row):
        self._rows.append(row)

def make_part(folder):
    return CarelessBook()
"""


def test_this_clone_s_contract_tests_take_your_part_alone(tmp_path: Path) -> None:
    store = tmp_path / "trial-store"
    store.mkdir()
    root = Path(__file__).parents[1]
    runs = SelfTestRuns(root, Path(sys.executable), lambda: store, SystemClock())
    point = point_named("ExperimentLedger")
    assert point is not None
    good, careless = tmp_path / "good.py", tmp_path / "careless.py"
    good.write_text(GOOD_BOOK)
    careless.write_text(CARELESS_BOOK)
    kept = run_of(asyncio.run(run_part_tests(runs, point, good, go_on)))
    assert kept.ran > 0 and kept.passed == kept.ran
    broke = run_of(asyncio.run(run_part_tests(runs, point, careless, go_on)))
    assert broke.ran == kept.ran and broke.passed < broke.ran
    assert broke.first_failure is not None
    assert "(yours" in broke.first_failure.text
