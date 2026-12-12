"""Running a repository's tests on a fresh export of one snapshot, behind a wall.

Each run gets a folder of its own, `checks/<id>`, with the export in
`tree`, a scratch folder `lamplighter-tests-<id>` in a folder with a short
path, and a wall marker `walls/<id>`. The export is made a git repository
of one commit behind a wall, as many tests read their own repository. A uv
repository's venv is synced offline in a second wall, then the tests run in
a third that cannot change that venv. Whatever the tests leave running is
killed, the recorder's records are read, and the folder is removed, also
when the run is stopped.
"""

import asyncio
import contextlib
import os
import shutil
import stat
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lamplighter.adapters.file_lock import held
from lamplighter.adapters.remove_tree import remove_tree
from lamplighter.adapters.test_runner.lines_seen import lines_seen
from lamplighter.adapters.uv_offline import cache_lock, clone, sync_command
from lamplighter.ports import (
    VENV,
    Clock,
    Command,
    CopyWall,
    ExecResult,
    Executor,
    Failure,
    FrozenPath,
    IdSource,
    LinesSeen,
    TestEnd,
    TestJob,
    TestReport,
    WallProcesses,
    Workspace,
    is_under,
)

# Makes the executor behind one wall of a run: its folders, its frozen
# paths and its marker, and whether it may use the Mac's own network.
type TestsWalls = Callable[[CopyWall, bool], Executor]

_SOURCE = "TestRunner"
# The recorder's source, copied into each run's scratch as
# `sitecustomize.py`, which every Python of the run loads at its start.
RECORDER = str(Path(__file__).with_name("sitecustomize.py"))
# The most of the tests' output kept, and the most of it a report holds.
_CAPTURE_BYTES = 4 * 1024 * 1024
# A run's scratch is this and the run's id, in the folder of scratches.
SCRATCH_PREFIX = "lamplighter-tests-"
TAIL_CHARS = 16_000
# Run as `bash -c SCRIPT repository <date>` in the export.
_REPOSITORY_SCRIPT = (Path(__file__).parent / "repository_script.sh").read_text()
# The most time the commit of a large export may take.
_REPOSITORY_MS = 600_000
# The commit's author and committer, so no setting of yours is read.
_HARNESS = ("Lamplighter", "lamplighter@localhost.invalid")


@dataclass(frozen=True, slots=True)
class _Place:
    """The folders and the marker of one run."""

    folder: str
    scratch: str
    marker: str

    @property
    def tree(self) -> str:
        return os.path.join(self.folder, "tree")

    @property
    def recorder(self) -> str:
        return os.path.join(self.scratch, "recorder")

    @property
    def records(self) -> str:
        return os.path.join(self.scratch, "recorder-out")

    @property
    def venv(self) -> str:
        return os.path.join(self.scratch, VENV)


@dataclass(frozen=True, slots=True)
class _Ended:
    """How the command ended, before the lines seen are read."""

    ended: TestEnd
    exit_code: int | None
    output_tail: str


