"""The product's own tests, run from the app on the trial copy.

Each run is `pytest` in the clone the service runs from, by the clone's
own Python, as a process group of its own. Its folders are made in a
folder of the trial copy's store and removed when it ends, so a run
touches nothing of yours. One run at a time, in your service and the
trial copy alike: a second waits for the first.
"""

import asyncio
import contextlib
import os
import plistlib
import shutil
import signal
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Literal, cast
from xml.etree import ElementTree

from lamplighter.adapters.file_lock import held
from lamplighter.app.connection_points import Point
from lamplighter.app.launchd import plist_path, unit
from lamplighter.app.service_commands import main_store
from lamplighter.core.link import marked
from lamplighter.ports import Clock
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

# The kill table is played in this many parts, one a day, in turn. One
# part is what a person waits for; all of them take hours.
KILL_PARTS = 28
KILL_SECONDS = 30 * 60
PART_SECONDS = 10 * 60
# The folder in the trial copy's store each run is made in.
SCRATCH = "self-tests"
# What a run tells the contract tests: the point, and the owner's module.
# `tests/contract/owner_part.py` reads the same two names.
OWNER_POINT = "LAMPLIGHTER_OWNER_POINT"
OWNER_PART = "LAMPLIGHTER_OWNER_PART"
# The id the contract tests give the owner's part, which `-k` keeps alone.
YOURS = "yours"
# The points whose contract tests build each part from an empty folder
# alone, so an outside module can give one with `make_part(folder)`.
OWNER_POINTS = frozenset(
    {"ConfigStore", "CredentialBroker", "ExperimentLedger", "RolloutLedger"}
)
NO_TRIAL = (
    "The trial copy is not set up, and the tests run on it. Set it up with"
    " `service install` on its settings."
)
_KILL_AGAIN_S = 0.1
# How often a run looks whether you asked to stop it.
_LOOK_S = 1.0
# The lock file in the trial copy's store that one run at a time holds.
LOCK = "self-tests.lock"
_SHOWN_CHARS = 500

# Gives the trial copy's store folder, or None when there is none.
type TrialStore = Callable[[], Path | None]
# Says whether you asked to stop the run.
type StopAsked = Callable[[], bool]


@dataclass(frozen=True)
class SelfTestRuns:
    """What a run of the tests needs: the clone, its Python, and the trial's store.

    `trial` is looked up at each run, as the trial copy may be set up or
    taken down while the service runs. A run that goes past its seconds is
    stopped.
    """

    clone: Path
    python: Path
    trial: TrialStore
    clock: Clock
    kill_seconds: float = KILL_SECONDS
    part_seconds: float = PART_SECONDS


def installed_trial_store(home: Path) -> Path | None:
    """Give the store of the trial copy whose service is installed, or None.

    The trial's plist names its settings, and the settings its store. A
    plist or settings that cannot be read is no trial copy.
    """
    try:
        with plist_path(home, unit("trial", "service")).open("rb") as file:
            values: object = plistlib.load(file)
    except (OSError, plistlib.InvalidFileException):
        return None
    settings = _settings_named(values)
    # `main_store` reads only `[store] dir`, which any instance's file has.
    store = None if settings is None else main_store(home, settings)
    # A plist that outlived its store names no trial copy.
    return store if isinstance(store, Path) and store.is_dir() else None


def _settings_named(values: object) -> Path | None:
    program = (
        cast(dict[str, object], values).get("ProgramArguments")
        if isinstance(values, dict)
        else None
    )
    if not isinstance(program, list):
        return None
    line = [str(each) for each in cast(list[object], program)]
    if "--config" not in line[:-1]:
        return None
    return Path(line[line.index("--config") + 1])


def kill_part(clock: Clock) -> str:
    """Give the part of the kill table today's run plays, as `--part` takes it."""
    return f"{clock.now().date().toordinal() % KILL_PARTS}/{KILL_PARTS}"


