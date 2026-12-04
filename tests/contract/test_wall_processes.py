"""The promises of the wall-processes port, on the fake and on the real wall.

The laws every adapter keeps run on both. The real wall's own laws, that a
process outside every sandbox, behind an ordinary wall or in a sandbox that
may read the whole home folder is never touched, run on it alone: the fake
has no such processes, so a test of them on it could not fail.
"""

import asyncio
import ctypes
import errno
import os
import shutil
import signal
import subprocess
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Protocol

import pytest

from lamplighter.adapters import FakeWallProcesses, SystemClock
from lamplighter.adapters.seatbelt import (
    CodingWall,
    SeatbeltExecutor,
    SeatbeltWallProcesses,
)
from lamplighter.ports import (
    END_WITHIN_S,
    Command,
    ExecResult,
    Failure,
    WallProcesses,
)
from tests.contract.test_executor import is_alive_here
from tests.fake_clock import FakeClock

# A child that leaves the command's process group for a session of its own,
# so the executor's kill of the group misses it. It writes its id once it is
# out, and then waits as a server a test started would.
LEAVES_THE_GROUP = """
use POSIX;
if (fork()) {
    # The executor kills the group as the command ends, so the command
    # waits until the child is out of it.
    select(undef, undef, undef, 0.01) until -e $ARGV[0];
    exit 0;
}
POSIX::setsid();
open(STDIN, "<", "/dev/null");
open(STDOUT, ">", "/dev/null");
open(STDERR, ">", "/dev/null");
open(my $out, ">", "$ARGV[0].new");
print $out $$;
close($out);
rename("$ARGV[0].new", $ARGV[0]);
sleep 300;
"""


class Kind(Protocol):
    """One adapter, and a way to leave a process behind a wall for it."""

    @property
    def processes(self) -> WallProcesses:
        """Give the adapter under test."""
        ...

    def marker(self, name: str) -> str:
        """Give the marker of a new wall."""
        ...

    def leave(self, marker: str) -> str:
        """Leave one process behind the wall of `marker`, and give its handle."""
        ...

    def alive(self, handle: str) -> bool:
        """Tell whether the process of `handle` still runs."""
        ...


class FakeKind:
    """The fake: a handle is the marker, alive while its wall has processes."""

    def __init__(self) -> None:
        self.processes = FakeWallProcesses()

    def marker(self, name: str) -> str:
        return f"/walls/{name}"

    def leave(self, marker: str) -> str:
        self.processes.start(marker)
        return marker

    def alive(self, handle: str) -> bool:
        return self.processes.running.get(handle, 0) > 0