class WallTestRunner:
    """Runs tests on exports under `root`, behind the walls `walls` makes.

    Satisfies TestRunner.
    """

    def __init__(
        self,
        root: str,
        scratches: str,
        workspace: Workspace,
        walls: TestsWalls,
        processes: WallProcesses,
        uv: str,
        git: str,
        path: str,
        ids: IdSource,
        clock: Clock,
    ) -> None:
        """Keep runs under `root`, exporting from `workspace`.

        Each run's scratch folder is made in `scratches`, which must have a
        short path. The tests' temp folder lies in the scratch, and a test
        that serves a unix socket in it fails when the socket's path passes
        the 103 bytes a Mac allows. `uv` is the program the sync runs, `git`
        the one that makes the export a repository, and `path` the PATH
        every command gets after the venv's folder. `processes` kills what
        the tests leave behind their wall.
        """
        self._root = root
        self._scratches = scratches
        self._workspace = workspace
        self._walls = walls
        self._processes = processes
        self._uv = uv
        self._git = git
        self._path = path
        self._ids = ids
        self._clock = clock

    async def run(self, job: TestJob) -> TestReport:
        """Run the job's tests, and say how they ended."""
        begun = self._clock.monotonic()
        name = self._ids.new_id()
        place = self._place(name)
        # A cancel that lands outside a command, as in the export, is a stop
        # too. The clearing runs to its end whatever cancel comes, and also
        # after a bug's exception, so no process or folder of the run is
        # left. The cancel is not passed on: the port gives `stopped`.
        ended, seen = _stopped(), None
        try:
            with contextlib.suppress(asyncio.CancelledError):
                ended, seen = await self._run_in(job, place)
        finally:
            problem, cancelled = await _to_the_end(self._clear(place))
        if cancelled:
            ended, seen = _stopped(), None
        elif problem is not None and ended.ended != "stopped":
            ended, seen = _could_not_run(problem), None
        ms = round((self._clock.monotonic() - begun) * 1000)
        return TestReport(ended.ended, ended.exit_code, ended.output_tail, seen, ms)

    async def clear_left(self) -> tuple[str, ...]:
        """Clear each run a stopped process left, and give what could not be cleared.

        For the service's start, before any run: a run cut off by a kill
        of the service keeps its folder, and maybe processes behind its
        wall. Each is cleared as a run's own end clears it.
        """
        # The git workspace fills a repository's uv cache in a folder here
        # too, which no wall ran in. Clearing it is harmless: no copy is
        # made while the service starts, and a fill clears its folder
        # before it begins.
        try:
            names = sorted(os.listdir(os.path.join(self._root, "checks")))
        except FileNotFoundError:
            return ()
        except OSError as error:
            return (f"The tests' runs could not be listed: {error.strerror}.",)
        problems: list[str] = []
        for name in names:
            problem = await self._clear(self._place(name))
            if problem is not None:
                problems.append(problem)
        return tuple(problems)

    def _place(self, name: str) -> _Place:
        return _Place(
            os.path.join(self._root, "checks", name),
            os.path.join(self._scratches, f"{SCRATCH_PREFIX}{name}"),
            os.path.join(self._root, "walls", name),
        )

    async def _run_in(
        self, job: TestJob, place: _Place
    ) -> tuple[_Ended, tuple[LinesSeen, ...] | None]:
        listed = _recorded(job)
        made = _make_place(place, listed)
        if made is not None:
            return _could_not_run(made), None
        exported = await self._workspace.export(
            job.workspace_id, job.commit, place.tree, job.rules
        )
        if exported is not None:
            return _could_not_run(
                f"The snapshot could not be exported: {exported.message}"
            ), None
        repository = await self._repository(place)
        if repository is not None:
            return repository, None
        if job.rules.env == "uv":
            synced = await self._sync(job, place)
            if synced is not None:
                return synced, None
        ended = await self._test(job, place, listed)
        if ended.ended == "stopped":
            return ended, None
        left = await self._processes.end(place.marker)
        if left is not None:
            return _could_not_run(_left_message(left)), None
        if not listed:
            return ended, None
        # In a thread, as the records may be many and large, and the
        # service's other sessions go on meanwhile.
        return ended, await asyncio.to_thread(lines_seen, place.records, listed)

    async def _repository(self, place: _Place) -> _Ended | None:
        """Make the export a git repository of one commit, behind a wall.

        The commit is of the export, not the snapshot: its protected files
        are the base's, and the new test files are left out.
        """
        # As in the sync, nothing here may change the recorder; git reaches
        # no network, so its wall opens no loopback.
        frozen = (FrozenPath("folder", place.recorder),)
        wall = self._walls(
            CopyWall(place.tree, place.scratch, frozen, place.marker), False
        )
        date = f"@{int(self._clock.now().timestamp())} +0000"
        env = self._env(place) | {
            "GIT": self._git,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_ATTR_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_AUTHOR_NAME": _HARNESS[0],
            "GIT_AUTHOR_EMAIL": _HARNESS[1],
            "GIT_COMMITTER_NAME": _HARNESS[0],
            "GIT_COMMITTER_EMAIL": _HARNESS[1],
        }
        command = Command(
            argv=("/bin/bash", "-c", _REPOSITORY_SCRIPT, "repository", date),
            cwd=place.tree,
            env=env,
            profile="workspace_write",
            wall_ms=_REPOSITORY_MS,
            capture_bytes=_CAPTURE_BYTES,
        )
        ended = _ended(await wall.run(command))
        if ended.ended == "stopped":
            return ended
        if ended.ended != "exited" or ended.exit_code != 0:
            return _could_not_run(
                f"The export could not be made a git repository.\n{ended.output_tail}"
            )
        return None

    async def _sync(self, job: TestJob, place: _Place) -> _Ended | None:
        """Sync the venv offline from a clone of the repository's cache."""
        cache = os.path.join(self._root, "cache", job.rules.repo)
        into = os.path.join(place.scratch, "uv-cache")
        if not os.path.isdir(cache):
            return _could_not_run(
                f"The uv cache {cache} is not there. A copy's create fills it."
            )
        # The cache's lock, so no fill changes it while it is copied.
        try:
            async with held(cache_lock(cache)):
                copied = await clone(cache, into, _SOURCE)
        except OSError as error:
            return _could_not_run(
                f"The uv cache's lock could not be taken: {error.strerror}."
            )
        if copied is not None:
            return _could_not_run(copied.message)
        # The sync writes the venv, which the tests' own wall freezes.
        frozen = (FrozenPath("folder", place.recorder),)
        wall = self._walls(
            CopyWall(place.tree, place.scratch, frozen, place.marker),
            job.rules.loopback,
        )
        command = sync_command(self._uv, place.tree, into, self._env(place))
        ended = _ended(await wall.run(command))
        if ended.ended == "stopped":
            return ended
        if ended.ended != "exited" or ended.exit_code != 0:
            return _could_not_run(
                f"The sync of the tests' venv failed.\n{ended.output_tail}"
            )
        return None

    async def _test(self, job: TestJob, place: _Place, listed: Sequence[str]) -> _Ended:
        frozen = (
            FrozenPath("folder", place.recorder),
            FrozenPath("folder", place.venv),
        )
        wall = self._walls(
            CopyWall(place.tree, place.scratch, frozen, place.marker),
            job.rules.loopback,
        )
        env = self._env(place)
        if listed:
            env |= {
                "PYTHONPATH": place.recorder,
                "LAMPLIGHTER_RECORD_ROOT": place.tree,
                "LAMPLIGHTER_RECORD_OUT": place.records,
                "LAMPLIGHTER_RECORD_LIST": os.path.join(place.recorder, "files"),
            }
        command = Command(
            argv=job.rules.command,
            cwd=place.tree,
            env=env,
            profile="workspace_write",
            wall_ms=job.rules.seconds * 1000,
            capture_bytes=_CAPTURE_BYTES,
        )
        return _ended(await wall.run(command))

    def _env(self, place: _Place) -> dict[str, str]:
        """Give the variables every command of the run gets, and nothing of yours."""
        tmp = os.path.join(place.scratch, "tmp")
        return {
            "PATH": f"{place.venv}/bin:{self._path}",
            "HOME": os.path.join(place.scratch, "home"),
            "TMPDIR": tmp,
            # zsh makes its temp files under this, not under TMPDIR.
            "TMPPREFIX": os.path.join(tmp, "zsh"),
            "LANG": "en_US.UTF-8",
            "TERM": "dumb",
            "NO_COLOR": "1",
            # uv uses only the venv the sync made, and never the network.
            "UV_PROJECT_ENVIRONMENT": place.venv,
            "UV_OFFLINE": "1",
            "UV_NO_CACHE": "1",
            "UV_PYTHON_DOWNLOADS": "never",
        }

    async def _clear(self, place: _Place) -> str | None:
        """End what the run left, then remove its wall files, scratch and folder.

        Gives what could not be cleared. With processes still running, all
        is kept, since they could write in it while it is removed;
        `clear_left` tries again at the service's next start.
        """
        left = await self._processes.end(place.marker)
        if left is not None:
            return _left_message(left)
        # The folder goes last: `clear_left` finds a run by its folder, so a
        # kill between any two removals leaves a folder it clears at the
        # next start, and never wall files or a scratch no start would find.
        walls = Path(place.marker).parent
        # The profiles a wall wrote beside the marker, then the marker.
        for path in [*walls.glob(f"{Path(place.marker).name}.*"), Path(place.marker)]:
            try:
                path.unlink(missing_ok=True)
            except OSError as error:
                return f"The wall's file {path} could not be removed: {error.strerror}."
        # The scratch goes before the folder, which is how a start finds it.
        problem = _remove_scratch(place.scratch)
        if problem is not None:
            return problem
        if not remove_tree(place.folder):
            return f"The tests' folder {place.folder} could not be removed."
        return None