async def run_kill_tests(
    runs: SelfTestRuns, stop: StopAsked
) -> records.TestRun | Refusal | None:
    """Play today's part of the service's kill table: one kill at each write.

    None when you asked to stop it, and it was stopped.
    """
    tests = ["-m", "sim", "tests/service_table", "--part", kill_part(runs.clock)]
    return await _run(runs, _Tests(tests, {}, runs.kill_seconds), stop)


async def run_part_tests(
    runs: SelfTestRuns, point: Point, part: Path, stop: StopAsked
) -> records.TestRun | Refusal | None:
    """Run a point's contract tests on the owner's module alone.

    None when you asked to stop it, and it was stopped.
    """
    files = [f"tests/contract/{name}" for name in point.contract]
    named = {OWNER_POINT: point.name, OWNER_PART: str(part)}
    tests = _Tests([*files, "-k", YOURS], named, runs.part_seconds)
    return await _run(runs, tests, stop)


@dataclass(frozen=True)
class _Tests:
    """Which tests one run asks pytest for, the settings it adds, and its time."""

    names: Sequence[str]
    named: Mapping[str, str]
    seconds: float


async def _run(
    runs: SelfTestRuns, tests: _Tests, stop: StopAsked
) -> records.TestRun | Refusal | None:
    store = runs.trial()
    if store is None:
        return refusal("no_trial_copy", NO_TRIAL)
    # A lock on a file, as your service and the trial copy both run in the
    # trial copy's store, and each would remove the other's folder.
    async with held(str(store / LOCK)):
        scratch = store / SCRATCH
        # What a run killed part way left is removed first.
        shutil.rmtree(scratch, ignore_errors=True)
        try:
            return await _made_and_ran(runs, scratch, tests, stop)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)


async def _made_and_ran(
    runs: SelfTestRuns, scratch: Path, tests: _Tests, stop: StopAsked
) -> records.TestRun | Refusal | None:
    try:
        (scratch / "temp").mkdir(parents=True)
    except OSError as error:
        return refusal("service_fault", f"The tests could not start: {error}")
    return await _ran_in(runs, scratch, tests, stop)


async def _ran_in(
    runs: SelfTestRuns, scratch: Path, tests: _Tests, stop: StopAsked
) -> records.TestRun | Refusal | None:
    report, said = scratch / "report.xml", scratch / "output.txt"
    args = [
        *("-m", "pytest", "-q", "-p", "no:cacheprovider"),
        f"--junitxml={report}",
        f"--basetemp={scratch / 'tests'}",
        *tests.names,
    ]
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(Path.home()),
        "TMPDIR": str(scratch / "temp"),
        # The clone stays as it was: no byte code is written into it.
        "PYTHONDONTWRITEBYTECODE": "1",
        **tests.named,
    }
    with said.open("wb") as output:
        ended = await _ran(
            _Line(runs.python, args, runs.clone, env, output), tests, runs.clock, stop
        )
    return _result(ended, tests, report, said)


def _result(
    ended: "_Ended", tests: _Tests, report: Path, said: Path
) -> records.TestRun | Refusal | None:
    if ended == "stop":
        return None
    if ended == "time":
        return refusal(
            "service_fault",
            f"The tests ran past {tests.seconds / 60:.0f} minutes and were stopped.",
        )
    if isinstance(ended, OSError):
        return refusal("service_fault", f"The tests could not start: {ended}")
    found = _read_report(report) if ended in (0, 1, 2) else None
    if found is None:
        # Status 5 is pytest's "no test ran", which is no result either.
        return refusal("service_fault", f"The tests did not run: {_why_not_run(said)}")
    return found


@dataclass(frozen=True)
class _Line:
    """The Python one run starts: its arguments, folder, settings and output."""

    python: Path
    args: Sequence[str]
    folder: Path
    env: Mapping[str, str]
    output: BinaryIO


