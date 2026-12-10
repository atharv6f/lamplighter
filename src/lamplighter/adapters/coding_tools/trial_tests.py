"""`run_tests` for a bench trial of a coding task, whose container is its copy.

A trial has no copy, no stage and no save. So the folder as the trial
began stands in for the base, and each call lists the folder, judges the
change by the same rules as a copy's, then runs the tests on an export.

The export is made as the copy's runner makes one on the Mac: in a run
folder of its own, out of the agent's reach, with a home and a temp
folder of the run's own. On the Mac the tests' wall keeps the agent's
processes out of the run folder; in a container the tests run as a user
of their own, and only that user may enter it. So a process the agent
left running cannot change the export, and nothing the agent wrote
outside the work folder, such as a file Python loads from a home
folder, is loaded by the tests.
"""

import asyncio
import json
from collections.abc import Coroutine, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from lamplighter.adapters.coding_tools.provider import (
    NO_ARGUMENTS,
    RUN_TESTS,
    no_such_tool,
    tests_entry,
)
from lamplighter.adapters.coding_tools.run_tests import tests_result
from lamplighter.adapters.coding_tools.trial_listing import (
    GIT_IGNORES_ALL,
    ListedFile,
    list_folder,
)
from lamplighter.adapters.coding_tools.trial_snapshot import (
    listed_tree,
    snapshot_of,
    tree_entries,
)
from lamplighter.ports import (
    Clock,
    Command,
    ExecResult,
    Executor,
    Failure,
    IdSource,
    JsonObject,
    Plan,
    TestReport,
    TestRules,
    ToolEntry,
    ToolResult,
    footer_result,
    is_under,
    protected_paths,
    verdict_before_tests,
    verdict_on_tests,
)

# The last characters of the tests' output a report keeps, as the Mac's
# runner keeps.
TAIL_CHARS = 16_000
# Ends every process of the step's user but the step itself. Only the
# tests run as their user, so this ends whatever they left running.
END_ALL = ("/bin/bash", "-c", "kill -KILL -1 2>/dev/null; true")
_CAPTURE_BYTES = 4 * 1024 * 1024
_STEP_SECONDS = 120
_STEP_CAPTURE_BYTES = 65_536
# Makes one run's folder in the runs folder and copies the work folder
# into it, then gives the run to the tests' user. The runs folder must
# be the step's own user's and closed to others' writes, so no folder
# above an export is the agent's. The copy leaves out what the listing
# does, and the paths it is given. Links are copied as links.
_MAKE = (
    GIT_IGNORES_ALL
    + r"""
import json, shutil, sys
runs, run, work, user, group, left = sys.argv[1:7]
left_out = set(json.loads(left))
os.makedirs(runs, mode=0o755, exist_ok=True)
info = os.lstat(runs)
mine = stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid()
if not mine or info.st_mode & 0o022:
    sys.exit(f"{runs} is not a folder only the harness may write.")
os.mkdir(run, 0o700)
def ignored(folder, names):
    rel = os.path.relpath(folder, work)
    top = rel == "."
    return [
        n for n in names
        if n == "__pycache__"
        or (top and n.casefold() == ".lamplighter")
        or (n if top else f"{rel}/{n}") in left_out
        or (
            stat.S_ISDIR(os.lstat(os.path.join(folder, n)).st_mode)
            and git_ignores_all(os.path.join(folder, n))
        )
    ]
shutil.copytree(work, os.path.join(run, "tree"), symlinks=True, ignore=ignored)
for name in ("home", "tmp"):
    os.mkdir(os.path.join(run, name), 0o700)
os.lchown(run, int(user), int(group))
for folder, folders, files in os.walk(run):
    for name in folders + files:
        os.lchown(os.path.join(folder, name), int(user), int(group))
"""
)
_REMOVE = r"""
import os, shutil, sys
if os.path.lexists(sys.argv[1]):
    shutil.rmtree(sys.argv[1])
"""


@dataclass(frozen=True, slots=True)
class TrialWalls:
    """The executors a trial's tests are made, run and cleared with.

    `agent` runs commands as the agent's own user, and lists the work
    folder. `root` makes, fills and removes each run's folder in `runs`,
    a folder only root may write. `tests` runs the tests as `tests_user`,
    a user of their own that nothing else runs as. Both may run in any
    folder.
    """

    agent: Executor
    root: Executor
    tests: Executor
    runs: str
    tests_user: tuple[int, int]