def _recorded(job: TestJob) -> list[str]:
    """Give the changed Python files the recorder watches, by the rules' `record`."""
    # A path with a line break cannot be one line of the recorder's list.
    return [
        path
        for path in job.changed
        if "\n" not in path
        and any(is_under(path, folder) for folder in job.rules.record)
    ]


def _remove_scratch(path: str) -> str | None:
    """Remove a run's scratch folder, if it is a folder of this user's.

    The scratch may lie in a folder every user can write, such as
    `/Users/Shared`. There another user may put a link or a folder of their
    own at a scratch's name once the scratch is gone, and the removal must
    follow neither. A folder of this user's, in a folder whose sticky bit
    lets no other user rename or remove what is in it, cannot be swapped
    while it is removed.
    """
    try:
        found = os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError as error:
        return f"The tests' scratch {path} could not be read: {error.strerror}."
    if not stat.S_ISDIR(found.st_mode) or found.st_uid != os.getuid():
        return f"The tests' scratch {path} is not a folder of yours, so it was left."
    if not remove_tree(path):
        return f"The tests' scratch {path} could not be removed."
    return None


def _make_place(place: _Place, listed: Sequence[str]) -> str | None:
    """Make the run's folders and marker, and the recorder when it watches files."""
    try:
        os.makedirs(place.tree)
        # Made new and for this user alone: a folder or link of that name
        # already there, maybe another user's, stops the run.
        os.mkdir(place.scratch, 0o700)
        for name in ("home", "tmp", "recorder", "recorder-out"):
            os.makedirs(os.path.join(place.scratch, name))
        os.makedirs(os.path.dirname(place.marker), exist_ok=True)
        Path(place.marker).touch()
        if listed:
            shutil.copyfile(RECORDER, os.path.join(place.recorder, "sitecustomize.py"))
            Path(place.recorder, "files").write_text(
                "".join(f"{path}\n" for path in listed), encoding="utf-8"
            )
    except OSError as error:
        return f"The tests' folders could not be made: {error.strerror}."
    return None