class SeatbeltKind:
    """The real wall, in a folder of the test's own in the home folder.

    A wall's marker must be under a folder every wall closes, as the
    executor checks, and the home folder is one.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self.processes = SeatbeltWallProcesses(SystemClock())
        self.started: list[int] = []
        self.sleeping: list[subprocess.Popen[bytes]] = []
        for folder in ("work", "scratch/home", "scratch/tmp", "state", "walls"):
            (root / folder).mkdir(parents=True)

    def marker(self, name: str) -> str:
        path = self.root / "walls" / name
        path.touch()
        # A command behind the wall makes the marker's twin, as at a create.
        self.run_in(self.wall(CodingWall((), None, str(path))), "/usr/bin/true")
        return str(path)

    def leave(self, marker: str) -> str:
        return str(self.leave_in(self.wall(CodingWall((), None, marker))))

    def alive(self, handle: str) -> bool:
        return is_alive_here(int(handle))

    def wall(self, coding: CodingWall | None = None) -> SeatbeltExecutor:
        return SeatbeltExecutor(
            str(self.root / "work"),
            str(self.root / "scratch"),
            str(self.root / "state"),
            (),
            SystemClock(),
            coding,
        )

    def leave_in(self, wall: SeatbeltExecutor) -> int:
        """Run the leaving child behind `wall`, and give its process id."""
        written = self.root / "work" / f"left-{len(self.started)}"
        self.run_in(wall, "/usr/bin/perl", "-e", LEAVES_THE_GROUP, written.name)
        pid = int(_written(written))
        self.started.append(pid)
        return pid

    def run_in(self, wall: SeatbeltExecutor, *argv: str) -> None:
        """Run a command behind `wall`, in the work folder, and see it end well."""
        command = Command(
            argv=argv,
            cwd=str(self.root / "work"),
            env={"PATH": "/usr/bin:/bin"},
            profile="workspace_write",
            wall_ms=30_000,
            capture_bytes=100_000,
        )
        ended = asyncio.run(wall.run(command))
        assert isinstance(ended, ExecResult), ended
        assert ended.exit_code == 0, ended

    def end_all(self) -> None:
        for pid in self.started:
            _kill_if_running(pid)
        for sleeping in self.sleeping:
            sleeping.kill()
            sleeping.wait()
        shutil.rmtree(self.root, ignore_errors=True)


def _written(path: Path) -> str:
    # The child writes its id a moment after the command has ended.
    deadline = time.monotonic() + 10.0
    while not path.exists():
        assert time.monotonic() < deadline, f"{path.name} was never written"
        time.sleep(0.01)
    return path.read_text()


def _kill_if_running(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return


@pytest.fixture
def seatbelt() -> Iterator[SeatbeltKind]:
    home = Path(os.path.realpath(Path.home()))
    made = SeatbeltKind(home / f"lamplighter-wall-processes-test-{os.getpid()}")
    try:
        yield made
    finally:
        made.end_all()


@pytest.fixture(
    params=[
        pytest.param("fake", id="fake"),
        pytest.param("seatbelt", id="seatbelt", marks=pytest.mark.sandbox),
    ]
)
def kind(request: pytest.FixtureRequest) -> Kind:
    if request.param == "fake":
        return FakeKind()
    return request.getfixturevalue("seatbelt")


def end(kind: Kind, marker: str) -> None | Failure:
    return asyncio.run(kind.processes.end(marker))


def test_a_process_left_behind_the_wall_is_ended(kind: Kind) -> None:
    marker = kind.marker("w1")
    left = kind.leave(marker)
    assert kind.alive(left)
    assert end(kind, marker) is None
    assert not kind.alive(left)


def test_a_process_behind_another_coding_wall_is_left_running(kind: Kind) -> None:
    marker, other = kind.marker("w1"), kind.marker("w2")
    kind.leave(marker)
    left = kind.leave(other)
    assert end(kind, marker) is None
    assert kind.alive(left)


def test_a_wall_with_nothing_left_ends_at_once(kind: Kind) -> None:
    started = time.monotonic()
    assert end(kind, kind.marker("w1")) is None
    assert time.monotonic() - started < END_WITHIN_S


def test_the_fake_gives_unavailable_for_a_process_no_kill_ends() -> None:
    fake = FakeKind()
    marker = fake.marker("w1")
    left = fake.leave(marker)
    fake.processes.undying.add(marker)
    ended = end(fake, marker)
    assert isinstance(ended, Failure)
    assert (ended.kind, ended.effect) == ("unavailable", "unknown")
    assert fake.alive(left)


@pytest.mark.sandbox
def test_a_wall_whose_twin_was_never_made_has_none_left(
    seatbelt: SeatbeltKind,
) -> None:
    # The executor makes the twin before each command, so no command ran
    # behind this wall.
    marker = seatbelt.root / "walls" / "w1"
    marker.touch()
    assert end(seatbelt, str(marker)) is None


@pytest.mark.sandbox
def test_a_marker_named_through_a_link_finds_the_wall(seatbelt: SeatbeltKind) -> None:
    # The wall's rule names the marker's real path, as the executor writes
    # it, and the sandbox's check follows the link to it.
    marker = seatbelt.marker("w1")
    left = int(seatbelt.leave(marker))
    linked = seatbelt.root / "linked"
    linked.symlink_to(seatbelt.root / "walls")
    assert end(seatbelt, str(linked / "w1")) is None
    assert not is_alive_here(left)


@pytest.mark.sandbox
def test_a_process_outside_every_sandbox_is_left_running(
    seatbelt: SeatbeltKind,
) -> None:
    marker = seatbelt.marker("w1")
    seatbelt.leave(marker)
    outside = subprocess.Popen(["/bin/sleep", "300"])
    try:
        assert end(seatbelt, marker) is None
        assert outside.poll() is None
    finally:
        outside.kill()
        outside.wait()


@pytest.mark.sandbox
def test_a_process_behind_an_ordinary_wall_is_left_running(
    seatbelt: SeatbeltKind,
) -> None:
    marker = seatbelt.marker("w1")
    seatbelt.leave(marker)
    ordinary = seatbelt.leave_in(seatbelt.wall())
    assert end(seatbelt, marker) is None
    assert is_alive_here(ordinary)


def sandboxed_sleep(seatbelt: SeatbeltKind, profile: str) -> subprocess.Popen[bytes]:
    """Start a sleep in a sandbox of `profile`, once the sandbox holds it."""
    ready = seatbelt.root / f"ready-{len(seatbelt.sleeping)}"
    sleeping = subprocess.Popen(
        [
            "/usr/bin/sandbox-exec",
            "-p",
            profile,
            "/bin/sh",
            "-c",
            f"touch {ready} && exec /bin/sleep 300",
        ]
    )
    seatbelt.sleeping.append(sleeping)
    # sandbox-exec puts itself in the sandbox before it runs the shell.
    _written(ready)
    return sleeping


@pytest.mark.sandbox
def test_a_process_in_a_sandbox_that_reads_everything_is_left_running(
    seatbelt: SeatbeltKind,
) -> None:
    # As Spotlight's helpers are: in a sandbox, and free to read the home
    # folder, so free to read the marker too.
    marker = seatbelt.marker("w1")
    seatbelt.leave(marker)
    broad = sandboxed_sleep(seatbelt, "(version 1) (allow default)")
    assert end(seatbelt, marker) is None
    assert broad.poll() is None


@pytest.mark.sandbox
def test_a_process_given_the_marker_file_alone_is_left_running(
    seatbelt: SeatbeltKind,
) -> None:
    # As an app is that was given the file through an Open panel: in a
    # sandbox that closes the folder and opens the marker alone.
    marker = seatbelt.marker("w1")
    seatbelt.leave(marker)
    walls = seatbelt.root / "walls"
    given = sandboxed_sleep(
        seatbelt,
        f'(version 1) (allow default) (deny file-read* (subpath "{walls}"))'
        f' (allow file-read* (literal "{marker}"))',
    )
    assert end(seatbelt, marker) is None
    assert given.poll() is None


@pytest.mark.sandbox
def test_a_check_that_answers_wrongly_gives_unavailable(
    seatbelt: SeatbeltKind, monkeypatch: pytest.MonkeyPatch
) -> None:
    # With a filter that is not the path's, the check cannot say that this
    # process may read the folder, so no answer of it can be trusted.
    import lamplighter.adapters.seatbelt.wall_processes as module

    marker = seatbelt.marker("w1")
    left = int(seatbelt.leave(marker))
    monkeypatch.setattr(module, "_FILTER_PATH", 99)
    ended = end(seatbelt, marker)
    assert isinstance(ended, Failure)
    assert (ended.kind, ended.effect) == ("unavailable", "unknown")
    assert is_alive_here(left)


@pytest.mark.sandbox
def test_a_process_that_outlives_the_kills_gives_unavailable(
    seatbelt: SeatbeltKind, monkeypatch: pytest.MonkeyPatch
) -> None:
    import lamplighter.adapters.seatbelt.wall_processes as module

    marker = seatbelt.marker("w1")
    left = int(seatbelt.leave(marker))

    def no_kill(pid: int) -> None:
        return None

    monkeypatch.setattr(module, "_kill", no_kill)
    clock = FakeClock()
    ended = asyncio.run(SeatbeltWallProcesses(clock).end(marker))
    assert isinstance(ended, Failure)
    assert (ended.kind, ended.effect) == ("unavailable", "unknown")
    assert "1 still ran" in ended.message
    assert clock.seconds >= END_WITHIN_S
    assert is_alive_here(left)


def test_a_machine_without_the_sandbox_library_gives_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import lamplighter.adapters.seatbelt.wall_processes as module

    monkeypatch.setattr(module, "_LIBRARY", "/no/such/library.dylib")
    ended = asyncio.run(SeatbeltWallProcesses(FakeClock()).end("/walls/w1"))
    assert isinstance(ended, Failure)
    assert (ended.kind, ended.effect) == ("unavailable", "none")


# The real adapter's reading of each answer, on any machine: a stand-in
# library answers in its place, and sets the error the way libSystem does.

OWN = os.getpid()
LEFT = 4242
WALLS = b"/walls"
MARKER = b"/walls/w1"
TWIN = b"/walls/w1.twin"


class StandInLibrary:
    """Answers the process list and the sandbox's check from tables.

    `answers` maps a process and a path to the check's return value and
    error. A pair not in it is allowed, as for a process in no sandbox
    and a path where a file is.
    """

    def __init__(
        self,
        pids: list[int],
        answers: dict[tuple[int, bytes], tuple[int, int]],
        count: int | None = None,
    ) -> None:
        self.pids = pids
        self.answers = answers
        self.count = count
        self.undying: set[int] = set()
        # The real folder the made-up paths stand for.
        self.root = b""

    def proc_listallpids(
        self, buffer: ctypes.Array[ctypes.c_int] | None, size: int
    ) -> int:
        if buffer is None:
            return len(self.pids)
        # libproc takes the room in bytes and gives the count of ids.
        assert size == ctypes.sizeof(buffer)
        for at, pid in enumerate(self.pids):
            buffer[at] = pid
        if self.count is not None:
            ctypes.set_errno(errno.ENOMEM)
            return self.count
        return len(self.pids)

    def sandbox_check(
        self, pid: int, operation: bytes, flags: int, path: ctypes.c_char_p
    ) -> int:
        asked = (path.value or b"").removeprefix(self.root)
        answer, error = self.answers.get((pid, asked), (0, 0))
        ctypes.set_errno(error)
        return answer


BEHIND = {(LEFT, WALLS): (1, 0)}


def stand_in_end(
    monkeypatch: pytest.MonkeyPatch,
    library: StandInLibrary,
    made: tuple[bytes, ...] = (MARKER, TWIN),
) -> tuple[None | Failure, list[int]]:
    """Run `end` on the stand-in, and give its outcome and the ids it killed.

    The paths in `made` are made as files under a new folder, for which
    the stand-in answers. A kill takes the process off the stand-in's
    list, but an undying one.
    """
    import lamplighter.adapters.seatbelt.wall_processes as module

    root = Path(tempfile.mkdtemp())
    library.root = bytes(root)
    (root / WALLS.decode().lstrip("/")).mkdir()
    for path in made:
        (root / path.decode().lstrip("/")).touch()

    killed: list[int] = []

    def kill(pid: int) -> None:
        killed.append(pid)
        if pid not in library.undying:
            library.pids.remove(pid)

    def opened(cls: type[Any]) -> Any:
        return cls(library, 0)

    # The adapter's own reading of answers, given the stand-in for the
    # library it would open, which only its internal class can be handed.
    # No path here is a link, so each is its own real path.
    checks = module._Checks  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(checks, "opened", classmethod(opened))
    monkeypatch.setattr(module, "_kill", kill)
    marker = bytes(root) + MARKER
    try:
        ended = asyncio.run(SeatbeltWallProcesses(FakeClock()).end(marker.decode()))
    finally:
        shutil.rmtree(root)
    return ended, killed


def test_the_stand_in_ends_none_where_no_command_made_the_twin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The check would deny every process the missing twin, which would
    # look like a broken check: none is asked.
    library = StandInLibrary([OWN, LEFT], {**BEHIND, (OWN, TWIN): (1, 0)})
    assert stand_in_end(monkeypatch, library, made=(MARKER,)) == (None, [])


def test_the_stand_in_finds_a_process_that_reads_the_marker_and_twin_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 77 may read the folder too, 88 the marker alone, and 66 the twin
    # alone, behind a wall that closes the folder.
    others = {
        (88, TWIN): (1, 0),
        (88, WALLS): (1, 0),
        (66, MARKER): (1, 0),
        (66, WALLS): (1, 0),
    }
    library = StandInLibrary([OWN, LEFT, 77, 88, 66], {**BEHIND, **others})
    assert stand_in_end(monkeypatch, library) == (None, [LEFT])


@pytest.mark.parametrize("path", [MARKER, TWIN, WALLS])
def test_a_path_denied_to_this_process_gives_unavailable(
    monkeypatch: pytest.MonkeyPatch, path: bytes
) -> None:
    # As for a missing marker, or a wrong check: the check denies every
    # process a path where no file is, so none could be found by it.
    library = StandInLibrary([OWN, LEFT], {**BEHIND, (OWN, path): (1, 0)})
    ended, killed = stand_in_end(monkeypatch, library)
    assert isinstance(ended, Failure)
    assert (ended.kind, ended.effect) == ("unavailable", "unknown")
    assert f"{path.decode()}, so it is missing or the check is wrong" in ended.message
    assert killed == []


def test_a_process_gone_before_its_check_is_passed_over(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gone = {(99, MARKER): (-1, errno.ESRCH)}
    library = StandInLibrary([OWN, 99, LEFT], {**BEHIND, **gone})
    assert stand_in_end(monkeypatch, library) == (None, [LEFT])


@pytest.mark.parametrize("error", [errno.EPERM, errno.EINVAL])
def test_a_check_that_fails_otherwise_gives_unavailable(
    monkeypatch: pytest.MonkeyPatch, error: int
) -> None:
    library = StandInLibrary([OWN, 99], {(99, TWIN): (-1, error)})
    ended, _ = stand_in_end(monkeypatch, library)
    assert isinstance(ended, Failure)
    assert (ended.kind, ended.effect) == ("unavailable", "unknown")
    assert os.strerror(error) in ended.message


def test_a_process_list_that_fails_gives_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    library = StandInLibrary([OWN, LEFT], BEHIND, count=-1)
    ended, killed = stand_in_end(monkeypatch, library)
    assert isinstance(ended, Failure)
    assert "process list failed" in ended.message
    assert killed == []


def test_the_kernel_is_never_asked_about(monkeypatch: pytest.MonkeyPatch) -> None:
    library = StandInLibrary([0, OWN], {(0, MARKER): (-1, errno.EPERM)})
    assert stand_in_end(monkeypatch, library) == (None, [])


def test_the_stand_in_gives_unavailable_for_a_process_no_kill_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    library = StandInLibrary([OWN, LEFT], BEHIND)
    library.undying.add(LEFT)
    ended, killed = stand_in_end(monkeypatch, library)
    assert isinstance(ended, Failure)
    assert "1 still ran" in ended.message
    assert set(killed) == {LEFT} and len(killed) > 1