class TrialTests:
    """The `run_tests` tool of one trial. Satisfies ToolProvider.

    `base` is the work folder's listing at the trial's start. `env` is
    what every command of the trial gets. `python` is the container's own
    Python, which runs every step but the tests themselves.
    """

    def __init__(
        self,
        walls: TrialWalls,
        python: str,
        work: str,
        base: Sequence[ListedFile],
        rules: TestRules,
        env: Mapping[str, str],
        clock: Clock,
        ids: IdSource,
        output_cap: int,
    ) -> None:
        """Judge the work folder against `base`, under the task's rules."""
        self._walls = walls
        self._python_path = python
        self._work = work
        self._base = tuple(base)
        self._rules = rules
        self._env = dict(env)
        self._clock = clock
        self._ids = ids
        self._output_cap = output_cap

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give `run_tests`, as a copy's coding tools give it."""
        return (tests_entry(self._output_cap),)

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the trial's work folder, the one thing the tests read."""
        del name, arguments
        return f"workspace:{self._work}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Judge the folder as it is now: the change's rules first, then the tests.

        A cancel ends the tests and removes their folder, and then goes
        on, as the copy's tool passes on a stopped run.
        """
        if name != RUN_TESTS:
            return no_such_tool(name, "a read")
        if arguments:
            return ToolResult(NO_ARGUMENTS, True, "none")
        listed = await list_folder(
            self._walls.agent, self._python_path, self._work, self._work, self._env
        )
        if isinstance(listed, Failure):
            return listed
        # Diffs and line counts of a large change take a while, so they
        # are made off the event loop, which other trials share.
        snapshot = await asyncio.to_thread(snapshot_of, self._base, listed)
        base = tree_entries(self._base)
        before = verdict_before_tests(snapshot, self._rules, base)
        if before is not None:
            return tests_result(before, footer_result(snapshot, before, None))
        run = f"{self._walls.runs}/{self._ids.new_id()}"
        report = await self._tested_then_cleared(listed, run)
        verdict = verdict_on_tests(snapshot, report, self._rules, base)
        return tests_result(verdict, footer_result(snapshot, verdict, report))

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Refuse: a trial's coding tools change nothing."""
        return no_such_tool(name, "a change")

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: a trial's coding tools change nothing."""
        return no_such_tool(name, "a change")

    async def check(self, probe: JsonObject) -> bool | None:
        """Say nothing: no change of this provider has a probe."""
        return None

    async def _tested_then_cleared(
        self, listed: Sequence[ListedFile], run: str
    ) -> TestReport:
        begun = self._clock.monotonic()
        try:
            report = await self._tested(listed, run)
        finally:
            # The clearing runs to its end whatever cancel comes, also
            # after a bug's exception, so no process or folder of the run
            # is left. A cancel goes on after it.
            problem = await _to_the_end(self._cleared(run))
        if problem is not None:
            return _could_not_run(problem, self._clock.monotonic() - begun)
        return report

    async def _tested(self, listed: Sequence[ListedFile], run: str) -> TestReport:
        """Export the folder as `listed` has it into `run`, then run the tests there.

        The export is listed too, and must be what the folder was: a
        process the agent left running could change the folder while it
        is copied.
        """
        begun = self._clock.monotonic()
        left_out = _left_out(listed, self._base, self._rules)
        user, group = self._walls.tests_user
        made = await self._as_root(
            _MAKE,
            self._walls.runs,
            run,
            self._work,
            str(user),
            str(group),
            json.dumps(sorted(left_out)),
        )
        if made is not None:
            why = f"The tests' folder could not be made: {made}"
            return _could_not_run(why, self._clock.monotonic() - begun)
        exported = await list_folder(
            self._walls.root, self._python_path, f"{run}/tree", "/", self._env
        )
        if isinstance(exported, Failure):
            return _could_not_run(exported.message, self._clock.monotonic() - begun)
        kept = [item for item in listed if item.path not in left_out]
        if listed_tree(exported) != listed_tree(kept):
            why = "The work folder changed while it was copied for the tests."
            return _could_not_run(why, self._clock.monotonic() - begun)
        return await self._tests(run)

    async def _tests(self, run: str) -> TestReport:
        started = self._clock.monotonic()
        # A home and a temp folder of the run's own, as the Mac's runner
        # gives, so nothing the agent left in its own is loaded.
        env = self._env | {
            "HOME": f"{run}/home",
            "TMPDIR": f"{run}/tmp",
            "TMPPREFIX": f"{run}/tmp/zsh",
        }
        command = Command(
            argv=self._rules.command,
            cwd=f"{run}/tree",
            env=env,
            profile="workspace_write",
            wall_ms=self._rules.seconds * 1000,
            capture_bytes=_CAPTURE_BYTES,
        )
        ended = await self._walls.tests.run(command)
        seconds = self._clock.monotonic() - started
        if isinstance(ended, Failure):
            return _could_not_run(ended.message, seconds)
        return _report(ended, seconds)

    async def _cleared(self, run: str) -> str | None:
        """End what the tests left running, then remove the run's folder.

        Gives what could not be cleared. A run whose folder was never
        made is cleared.
        """
        ended = await self._walls.tests.run(
            Command(
                argv=END_ALL,
                cwd="/",
                env=self._env,
                profile="workspace_write",
                wall_ms=_STEP_SECONDS * 1000,
                capture_bytes=_STEP_CAPTURE_BYTES,
            )
        )
        if isinstance(ended, Failure) or ended.exit_code != 0:
            return "What the tests left running could not be ended."
        if await self._as_root(_REMOVE, run) is not None:
            return f"The tests' folder {run} could not be removed."
        return None

    async def _as_root(self, script: str, *argv: str) -> str | None:
        """Run a step of Python as root, and give why it failed, or None."""
        # `-I -S` reads no variable, no folder of a user's and no site
        # file, so nothing the agent left changes how a step runs.
        command = Command(
            argv=(self._python_path, "-I", "-S", "-c", script, *argv),
            cwd="/",
            env=self._env,
            profile="workspace_write",
            wall_ms=_STEP_SECONDS * 1000,
            capture_bytes=_STEP_CAPTURE_BYTES,
        )
        ended = await self._walls.root.run(command)
        if isinstance(ended, Failure):
            return ended.message
        if ended.cancelled:
            raise asyncio.CancelledError
        if ended.exit_code != 0:
            said = ended.output.decode("utf-8", "replace").strip().splitlines()
            return said[-1] if said else "the step did not end well."
        return None


