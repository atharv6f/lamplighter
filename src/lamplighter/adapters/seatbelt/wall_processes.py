"""The processes behind one coding wall on macOS, found by its marker and killed.

Apple's sandbox answers, for a running process, whether its profile lets
it read a path. Every wall's read rule closes the home folders, and each
coding wall opens its own marker and the marker's twin path alone, so of
the walls only that one may read them. But a process outside every
sandbox may read anything, and Apple's own sandboxed helpers, such as
Spotlight's, may read the whole home folder. So a process counts as
behind the wall only when it may read the marker and its twin and may not
read the folder they are in. An app given the marker file alone, as
through an Open panel, may not read the twin.
"""

import ctypes
import errno
import os
import signal

from lamplighter.adapters.seatbelt.coding_wall import marker_twin
from lamplighter.ports import END_WITHIN_S, Clock, Failure, FailureEffect

_SOURCE = "WallProcesses/seatbelt"
# libSystem holds both libproc's process list and the sandbox's check.
_LIBRARY = "/usr/lib/libSystem.B.dylib"
# From the sandbox's own header: the check's argument is a path.
_FILTER_PATH = 1
_LOOK_AGAIN_S = 0.05


# What a look asks of each process: may it read the marker, the twin and
# the folder they are in, and the answer of a process behind the wall.
_Asks = tuple[tuple[bytes, bool], ...]


class SeatbeltWallProcesses:
    """Finds and kills the processes behind a wall. Satisfies WallProcesses."""

    def __init__(self, clock: Clock) -> None:
        """Wait on `clock` between looks."""
        self._clock = clock

    async def end(self, marker: str) -> None | Failure:
        """Kill every process behind the wall of `marker`, until none is left."""
        checks = _Checks.opened()
        if checks is None:
            return _unavailable(
                "The processes behind a wall can be found only on macOS.", "none"
            )
        twin = marker_twin(marker)
        # The executor makes the twin before each command behind the wall,
        # so with no twin no command has started there, and none is left.
        if not os.path.lexists(twin):
            return None
        # The wall's rule names the marker's real path. The check follows
        # links in the path it is given, so any path to the marker will do.
        folder = os.path.dirname(marker).encode()
        asks = ((marker.encode(), True), (twin.encode(), True), (folder, False))
        unanswered = checks.unanswered([path for path, _ in asks])
        if unanswered is not None:
            return unanswered
        deadline = self._clock.monotonic() + END_WITHIN_S
        while True:
            found = checks.behind(asks)
            if isinstance(found, Failure):
                return found
            if not found:
                return None
            if self._clock.monotonic() >= deadline:
                return _unavailable(
                    f"After {END_WITHIN_S:g} seconds of kills, {len(found)}"
                    f" still ran behind the wall of {marker}.",
                    "unknown",
                )
            for pid in found:
                _kill(pid)
            await self._clock.sleep(_LOOK_AGAIN_S)


class _Checks:
    """The process list and the sandbox's check, from libSystem."""

    def __init__(self, library: ctypes.CDLL, no_report: int) -> None:
        self._library = library
        self._no_report = no_report

    @classmethod
    def opened(cls) -> "_Checks | None":
        # Missing anywhere but macOS, which is an answer, not a bug.
        try:
            library = ctypes.CDLL(_LIBRARY, use_errno=True)
            # Asks that a denied check is not written to the system log,
            # as every process that may not read the marker would be. The
            # header gives it as a value the library holds, not a number.
            no_report = ctypes.c_int.in_dll(library, "SANDBOX_CHECK_NO_REPORT")
        except (OSError, ValueError):
            return None
        library.proc_listallpids.argtypes = [ctypes.c_void_p, ctypes.c_int]
        library.proc_listallpids.restype = ctypes.c_int
        # The check takes more arguments after these three, as C's `...`
        # does: ctypes passes the rest as such once the fixed ones are named.
        library.sandbox_check.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        library.sandbox_check.restype = ctypes.c_int
        return cls(library, no_report.value)

    def unanswered(self, paths: list[bytes]) -> Failure | None:
        """Give a failure when this process is denied one of `paths`.

        The harness is outside every sandbox, so it may read each path that
        is there. One it is denied is missing, as the check denies every
        process a path where no file is, or the check is wrong, as one with
        a wrong flag would be. Either way no process could be found by it,
        and that silence must not look like a wall with none left.
        """
        for path in paths:
            answer = self._may_read(os.getpid(), path)
            if isinstance(answer, Failure):
                return answer
            if answer is not True:
                return _unknown(
                    f"this process is denied {path.decode(errors='replace')},"
                    " so it is missing or the check is wrong"
                )
        return None

    def behind(self, asks: _Asks) -> list[int] | Failure:
        """Give the ids of the processes that answer each ask as the wall's do."""
        pids = self._all_pids()
        if isinstance(pids, Failure):
            return pids
        found: list[int] = []
        for pid in pids:
            is_behind = self._is_behind(pid, asks)
            if isinstance(is_behind, Failure):
                return is_behind
            if is_behind:
                found.append(pid)
        return found

    def _is_behind(self, pid: int, asks: _Asks) -> bool | Failure:
        for path, wall_answer in asks:
            answer = self._may_read(pid, path)
            if isinstance(answer, Failure):
                return answer
            if answer is not wall_answer:
                return False
        return True

    def _all_pids(self) -> list[int] | Failure:
        # Room for some more than were counted, as processes start meanwhile.
        room = self._library.proc_listallpids(None, 0) + 64
        pids = (ctypes.c_int * room)()
        count = self._library.proc_listallpids(pids, ctypes.sizeof(pids))
        if count < 0:
            return _unknown(
                f"the process list failed: {os.strerror(ctypes.get_errno())}"
            )
        # Pid 0 is the kernel, which no wall starts and no check answers for.
        return [pid for pid in pids[:count] if pid > 0]

    def _may_read(self, pid: int, path: bytes) -> bool | None | Failure:
        # True when allowed, False when denied, and None for a process gone
        # meanwhile. Any other error leaves the process unknown, and so the
        # whole look.
        answer = self._library.sandbox_check(
            pid,
            b"file-read-data",
            _FILTER_PATH | self._no_report,
            ctypes.c_char_p(path),
        )
        if answer >= 0:
            return answer == 0
        code = ctypes.get_errno()
        if code == errno.ESRCH:
            return None
        return _unknown(f"the sandbox's check failed: {os.strerror(code)}")


def _kill(pid: int) -> None:
    # A process may end between the look and the kill, which is the aim.
    # One this user may not kill is found again by the next look, and the
    # failure at the end counts it.
    try:
        os.kill(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        return


def _unknown(why: str) -> Failure:
    return _unavailable(
        f"Which processes are behind a wall cannot be told: {why}.", "unknown"
    )


def _unavailable(message: str, effect: FailureEffect) -> Failure:
    return Failure(kind="unavailable", effect=effect, message=message, source=_SOURCE)
