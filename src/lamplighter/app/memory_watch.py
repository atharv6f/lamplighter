"""Watches a server's memory and the Mac's memory pressure while the bake-off asks it.

The footprint is the `phys_footprint` that `footprint` prints, read from
the kernel with `proc_pid_rusage`, for the server and every process under
it. The pressure level is `kern.memorystatus_vm_pressure_level`, read with
`sysctlbyname`. All are read in this process, so a read starts no program
and takes microseconds.
"""

import ctypes
import ctypes.util
import errno
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from typing import Literal

from lamplighter.ports import Clock, Failure

# `rusage_info_v2` starts with a 16-byte uuid and then 64-bit counts, of
# which `ri_phys_footprint` is the eighth. Room is left for the longer
# layouts the call may write.
_RUSAGE_INFO_V2 = 2
_FOOTPRINT_OFFSET = 16 + 7 * 8
_RUSAGE_BYTES = 512
_PRESSURE = b"kern.memorystatus_vm_pressure_level"
_FREE_PERCENT = b"kern.memorystatus_level"
_FIND_SECONDS = 2.0
# `proc_listpids` with this type lists the processes whose parent is the
# given one, and fills the buffer with their ids.
_PROC_PPID_ONLY = 6
_MOST_CHILDREN = 1024

type Gone = Literal["gone"]


@dataclass(frozen=True, slots=True)
class MemoryPeaks:
    """The peaks the watch saw, how many reads it made, and the longest gap between two.

    `unread` counts the reads that gave nothing, such as after the server
    stopped.
    """

    footprint_bytes: int
    pressure_level: int
    reads: int
    unread: int
    longest_gap_ms: int


class MemoryWatch:
    """Reads the footprint and the pressure as often as it can, at most each second."""

    def __init__(
        self,
        footprint: Callable[[], int | None],
        pressure: Callable[[], int | None],
        clock: Clock,
    ) -> None:
        """Keep the two readers and the clock that paces them."""
        self._footprint = footprint
        self._pressure = pressure
        self._clock = clock
        self._peak = 0
        self._level = 0
        self._reads = 0
        self._unread = 0
        self._last: float | None = None
        self._longest = 0.0

    async def watch(self) -> None:
        """Read until cancelled."""
        while True:
            started = self._clock.monotonic()
            self.read_once()
            await self._clock.sleep(max(0.0, 1.0 - (self._clock.monotonic() - started)))

    def read_once(self) -> None:
        """Read both values once, and keep the peaks."""
        now = self._clock.monotonic()
        if self._last is not None:
            self._longest = max(self._longest, now - self._last)
        self._last = now
        footprint, level = self._footprint(), self._pressure()
        self._reads += 1
        if footprint is None or level is None:
            self._unread += 1
            return
        self._peak = max(self._peak, footprint)
        self._level = max(self._level, level)

    def peaks(self) -> MemoryPeaks:
        """Give what the watch saw so far."""
        return MemoryPeaks(
            footprint_bytes=self._peak,
            pressure_level=self._level,
            reads=self._reads,
            unread=self._unread,
            longest_gap_ms=round(self._longest * 1000),
        )


def listening_pid(port: int, seconds: float) -> int | None:
    """Give the id of the process listening on 127.0.0.1 at `port`, or None."""
    try:
        found = subprocess.run(
            ["/usr/sbin/lsof", "-nP", f"-iTCP@127.0.0.1:{port}", "-sTCP:LISTEN", "-t"],
            capture_output=True,
            text=True,
            timeout=seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None
    ids = found.stdout.split()
    return int(ids[0]) if found.returncode == 0 and ids and ids[0].isdigit() else None


@cache
def _libproc() -> ctypes.CDLL:
    return ctypes.CDLL(
        ctypes.util.find_library("proc") or "libproc.dylib", use_errno=True
    )


def process_footprint(pid: int) -> int | Gone | None:
    """Give the process's `phys_footprint`, or "gone" when it has ended.

    None means the process may still be there but could not be read.
    """
    buffer = ctypes.create_string_buffer(_RUSAGE_BYTES)
    if _libproc().proc_pid_rusage(pid, _RUSAGE_INFO_V2, buffer) == 0:
        return int.from_bytes(
            buffer.raw[_FOOTPRINT_OFFSET : _FOOTPRINT_OFFSET + 8], "little"
        )
    return "gone" if ctypes.get_errno() == errno.ESRCH else None


def child_pids(pid: int) -> list[int] | None:
    """Give the ids of the process's children, or None when they could not be listed."""
    ids = (ctypes.c_int * _MOST_CHILDREN)()
    filled = _libproc().proc_listpids(_PROC_PPID_ONLY, pid, ids, ctypes.sizeof(ids))
    if filled < 0:
        return None
    return [ids[i] for i in range(filled // ctypes.sizeof(ctypes.c_int)) if ids[i] > 0]


def tree_footprint(
    pid: int,
    footprint_of: Callable[[int], int | Gone | None],
    children_of: Callable[[int], list[int] | None],
) -> int | None:
    """Give the footprint of the process and all the processes under it, added up.

    A server may run its model in a child process, as vllm-metal does, so
    the process that listens can hold a small part of the memory. The tree
    is listed again on each read, so a child started late is counted. A
    child that ended between the listing and its read holds no memory any
    more and counts nothing. None means some part could not be read, or the
    server itself has ended: a total with a part missing could be low, and
    a low total passes the memory rule.
    """
    total = 0
    waiting = [pid]
    while waiting:
        current = waiting.pop()
        found = footprint_of(current)
        if found == "gone" and current != pid:
            continue
        children = children_of(current)
        if not isinstance(found, int) or children is None:
            return None
        total += found
        waiting.extend(children)
    return total


def pressure_level() -> int | None:
    """Give the Mac's memory pressure level: 1 normal, 2 warning, 4 critical."""
    return _kernel_number(_PRESSURE)


def free_memory_percent() -> int | None:
    """Give how much of the Mac's memory is free or can be freed at once, in percent."""
    return _kernel_number(_FREE_PERCENT)


def _kernel_number(name: bytes) -> int | None:
    libc = ctypes.CDLL(None)
    number = ctypes.c_int(0)
    size = ctypes.c_size_t(ctypes.sizeof(number))
    if libc.sysctlbyname(name, ctypes.byref(number), ctypes.byref(size), None, 0):
        return None
    return number.value


def server_footprint(port: int) -> Callable[[], int | None] | Failure:
    """Give a reader of the footprint of the server listening on 127.0.0.1 at `port`.

    The reader counts the server and every process under it.
    """
    pid = listening_pid(port, _FIND_SECONDS)
    if pid is None:
        return Failure(
            kind="unavailable",
            effect="none",
            message=f"Nothing listens on 127.0.0.1:{port}.",
            source="memory_watch",
        )
    return lambda: tree_footprint(pid, process_footprint, child_pids)