def _ended(ran: ExecResult | Failure) -> _Ended:
    if isinstance(ran, Failure):
        return _could_not_run(ran.message)
    tail = ran.output.decode("utf-8", "replace")[-TAIL_CHARS:]
    if ran.cancelled:
        return _Ended("stopped", None, tail)
    if ran.timed_out:
        return _Ended("timed_out", None, tail)
    if ran.exit_code is None:
        # A signal from outside, or the kill at the output's cap.
        return _Ended("signal", None, tail)
    return _Ended("exited", ran.exit_code, tail)


def _could_not_run(reason: str) -> _Ended:
    return _Ended("could_not_run", None, reason[-TAIL_CHARS:])


def _stopped() -> _Ended:
    return _Ended("stopped", None, "The tests were stopped.")


def _left_message(left: Failure) -> str:
    return f"Processes the tests started could not be ended: {left.message}"


async def _to_the_end[T](work: Coroutine[Any, Any, T]) -> tuple[T, bool]:
    """Await the work to its end through any cancel, and say whether one came."""
    task = asyncio.ensure_future(work)
    cancelled = False
    while True:
        try:
            return await asyncio.shield(task), cancelled
        except asyncio.CancelledError:
            # Only the event loop's shutdown cancels the work itself.
            if task.cancelled():
                raise
            cancelled = True