def _left_out(
    listed: Sequence[ListedFile], base: Sequence[ListedFile], rules: TestRules
) -> set[str]:
    """Give the paths the export leaves out: those added under a protected path.

    The export takes the protected paths from the base, as the copy's
    export does, so a test file the change added inside a protected
    folder does not run. Any other change under a protected path broke a
    rule, and so never gets this far.
    """
    protected = protected_paths(rules)
    had = {item.path for item in base}
    return {
        item.path
        for item in listed
        if item.path not in had and any(is_under(item.path, p) for p in protected)
    }


async def _to_the_end[T](work: Coroutine[Any, Any, T]) -> T:
    """Await the work to its end through any cancel, then pass the cancel on."""
    task = asyncio.ensure_future(work)
    cancelled = False
    while True:
        try:
            done = await asyncio.shield(task)
        except asyncio.CancelledError:
            # Only the event loop's shutdown cancels the work itself.
            if task.cancelled():
                raise
            cancelled = True
            continue
        if cancelled:
            raise asyncio.CancelledError
        return done


def _could_not_run(why: str, seconds: float) -> TestReport:
    return TestReport("could_not_run", None, why, None, round(seconds * 1000))


def _report(ended: ExecResult, seconds: float) -> TestReport:
    # A cancel ends the call too, as the copy's runner gives `stopped`
    # and its tool ends the cancel there.
    if ended.cancelled:
        raise asyncio.CancelledError
    ms = round(seconds * 1000)
    tail = ended.output.decode("utf-8", "replace")[-TAIL_CHARS:]
    if ended.timed_out:
        return TestReport("timed_out", None, tail, None, ms)
    if ended.exit_code is None:
        return TestReport("signal", None, tail, None, ms)
    return TestReport("exited", ended.exit_code, tail, None, ms)
