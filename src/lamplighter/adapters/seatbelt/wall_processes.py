"""The processes behind one coding wall on macOS, found by its marker and killed.

Apple's sandbox answers, for a running process, whether its profile lets
it read a path. Every wall's read rule closes the home folders, and each
coding wall opens its own marker alone, so of the walls only that one may
read the marker. But a process outside every sandbox may read anything,
and Apple's own sandboxed helpers, such as Spotlight's, may read the
whole home folder, marker and all. So a process counts as behind the wall
only when it may read the marker and may not read the folder the marker
is in, which only a rule for the marker alone allows.
"""

import ctypes
import os
import signal

from lamplighter.ports import END_WITHIN_S, Clock, Failure, FailureEffect

_SOURCE = "WallProcesses/seatbelt"
# libSystem holds both libproc's process list and the sandbox's check.
_LIBRARY = "/usr/lib/libSystem.B.dylib"
# From the sandbox's own header: the check's argument is a path.
_FILTER_PATH = 1
# Asks that a denied check is not written to the system log: every process
# that may not read the marker would be.
_NO_REPORT = 0x40000000
_LOOK_AGAIN_S = 0.05


class SeatbeltWallProcesses:
    """Finds and kills the processes behind a wall. Satisfies WallProcesses."""

    def __init__(self, clock: Clock) -> None:
        """Wait on `clock` between looks."""
        self._clock = clock

    async def end(self, marker: str) -> None | Failure:
        """Kill every process behind the wall of `marker`, until none is left."""
        library = _library()
        if library is None:
            return _unavailable(
                "The processes behind a wall can be found only on macOS.", "none"
            )
        # The wall's rule names the marker's real path, so the check must.
        path = os.path.realpath(marker).encode()
        deadline = self._clock.monotonic() + END_WITHIN_S
        while True:
            found = _behind(library, path)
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


def _library() -> ctypes.CDLL | None:
    # Missing anywhere but macOS, which is an answer, not a bug.
    try:
        library = ctypes.CDLL(_LIBRARY)
    except OSError:
        return None
    library.proc_listallpids.argtypes = [ctypes.c_void_p, ctypes.c_int]
    library.proc_listallpids.restype = ctypes.c_int
    # The check takes more arguments after these three, as C's `...` does:
    # ctypes passes the rest as such once the fixed ones are named.
    library.sandbox_check.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    library.sandbox_check.restype = ctypes.c_int
    return library


def _behind(library: ctypes.CDLL, marker: bytes) -> list[int]:
    # The ids of the processes that may read `marker` and not its folder.
    folder = os.path.dirname(marker)
    return [
        pid
        for pid in _all_pids(library)
        if _may_read(library, pid, marker) and not _may_read(library, pid, folder)
    ]


def _all_pids(library: ctypes.CDLL) -> list[int]:
    # Room for some more than were counted, as processes start meanwhile.
    room = library.proc_listallpids(None, 0) + 64
    pids = (ctypes.c_int * room)()
    count = library.proc_listallpids(pids, ctypes.sizeof(pids))
    return list(pids[: max(count, 0)])


def _may_read(library: ctypes.CDLL, pid: int, path: bytes) -> bool:
    # 0 means allowed, 1 denied, and -1 that the process is gone or is not
    # this user's to ask about.
    allowed = library.sandbox_check(
        pid, b"file-read-data", _FILTER_PATH | _NO_REPORT, ctypes.c_char_p(path)
    )
    return allowed == 0


def _kill(pid: int) -> None:
    # A process may end between the look and the kill, which is the aim.
    # One this user may not kill is found again by the next look, and the
    # failure at the end counts it.
    try:
        os.kill(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        return


def _unavailable(message: str, effect: FailureEffect) -> Failure:
    return Failure(kind="unavailable", effect=effect, message=message, source=_SOURCE)