# How a run ended: its status, past its time, stopped as you asked, or not
# started at all.
type _Ended = int | Literal["time", "stop"] | OSError


async def _ran(line: _Line, tests: _Tests, clock: Clock, stop: StopAsked) -> _Ended:
    # Its whole group is killed when the run is stopped, goes past its time
    # or the work is cancelled: no test may outlive the folder it runs in.
    try:
        process = await asyncio.create_subprocess_exec(
            line.python,
            *line.args,
            cwd=line.folder,
            env=dict(line.env),
            stdin=subprocess.DEVNULL,
            stdout=line.output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    except OSError as error:
        # The clone's Python is gone, or the clone is.
        return error
    exited = asyncio.ensure_future(process.wait())
    try:
        return await _first_end(exited, tests.seconds, clock, stop)
    finally:
        await _killed(process.pid, exited, clock)


async def _first_end(
    exited: asyncio.Future[int], seconds: float, clock: Clock, stop: StopAsked
) -> _Ended:
    deadline = clock.monotonic() + seconds
    while not stop():
        left = deadline - clock.monotonic()
        if left <= 0:
            return "time"
        look = asyncio.ensure_future(clock.sleep(min(_LOOK_S, left)))
        await asyncio.wait({exited, look}, return_when=asyncio.FIRST_COMPLETED)
        look.cancel()
        if exited.done():
            return exited.result()
    return "stop"


async def _killed(pid: int, exited: asyncio.Future[int], clock: Clock) -> None:
    # macOS can drop a SIGKILL and still say it was sent, so it is sent
    # again until the process is reaped. Once more after that: what the
    # tests started is still in the group, and must not outlive the run.
    while not exited.done():
        _kill_group(pid)
        pause = asyncio.ensure_future(clock.sleep(_KILL_AGAIN_S))
        await asyncio.wait({exited, pause}, return_when=asyncio.FIRST_COMPLETED)
        pause.cancel()
    _kill_group(pid)


def _kill_group(pid: int) -> None:
    # A group that is gone already is no error.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGKILL)


def _read_report(path: Path) -> records.TestRun | None:
    try:
        root = ElementTree.parse(path).getroot()
    except (OSError, ElementTree.ParseError):
        return None
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    if suite is None:
        return None
    ran = _count(suite, "tests") - _count(suite, "skipped")
    failed = _count(suite, "failures") + _count(suite, "errors")
    return records.TestRun(
        ran=ran,
        passed=ran - failed,
        first_failure=_first_failure(suite),
        seconds=float(suite.get("time", "0")),
    )


def _count(suite: ElementTree.Element, name: str) -> int:
    return int(suite.get(name, "0"))


def _first_failure(suite: ElementTree.Element) -> records.MarkedText | None:
    for case in suite.iter("testcase"):
        failed = case.find("failure")
        if failed is None:
            failed = case.find("error")
        if failed is not None:
            why = (failed.get("message") or "").strip().splitlines()
            text = f"{_promise(case.get('name', ''))}: {why[0] if why else 'failed'}"
            return marked(text[:_SHOWN_CHARS], "harness")
    return None


def _promise(name: str) -> str:
    # A test's name says the promise it checks: `test_a_put_is_kept[file]`
    # is "a put is kept (file)".
    words, _, case = name.removeprefix("test_").partition("[")
    shown = words.replace("_", " ")
    return f"{shown} ({case.removesuffix(']')})" if case else shown


def _why_not_run(path: Path) -> str:
    # pytest names what stopped it on a line of its own that starts with
    # ERROR, before its last line, which says only that no tests ran.
    lines = path.read_text(encoding="utf-8", errors="replace").strip().splitlines()
    errors = [line for line in lines if line.startswith("ERROR")]
    shown = errors[0] if errors else lines[-1] if lines else "it printed nothing."
    return shown[:_SHOWN_CHARS]
